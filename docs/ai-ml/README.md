# AI/ML Architecture
## Spinning Mill Quality Monitoring Platform

## 1. AI/ML Strategy Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                    AI/ML ECOSYSTEM ARCHITECTURE                       │
└─────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────┐
│  DATA SOURCES                                                      │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐  │
│  │  TimescaleDB │  │  PostgreSQL  │  │  External Systems       │  │
│  │  (Samples)   │  │  (Master)    │  │  (ERP, HVI, Autolev)   │  │
│  └──────────────┘  └──────────────┘  └────────────────────────┘  │
└──────────────────────────┬───────────────────────────────────────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  FEATURE STORE (Feast / Custom)                                    │
│  - Historical samples (90 days)                                   │
│  - Machine features (speed, draft, autoleveller params)           │
│  - Environmental (RH, temperature)                                │
│  - Cotton mix attributes (micronaire, strength, staple)           │
│  - Operator features (experience, shift)                          │
└──────────────────────────┬───────────────────────────────────────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  MODEL TRAINING (Cloud - Azure ML / AWS SageMaker)                │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  1. Predictive Quality (TFT / LightGBM)                     │  │
│  │  2. Root Cause Analysis (SHAP + Multi-class XGBoost)        │  │
│  │  3. Anomaly Detection (Isolation Forest + EWMA)             │  │
│  │  4. Digital Twin (State-space model)                        │  │
│  └────────────────────────────────────────────────────────────┘  │
└──────────────────────────┬───────────────────────────────────────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  MODEL REGISTRY (MLflow)                                          │
│  - Version control                                                │
│  - A/B testing                                                    │
│  - Model metadata                                                 │
└──────────────────────────┬───────────────────────────────────────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  MODEL DEPLOYMENT                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐  │
│  │  Edge        │  │  Cloud       │  │  Batch                 │  │
│  │  (ONNX)      │  │  (FastAPI)   │  │  (Scheduled)           │  │
│  │  < 50ms      │  │  < 500ms     │  │  Nightly               │  │
│  └──────────────┘  └──────────────┘  └────────────────────────┘  │
└──────────────────────────────────────────────────────────────────┘
```

## 2. Predictive Quality Control

### 2.1 Problem Statement

**Goal:** Predict future quality degradation before it happens

**Input:** Historical samples, machine parameters, environmental conditions, cotton mix

**Output:** Probability of quality failure in next 60 minutes

**Business Value:** 
- Pre-emptive maintenance reduces downtime by 30%
- Quality failures reduced by 25%
- Operator warnings before problems escalate

### 2.2 Model Architecture

#### Option A: Temporal Fusion Transformer (TFT) - Recommended

```python
# ml/predictive-quality/model_tft.py

import torch
import torch.nn as nn
from torch.nn import TransformerEncoderLayer, TransformerEncoder
import numpy as np

class TemporalFusionTransformer(nn.Module):
    """
    TFT for time-series forecasting with uncertainty quantification
    Best for: Multi-horizon predictions with known/unknown inputs
    """

    def __init__(
        self,
        input_size: int,  # Number of features
        hidden_size: int = 128,
        output_size: int = 1,  # Predict CV% and G%
        num_heads: int = 4,
        num_layers: int = 3,
        dropout: float = 0.1
    ):
        super().__init__()

        self.input_size = input_size
        self.hidden_size = hidden_size
        self.output_size = output_size

        # Input embedding
        self.input_embedding = nn.Linear(input_size, hidden_size)

        # Positional encoding
        self.pos_encoding = PositionalEncoding(hidden_size, max_len=1000)

        # Transformer encoder
        encoder_layer = TransformerEncoderLayer(
            d_model=hidden_size,
            nhead=num_heads,
            dim_feedforward=hidden_size * 4,
            dropout=dropout,
            batch_first=True
        )
        self.transformer = TransformerEncoder(encoder_layer, num_layers=num_layers)

        # Output layers
        self.output_layer = nn.Linear(hidden_size, output_size)
        self.uncertainty_layer = nn.Linear(hidden_size, output_size)  # For confidence intervals

    def forward(self, x, mask=None):
        """
        Args:
            x: Input tensor (batch_size, seq_len, input_size)
            mask: Attention mask (batch_size, seq_len)
        Returns:
            predictions: (batch_size, output_size)
            uncertainty: (batch_size, output_size)
        """
        # Embed input
        x = self.input_embedding(x)

        # Add positional encoding
        x = self.pos_encoding(x)

        # Transformer
        x = self.transformer(x, src_key_padding_mask=mask)

        # Use last time step
        last_hidden = x[:, -1, :]

        # Predictions
        predictions = self.output_layer(last_hidden)
        uncertainty = torch.exp(self.uncertainty_layer(last_hidden))  # Positive uncertainty

        return predictions, uncertainty


class PositionalEncoding(nn.Module):
    """Positional encoding for transformer"""

    def __init__(self, d_model, dropout=0.1, max_len=1000):
        super().__init__()
        self.dropout = nn.Dropout(p=dropout)

        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
        div_term = torch.exp(torch.arange(0, d_model, 2).float() * (-np.log(10000.0) / d_model))

        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        pe = pe.unsqueeze(0).transpose(0, 1)

        self.register_buffer('pe', pe)

    def forward(self, x):
        x = x + self.pe[:x.size(1), :]
        return self.dropout(x)
```

#### Option B: LightGBM (Baseline - Faster to Train)

```python
# ml/predictive-quality/model_lightgbm.py

import lightgbm as lgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, mean_squared_error

class PredictiveQualityModel:
    """
    LightGBM model for quality prediction
    Best for: Quick baseline, interpretable, fast inference
    """

    def __init__(self, target: str = 'cv_pct'):
        self.target = target
        self.model = None
        self.feature_names = []

    def prepare_features(self, df):
        """
        Create features from raw data
        """
        features = {}

        # Historical statistics (last 10 samples)
        for stat in ['mean', 'std', 'min', 'max']:
            features[f'weight_{stat}_10'] = df['weight_g'].rolling(10).agg(stat)

        # Trend features
        features['weight_trend_10'] = df['weight_g'].rolling(10).apply(
            lambda x: np.polyfit(range(len(x)), x, 1)[0]
        )

        # Time features
        features['hour'] = df['ts'].dt.hour
        features['day_of_week'] = df['ts'].dt.dayofweek
        features['shift'] = df['shift']

        # Machine features
        features['machine_id'] = df['machine_id'].astype('category')

        # Environmental (if available)
        if 'temperature_c' in df.columns:
            features['temperature_c'] = df['temperature_c']
        if 'humidity_pct' in df.columns:
            features['humidity_pct'] = df['humidity_pct']

        # Cotton mix features (if available)
        if 'micronaire' in df.columns:
            features['micronaire'] = df['micronaire']
        if 'staple_length_mm' in df.columns:
            features['staple_length_mm'] = df['staple_length_mm']

        return pd.DataFrame(features)

    def train(self, df, target_col: str = 'cv_pct'):
        """Train model"""
        # Prepare features
        X = self.prepare_features(df)
        y = df[target_col]

        # Train-validation split
        X_train, X_val, y_train, y_val = train_test_split(
            X, y, test_size=0.2, random_state=42
        )

        # LightGBM dataset
        train_data = lgb.Dataset(X_train, label=y_train, categorical_feature=['machine_id', 'shift'])
        val_data = lgb.Dataset(X_val, label=y_val, reference=train_data)

        # Parameters
        params = {
            'objective': 'regression',
            'metric': 'rmse',
            'boosting_type': 'gbdt',
            'num_leaves': 31,
            'learning_rate': 0.05,
            'feature_fraction': 0.9,
            'bagging_fraction': 0.8,
            'bagging_freq': 5,
            'verbose': -1
        }

        # Train
        self.model = lgb.train(
            params,
            train_data,
            num_boost_round=1000,
            valid_sets=[val_data],
            early_stopping_rounds=50,
            verbose_eval=False
        )

        self.feature_names = X.columns.tolist()

        # Evaluate
        y_pred = self.model.predict(X_val)
        mae = mean_absolute_error(y_val, y_pred)
        rmse = np.sqrt(mean_squared_error(y_val, y_pred))

        print(f"Model trained - MAE: {mae:.4f}, RMSE: {rmse:.4f}")

        return {'mae': mae, 'rmse': rmse}

    def predict(self, df):
        """Predict future CV%"""
        X = self.prepare_features(df)
        predictions = self.model.predict(X)

        # Also return feature importance
        importance = dict(zip(self.feature_names, self.model.feature_importance()))

        return predictions, importance

    def save(self, path: str):
        """Save model"""
        self.model.save_model(path)

    def load(self, path: str):
        """Load model"""
        self.model = lgb.Booster(model_file=path)
```

### 2.3 Feature Engineering

```python
# ml/features/feature_engineering.py

import pandas as pd
import numpy as np
from scipy import stats

class QualityFeatureEngineer:
    """Generate features for ML models"""

    @staticmethod
    def create_rolling_features(df, window_sizes=[5, 10, 20, 30]):
        """Create rolling window statistics"""
        features = pd.DataFrame(index=df.index)

        for window in window_sizes:
            # Weight statistics
            features[f'weight_mean_{window}'] = df['weight_g'].rolling(window).mean()
            features[f'weight_std_{window}'] = df['weight_g'].rolling(window).std()
            features[f'weight_min_{window}'] = df['weight_g'].rolling(window).min()
            features[f'weight_max_{window}'] = df['weight_g'].rolling(window).max()
            features[f'weight_range_{window}'] = features[f'weight_max_{window}'] - features[f'weight_min_{window}']

            # Trend (slope)
            features[f'weight_trend_{window}'] = df['weight_g'].rolling(window).apply(
                lambda x: np.polyfit(range(len(x)), x, 1)[0] if len(x) == window else np.nan
            )

        return features

    @staticmethod
    def create_lag_features(df, lags=[1, 2, 3, 5, 10]):
        """Create lag features"""
        features = pd.DataFrame(index=df.index)

        for lag in lags:
            features[f'weight_lag_{lag}'] = df['weight_g'].shift(lag)
            features[f'cv_lag_{lag}'] = df['cv_pct'].shift(lag) if 'cv_pct' in df.columns else None

        return features

    @staticmethod
    def create_time_features(df):
        """Create time-based features"""
        features = pd.DataFrame(index=df.index)

        features['hour'] = df['ts'].dt.hour
        features['day_of_week'] = df['ts'].dt.dayofweek
        features['day_of_month'] = df['ts'].dt.day
        features['month'] = df['ts'].dt.month

        # Cyclical encoding
        features['hour_sin'] = np.sin(2 * np.pi * features['hour'] / 24)
        features['hour_cos'] = np.cos(2 * np.pi * features['hour'] / 24)
        features['dow_sin'] = np.sin(2 * np.pi * features['day_of_week'] / 7)
        features['dow_cos'] = np.cos(2 * np.pi * features['day_of_week'] / 7)

        return features

    @staticmethod
    def create_machine_features(df, machine_history):
        """Create machine-specific features"""
        features = pd.DataFrame(index=df.index)

        # Machine age (days since installation)
        features['machine_age_days'] = (df['ts'] - df['installation_date']).dt.days

        # Days since last maintenance
        features['days_since_maintenance'] = (df['ts'] - df['last_maintenance']).dt.days

        # Historical performance (last 30 days)
        machine_id = df['machine_id'].iloc[0]
        hist = machine_history[machine_history['machine_id'] == machine_id]

        if len(hist) > 0:
            features['machine_avg_cv_30d'] = hist['cv_pct'].tail(30).mean()
            features['machine_fail_rate_30d'] = (hist['verdict'] == 'FAIL').tail(30).mean()

        return features

    @staticmethod
    def create_cotton_features(df, cotton_mixes):
        """Create cotton mix features"""
        features = pd.DataFrame(index=df.index)

        # Merge cotton mix data
        df = df.merge(cotton_mixes, on='cotton_mix_id', how='left')

        features['micronaire'] = df['micronaire_avg']
        features['strength'] = df['strength_avg']
        features['staple_length'] = df['staple_length_avg']
        features['rd_plus'] = df['rd_plus']

        return features

    @staticmethod
    def create_interaction_features(df):
        """Create interaction features"""
        features = pd.DataFrame(index=df.index)

        # Speed × Draft interaction
        if 'machine_speed' in df.columns and 'draft' in df.columns:
            features['speed_draft_interaction'] = df['machine_speed'] * df['draft']

        # Humidity × Temperature interaction
        if 'humidity_pct' in df.columns and 'temperature_c' in df.columns:
            features['humidity_temp_interaction'] = df['humidity_pct'] * df['temperature_c']

        return features
```

### 2.4 Training Pipeline

```python
# ml/pipelines/training_pipeline.py

from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import mean_absolute_error, mean_squared_error
import mlflow
import mlflow.lightgbm

class TrainingPipeline:
    """End-to-end training pipeline"""

    def __init__(self, config: dict):
        self.config = config
        self.model = None

    def prepare_data(self, start_date, end_date):
        """Load and prepare training data"""
        # Query database
        query = f"""
        SELECT
            s.ts,
            s.machine_id,
            s.weight_g,
            s.shift,
            d.cv_limit,
            d.nominal_g,
            m.machine_speed,
            m.draft,
            env.temperature_c,
            env.humidity_pct,
            cm.micronaire_avg,
            cm.staple_length_avg,
            l.cotton_mix_id
        FROM samples s
        JOIN lots l ON s.lot_id = l.id
        JOIN departments d ON l.dept_id = d.id
        JOIN machines m ON s.machine_id = m.id
        LEFT JOIN environmental_data env ON s.machine_id = env.machine_id AND DATE(s.ts) = DATE(env.ts)
        LEFT JOIN cotton_mixes cm ON l.cotton_mix_id = cm.id
        WHERE s.ts >= '{start_date}' AND s.ts <= '{end_date}'
        ORDER BY s.ts
        """

        df = pd.read_sql(query, self.db_connection)

        # Calculate target (CV% for next 10 samples ≈ next 60 minutes)
        df = self._calculate_target(df, horizon=10)

        return df

    def _calculate_target(self, df, horizon: int = 10):
        """Calculate future CV% (target variable)"""
        # Group by machine
        df = df.sort_values(['machine_id', 'ts'])

        # Calculate rolling CV% for next N samples
        df['cv_pct_future'] = df.groupby('machine_id')['weight_g'].transform(
            lambda x: x.rolling(horizon).apply(lambda w: (w.std() / w.mean()) * 100).shift(-horizon)
        )

        # Also create binary target: will CV% exceed limit?
        df['will_fail'] = (df['cv_pct_future'] > df['cv_limit']).astype(int)

        return df

    def train(self, df):
        """Train model with cross-validation"""
        # Prepare features
        feature_engineer = QualityFeatureEngineer()
        X = feature_engineer.prepare_features(df)
        y = df['will_fail']  # Binary classification

        # Time-series cross-validation
        tscv = TimeSeriesSplit(n_splits=5)

        scores = []
        for train_idx, val_idx in tscv.split(X):
            X_train, X_val = X.iloc[train_idx], X.iloc[val_idx]
            y_train, y_val = y.iloc[train_idx], y.iloc[val_idx]

            # Train model
            model = self._train_model(X_train, y_train, X_val, y_val)

            # Evaluate
            y_pred = model.predict(X_val)
            score = mean_absolute_error(y_val, y_pred)
            scores.append(score)

        avg_score = np.mean(scores)
        print(f"Cross-validation MAE: {avg_score:.4f} (+/- {np.std(scores):.4f})")

        # Train final model on all data
        self.model = self._train_model(X, y)

        return avg_score

    def _train_model(self, X_train, y_train, X_val=None, y_val=None):
        """Train single model"""
        import lightgbm as lgb

        train_data = lgb.Dataset(X_train, label=y_train, categorical_feature=['machine_id'])

        params = {
            'objective': 'binary',
            'metric': 'auc',
            'boosting_type': 'gbdt',
            'num_leaves': 31,
            'learning_rate': 0.05,
            'feature_fraction': 0.9,
            'bagging_fraction': 0.8,
            'bagging_freq': 5,
            'verbose': -1
        }

        valid_sets = [lgb.Dataset(X_val, label=y_val)] if X_val is not None else None

        model = lgb.train(
            params,
            train_data,
            num_boost_round=1000,
            valid_sets=valid_sets,
            early_stopping_rounds=50,
            verbose_eval=False
        )

        return model

    def log_to_mlflow(self, experiment_name: str, metrics: dict):
        """Log experiment to MLflow"""
        mlflow.set_experiment(experiment_name)

        with mlflow.start_run():
            # Log parameters
            mlflow.log_params(self.config)

            # Log metrics
            mlflow.log_metrics(metrics)

            # Log model
            mlflow.lightgbm.log_model(self.model, "model")

            # Log feature importance
            importance = pd.DataFrame({
                'feature': self.model.feature_name(),
                'importance': self.model.feature_importance()
            }).sort_values('importance', ascending=False)

            mlflow.log_artifact(importance.to_csv('feature_importance.csv'))
```

## 3. Root Cause Analysis (RCA)

### 3.1 Problem Statement

**Goal:** When quality fails, identify the root cause automatically

**Input:** Failure event + context (machine, cotton, process, operator, environment)

**Output:** Top 3 probable causes with confidence scores

### 3.2 Multi-Class Classification Model

```python
# ml/root-cause-analysis/rca_model.py

import pandas as pd
import numpy as np
import xgboost as xgb
from sklearn.preprocessing import LabelEncoder
import shap

class RootCauseAnalyzer:
    """
    Multi-class classifier for root cause analysis
    Classes: machine, cotton, process, operator, environment
    """

    def __init__(self):
        self.model = None
        self.label_encoder = LabelEncoder()
        self.feature_names = []

    def prepare_training_data(self, df):
        """
        Prepare labeled training data
        Labels should be manually assigned by QA engineers
        """
        # Features
        features = pd.DataFrame()

        # Machine features
        features['machine_age_days'] = (df['ts'] - df['installation_date']).dt.days
        features['days_since_maintenance'] = (df['ts'] - df['last_maintenance']).dt.days
        features['machine_speed'] = df['machine_speed']
        features['draft'] = df['draft']
        features['doubling'] = df['doubling']

        # Historical machine performance
        features['machine_avg_cv_30d'] = df['machine_avg_cv_30d']
        features['machine_fail_rate_30d'] = df['machine_fail_rate_30d']

        # Cotton features
        features['micronaire'] = df['micronaire_avg']
        features['staple_length'] = df['staple_length_mm']
        features['strength'] = df['strength_avg']
        features['rd_plus'] = df['rd_plus']
        features['trash_level'] = df['trash_level']

        # Environmental features
        features['temperature_c'] = df['temperature_c']
        features['humidity_pct'] = df['humidity_pct']

        # Process features
        features['autoleveller_correction'] = df['autoleveller_correction']
        features['sliver_uniformity'] = df['sliver_uniformity']

        # Operator features
        features['operator_experience_months'] = df['operator_experience_months']
        features['operator_fail_rate'] = df['operator_fail_rate']

        # Target: Root cause label
        y = df['root_cause_label']  # 'machine', 'cotton', 'process', 'operator', 'environment'

        self.feature_names = features.columns.tolist()

        return features, y

    def train(self, df):
        """Train multi-class classifier"""
        X, y = self.prepare_training_data(df)

        # Encode labels
        y_encoded = self.label_encoder.fit_transform(y)

        # Train XGBoost
        self.model = xgb.XGBClassifier(
            objective='multi:softprob',
            num_class=len(self.label_encoder.classes_),
            max_depth=6,
            learning_rate=0.1,
            n_estimators=100,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42
        )

        self.model.fit(
            X, y_encoded,
            eval_set=[(X, y_encoded)],
            verbose=False
        )

        # Evaluate
        y_pred = self.model.predict(X)
        accuracy = (y_pred == y_encoded).mean()

        print(f"Model trained - Accuracy: {accuracy:.4f}")
        print(f"Classes: {self.label_encoder.classes_}")

        return accuracy

    def predict_root_cause(self, failure_event: dict) -> list:
        """
        Predict top 3 root causes for a failure event
        Returns: [{"cause": "machine", "confidence": 0.72, "description": "..."}, ...]
        """
        # Prepare features from event
        X = self._prepare_single_event(failure_event)

        # Predict probabilities
        probabilities = self.model.predict_proba(X)[0]

        # Get top 3 causes
        top_indices = np.argsort(probabilities)[::-1][:3]

        results = []
        for idx in top_indices:
            cause = self.label_encoder.inverse_transform([idx])[0]
            confidence = probabilities[idx]

            # Generate description using SHAP
            explanation = self._generate_explanation(X, idx)

            results.append({
                "cause": cause,
                "confidence": float(confidence),
                "description": explanation
            })

        return results

    def _prepare_single_event(self, event: dict) -> pd.DataFrame:
        """Prepare single event for prediction"""
        features = pd.DataFrame([{
            'machine_age_days': event['machine_age_days'],
            'days_since_maintenance': event['days_since_maintenance'],
            'machine_speed': event['machine_speed'],
            'draft': event['draft'],
            'doubling': event['doubling'],
            'machine_avg_cv_30d': event['machine_avg_cv_30d'],
            'machine_fail_rate_30d': event['machine_fail_rate_30d'],
            'micronaire': event['micronaire'],
            'staple_length': event['staple_length'],
            'strength': event['strength'],
            'rd_plus': event['rd_plus'],
            'trash_level': event['trash_level'],
            'temperature_c': event['temperature_c'],
            'humidity_pct': event['humidity_pct'],
            'autoleveller_correction': event['autoleveller_correction'],
            'sliver_uniformity': event['sliver_uniformity'],
            'operator_experience_months': event['operator_experience_months'],
            'operator_fail_rate': event['operator_fail_rate']
        }])

        return features

    def _generate_explanation(self, X, class_idx: int) -> str:
        """Generate human-readable explanation using SHAP"""
        explainer = shap.TreeExplainer(self.model)
        shap_values = explainer.shap_values(X)

        # Get SHAP values for predicted class
        class_shap_values = shap_values[class_idx][0]

        # Top contributing features
        top_features_idx = np.argsort(np.abs(class_shap_values))[::-1][:3]

        explanations = []
        for idx in top_features_idx:
            feature_name = self.feature_names[idx]
            shap_value = class_shap_values[idx]
            feature_value = X.iloc[0, idx]

            direction = "increases" if shap_value > 0 else "decreases"
            explanations.append(
                f"{feature_name} = {feature_value:.2f} ({direction} risk)"
            )

        return "; ".join(explanations)

    def save(self, path: str):
        """Save model"""
        import joblib
        joblib.dump({
            'model': self.model,
            'label_encoder': self.label_encoder,
            'feature_names': self.feature_names
        }, path)

    def load(self, path: str):
        """Load model"""
        import joblib
        data = joblib.load(path)
        self.model = data['model']
        self.label_encoder = data['label_encoder']
        self.feature_names = data['feature_names']
```

## 4. Anomaly Detection

### 4.1 Problem Statement

**Goal:** Detect unusual patterns without labeled data (unsupervised)

**Use Cases:**
- Stuck load cell (scale always reads same value)
- Dirty load cell (noisy readings)
- Doffer slippage (sudden weight changes)
- Sensor malfunction

### 4.2 Hybrid Anomaly Detection

```python
# ml/anomaly-detection/anomaly_detector.py

import numpy as np
from sklearn.ensemble import IsolationForest
from scipy import stats
import pandas as pd

class HybridAnomalyDetector:
    """
    Combines multiple anomaly detection methods:
    1. Isolation Forest (multivariate outliers)
    2. EWMA (univariate trend anomalies)
    3. Z-score (statistical outliers)
    """

    def __init__(self, contamination: float = 0.05):
        self.isolation_forest = IsolationForest(
            contamination=contamination,
            random_state=42
        )
        self.ewma_alpha = 0.3
        self.z_score_threshold = 3.0

    def fit(self, df):
        """Train on normal data"""
        features = self._extract_features(df)
        self.isolation_forest.fit(features)

        # Calculate baseline statistics
        self.baseline_mean = df['weight_g'].mean()
        self.baseline_std = df['weight_g'].std()

    def detect(self, new_sample: dict, history: pd.DataFrame) -> dict:
        """
        Detect if new sample is anomalous
        Returns: {
            'is_anomaly': bool,
            'anomaly_type': str,
            'severity': str,
            'confidence': float,
            'details': dict
        }
        """
        results = {
            'is_anomaly': False,
            'anomaly_type': None,
            'severity': 'LOW',
            'confidence': 0.0,
            'details': {}
        }

        # Method 1: Z-score check
        z_score = abs(new_sample['weight_g'] - self.baseline_mean) / self.baseline_std
        if z_score > self.z_score_threshold:
            results['is_anomaly'] = True
            results['anomaly_type'] = 'statistical_outlier'
            results['confidence'] = min(z_score / 5.0, 1.0)
            results['details']['z_score'] = z_score

        # Method 2: EWMA check
        if len(history) >= 10:
            ewma_anomaly = self._check_ewma(new_sample['weight_g'], history['weight_g'].tolist())
            if ewma_anomaly['is_anomaly']:
                results['is_anomaly'] = True
                results['anomaly_type'] = 'trend_anomaly'
                results['confidence'] = max(results['confidence'], ewma_anomaly['confidence'])
                results['details']['ewma_deviation'] = ewma_anomaly['deviation']

        # Method 3: Isolation Forest (multivariate)
        if len(history) >= 20:
            features = self._extract_features(
                pd.concat([history, pd.DataFrame([new_sample])], ignore_index=True)
            )
            latest_features = features.iloc[-1:].values

            if self.isolation_forest.predict(latest_features)[0] == -1:
                results['is_anomaly'] = True
                results['anomaly_type'] = 'multivariate_outlier'
                results['confidence'] = max(results['confidence'], 0.8)
                results['details']['isolation_score'] = self.isolation_forest.score_samples(latest_features)[0]

        # Determine severity
        if results['confidence'] > 0.9:
            results['severity'] = 'HIGH'
        elif results['confidence'] > 0.7:
            results['severity'] = 'MEDIUM'
        else:
            results['severity'] = 'LOW'

        return results

    def _check_ewma(self, new_value: float, history: list) -> dict:
        """Check if new value deviates significantly from EWMA"""
        # Calculate EWMA
        values = history[-20:]  # Last 20 values
        alpha = self.ewma_alpha

        ewma = [values[0]]
        for i in range(1, len(values)):
            ewma.append(alpha * values[i] + (1 - alpha) * ewma[-1])

        # Calculate EWMA variance
        ewma_variance = np.var(values) * (alpha / (2 - alpha))
        ewma_std = np.sqrt(ewma_variance)

        # Check deviation
        latest_ewma = ewma[-1]
        deviation = abs(new_value - latest_ewma)
        threshold = 3 * ewma_std

        is_anomaly = deviation > threshold
        confidence = min(deviation / (5 * ewma_std), 1.0) if ewma_std > 0 else 0.0

        return {
            'is_anomaly': is_anomaly,
            'deviation': deviation,
            'threshold': threshold,
            'confidence': confidence
        }

    def _extract_features(self, df: pd.DataFrame) -> np.ndarray:
        """Extract features for Isolation Forest"""
        features = pd.DataFrame()

        # Weight features
        features['weight'] = df['weight_g']
        features['weight_rolling_mean_10'] = df['weight_g'].rolling(10).mean()
        features['weight_rolling_std_10'] = df['weight_g'].rolling(10).std()

        # Time features
        features['hour'] = df['ts'].dt.hour if 'ts' in df.columns else 0

        # Differences
        features['weight_diff'] = df['weight_g'].diff()
        features['weight_diff_2'] = df['weight_g'].diff().diff()

        # Fill NaN
        features = features.fillna(0)

        return features.values

    def detect_stuck_sensor(self, history: pd.DataFrame, window: int = 20) -> dict:
        """
        Detect if scale is stuck (reading same value repeatedly)
        """
        recent = history['weight_g'].tail(window)

        # Check if all values are identical
        if recent.nunique() == 1:
            return {
                'anomaly': True,
                'type': 'stuck_sensor',
                'severity': 'CRITICAL',
                'value': recent.iloc[0],
                'message': f'Sensor stuck at {recent.iloc[0]:.2f}g for {window} readings'
            }

        return {'anomaly': False}

    def detect_noisy_sensor(self, history: pd.DataFrame, window: int = 30) -> dict:
        """
        Detect if sensor is noisy (high variance)
        """
        recent = history['weight_g'].tail(window)

        # Calculate coefficient of variation
        cv = recent.std() / recent.mean()

        # Typical CV for stable scale should be < 0.1%
        if cv > 0.005:  # 0.5%
            return {
                'anomaly': True,
                'type': 'noisy_sensor',
                'severity': 'WARN',
                'cv': cv,
                'message': f'Sensor noise high: CV = {cv*100:.3f}%'
            }

        return {'anomaly': False}
```

## 5. Digital Twin

### 5.1 Concept

A **Digital Twin** is a virtual representation of the physical spinning process that:
- Simulates "what-if" scenarios
- Predicts quality outcomes from process parameters
- Detects divergence between predicted and actual quality (maintenance signal)

### 5.2 State-Space Model

```python
# ml/digital-twin/state_space_model.py

import numpy as np
from scipy.integrate import odeint
from sklearn.linear_model import LinearRegression
import pandas as pd

class SpinningProcessDigitalTwin:
    """
    State-space model of spinning process
    State variables: sliver quality metrics
    Control variables: machine parameters (draft, speed, autoleveller)
    """

    def __init__(self, machine_id: str):
        self.machine_id = machine_id
        self.state_model = None
        self.process_gain = None
        self.calibration_date = None

    def calibrate(self, historical_data: pd.DataFrame):
        """
        Calibrate model from historical data
        Learns relationship between:
        - Inputs: draft, speed, autoleveller setting, cotton properties
        - Outputs: CV%, G%, mean weight
        """
        # Features (inputs)
        X = historical_data[[
            'draft',
            'machine_speed',
            'autoleveller_correction',
            'micronaire',
            'staple_length',
            'doubling'
        ]].values

        # Targets (outputs)
        y_cv = historical_data['cv_pct'].values
        y_g = historical_data['g_pct'].values
        y_mean = historical_data['mean_weight'].values

        # Train separate models for each output
        self.cv_model = LinearRegression()
        self.cv_model.fit(X, y_cv)

        self.g_model = LinearRegression()
        self.g_model.fit(X, y_g)

        self.mean_model = LinearRegression()
        self.mean_model.fit(X, y_mean)

        # Calculate process gain (sensitivity)
        # ∂CV% / ∂draft
        self.process_gain = {
            'draft_to_cv': self.cv_model.coef_[0],
            'speed_to_cv': self.cv_model.coef_[1],
            'autoleveller_to_cv': self.cv_model.coef_[2]
        }

        self.calibration_date = pd.Timestamp.now()

        print(f"Digital Twin calibrated for {self.machine_id}")
        print(f"Process gains: {self.process_gain}")

    def predict(self, process_params: dict) -> dict:
        """
        Predict quality from process parameters
        process_params: {
            'draft': float,
            'machine_speed': float,
            'autoleveller_correction': float,
            'micronaire': float,
            'staple_length': float,
            'doubling': int
        }
        """
        X = np.array([[
            process_params['draft'],
            process_params['machine_speed'],
            process_params['autoleveller_correction'],
            process_params['micronaire'],
            process_params['staple_length'],
            process_params['doubling']
        ]])

        prediction = {
            'cv_pct': float(self.cv_model.predict(X)[0]),
            'g_pct': float(self.g_model.predict(X)[0]),
            'mean_weight': float(self.mean_model.predict(X)[0])
        }

        return prediction

    def simulate_scenario(self, base_params: dict, changes: dict) -> dict:
        """
        Simulate "what-if" scenario
        Example: "What if I increase speed by 10%?"
        """
        # Apply changes to base parameters
        new_params = base_params.copy()
        new_params.update(changes)

        # Predict new quality
        predicted_quality = self.predict(new_params)

        # Calculate impact
        base_quality = self.predict(base_params)

        impact = {
            'cv_change': predicted_quality['cv_pct'] - base_quality['cv_pct'],
            'g_change': predicted_quality['g_pct'] - base_quality['g_pct'],
            'mean_change': predicted_quality['mean_weight'] - base_quality['mean_weight']
        }

        return {
            'scenario': changes,
            'predicted_quality': predicted_quality,
            'impact': impact,
            'recommendation': self._generate_recommendation(impact)
        }

    def _generate_recommendation(self, impact: dict) -> str:
        """Generate human-readable recommendation"""
        recommendations = []

        if impact['cv_change'] > 0.1:
            recommendations.append(
                f"CV% will increase by {impact['cv_change']:.2f}% - consider reducing speed"
            )

        if impact['g_change'] < -0.5:
            recommendations.append(
                f"G% will drop by {abs(impact['g_change']):.2f}% - check draft setting"
            )

        if not recommendations:
            recommendations.append("Changes look acceptable")

        return ". ".join(recommendations)

    def detect_divergence(self, actual_quality: dict, predicted_quality: dict) -> dict:
        """
        Detect divergence between predicted and actual quality
        Large divergence indicates model drift or machine degradation
        """
        divergence = {
            'cv_error': abs(actual_quality['cv_pct'] - predicted_quality['cv_pct']),
            'g_error': abs(actual_quality['g_pct'] - predicted_quality['g_pct']),
            'mean_error': abs(actual_quality['mean_weight'] - predicted_quality['mean_weight'])
        }

        # Thresholds for concern
        thresholds = {
            'cv_error': 0.5,  # 0.5% CV error
            'g_error': 1.0,   # 1% G error
            'mean_error': 0.5 # 0.5g error
        }

        is_divergent = any(
            divergence[key] > thresholds[key]
            for key in divergence
        )

        if is_divergent:
            return {
                'divergent': True,
                'severity': 'WARN',
                'divergence': divergence,
                'likely_cause': self._diagnose_divergence(divergence),
                'recommendation': 'Consider recalibrating digital twin or scheduling maintenance'
            }

        return {'divergent': False}

    def _diagnose_divergence(self, divergence: dict) -> str:
        """Diagnose likely cause of divergence"""
        if divergence['cv_error'] > divergence['g_error']:
            return "Machine instability (load cell, draft variation)"
        elif divergence['g_error'] > divergence['cv_error']:
            return "Draft or autoleveller calibration drift"
        else:
            return "Multiple factors (cotton + machine)"

    def recalibrate(self, new_data: pd.DataFrame):
        """Recalibrate model with new data"""
        self.calibrate(new_data)
        print(f"Digital Twin recalibrated on {self.calibration_date}")
```

### 5.3 Digital Twin API

```python
# ml/digital-twin/api.py

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Dict

app = FastAPI(title="Digital Twin Service")

# Store digital twins in memory (use Redis/DB in production)
digital_twins = {}

class ProcessParams(BaseModel):
    machine_id: str
    draft: float
    machine_speed: float
    autoleveller_correction: float
    micronaire: float
    staple_length: float
    doubling: int

class ScenarioRequest(BaseModel):
    machine_id: str
    base_params: ProcessParams
    changes: Dict[str, float]

@app.post("/v1/digital-twin/predict")
async def predict_quality(params: ProcessParams):
    """Predict quality from process parameters"""
    if params.machine_id not in digital_twins:
        raise HTTPException(status_code=404, detail="Digital twin not found")

    twin = digital_twins[params.machine_id]
    prediction = twin.predict(params.dict())

    return {
        "machine_id": params.machine_id,
        "prediction": prediction,
        "model_calibration_date": twin.calibration_date
    }

@app.post("/v1/digital-twin/simulate")
async def simulate_scenario(request: ScenarioRequest):
    """Simulate what-if scenario"""
    if request.machine_id not in digital_twins:
        raise HTTPException(status_code=404, detail="Digital twin not found")

    twin = digital_twins[request.machine_id]
    result = twin.simulate_scenario(
        request.base_params.dict(),
        request.changes
    )

    return result

@app.post("/v1/digital-twin/calibrate")
async def calibrate_twin(machine_id: str, data_path: str):
    """Recalibrate digital twin with new data"""
    # Load data
    df = pd.read_parquet(data_path)

    # Create or update twin
    if machine_id not in digital_twins:
        digital_twins[machine_id] = SpinningProcessDigitalTwin(machine_id)

    twin = digital_twins[machine_id]
    twin.calibrate(df)

    return {
        "status": "calibrated",
        "machine_id": machine_id,
        "calibration_date": twin.calibration_date,
        "process_gains": twin.process_gain
    }

@app.get("/v1/digital-twin/{machine_id}/status")
async def get_twin_status(machine_id: str):
    """Get digital twin status"""
    if machine_id not in digital_twins:
        raise HTTPException(status_code=404, detail="Digital twin not found")

    twin = digital_twins[machine_id]

    return {
        "machine_id": machine_id,
        "calibration_date": twin.calibration_date,
        "process_gains": twin.process_gain,
        "status": "active"
    }
```

## 6. Model Training Infrastructure

### 6.1 Training Pipeline (Azure ML / SageMaker)

```yaml
# ml/pipelines/training_pipeline.yml

name: quality-prediction-training
description: Train predictive quality model

parameters:
  - name: start_date
    type: string
    default: "2024-01-01"
  - name: end_date
    type: string
    default: "2024-06-01"
  - name: model_type
    type: string
    default: "lightgbm"  # or "tft"
  - name: target
    type: string
    default: "will_fail"

steps:
  - name: data_extraction
    type: python
    source:
      type: file
      path: steps/extract_data.py
    parameters:
      start_date: ${{parameters.start_date}}
      end_date: ${{parameters.end_date}}

  - name: feature_engineering
    type: python
    source:
      type: file
      path: steps/feature_engineering.py
    depends_on:
      - data_extraction

  - name: model_training
    type: python
    source:
      type: file
      path: steps/train_model.py
    parameters:
      model_type: ${{parameters.model_type}}
      target: ${{parameters.target}}
    depends_on:
      - feature_engineering

  - name: model_evaluation
    type: python
    source:
      type: file
      path: steps/evaluate_model.py
    depends_on:
      - model_training

  - name: model_registration
    type: python
    source:
      type: file
      path: steps/register_model.py
    depends_on:
      - model_evaluation
    condition: ${{steps.model_evaluation.outputs.accuracy}} > 0.75
```

### 6.2 Model Registry (MLflow)

```python
# ml/registry/model_registry.py

import mlflow
from mlflow.tracking import MlflowClient

class ModelRegistry:
    """Manage ML model versions and deployment"""

    def __init__(self, tracking_uri: str):
        mlflow.set_tracking_uri(tracking_uri)
        self.client = MlflowClient()

    def log_model(self, model, model_name: str, metrics: dict, params: dict):
        """Log model to MLflow"""
        with mlflow.start_run(run_name=model_name) as run:
            # Log parameters
            mlflow.log_params(params)

            # Log metrics
            mlflow.log_metrics(metrics)

            # Log model
            if isinstance(model, lgb.Booster):
                mlflow.lightgbm.log_model(model, "model")
            elif isinstance(model, xgb.XGBClassifier):
                mlflow.xgboost.log_model(model, "model")
            else:
                mlflow.sklearn.log_model(model, "model")

            return run.info.run_id

    def promote_to_production(self, model_name: str, version: int):
        """Promote model version to production"""
        self.client.transition_model_version_stage(
            name=model_name,
            version=version,
            stage="Production"
        )

    def get_production_model(self, model_name: str):
        """Get current production model"""
        model_version = self.client.get_latest_versions(
            model_name,
            stages=["Production"]
        )[0]

        return model_version

    def compare_models(self, model_name: str, version_a: int, version_b: int):
        """Compare two model versions"""
        run_a = self.client.get_run(f"models:/{model_name}/{version_a}")
        run_b = self.client.get_run(f"models:/{model_name}/{version_b}")

        comparison = {
            'version_a': {
                'accuracy': run_a.data.metrics.get('accuracy'),
                'mae': run_a.data.metrics.get('mae')
            },
            'version_b': {
                'accuracy': run_b.data.metrics.get('accuracy'),
                'mae': run_b.data.metrics.get('mae')
            }
        }

        return comparison
```

## 7. Model Deployment

### 7.1 Edge Deployment (ONNX)

```python
# ml/deployment/edge_inference.py

import onnxruntime as ort
import numpy as np

class EdgeModelInference:
    """Run ML model on edge device (Raspberry Pi)"""

    def __init__(self, model_path: str):
        # Load ONNX model
        self.session = ort.InferenceSession(
            model_path,
            providers=['CPUExecutionProvider']
        )

        # Get input/output names
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name

    def predict(self, features: np.ndarray) -> np.ndarray:
        """
        Run inference
        Args:
            features: Input features (batch_size, feature_dim)
        Returns:
            predictions: (batch_size, num_classes)
        """
        # Run inference
        outputs = self.session.run(
            [self.output_name],
            {self.input_name: features.astype(np.float32)}
        )

        return outputs[0]

    def predict_failure_probability(self, sample_sequence: list) -> float:
        """
        Predict probability of quality failure
        sample_sequence: List of last N samples
        """
        # Prepare features
        features = self._prepare_features(sample_sequence)

        # Run inference
        predictions = self.predict(features)

        # Return probability of failure (class 1)
        return float(predictions[0][1])

    def _prepare_features(self, samples: list) -> np.ndarray:
        """Prepare features from raw samples"""
        # Extract features (same as training)
        weights = [s['weight_g'] for s in samples]

        features = np.array([[
            np.mean(weights),
            np.std(weights),
            np.max(weights) - np.min(weights),
            samples[-1]['hour'],
            samples[-1]['day_of_week']
        ]])

        return features
```

### 7.2 Cloud Deployment (FastAPI)

```python
# ml/deployment/cloud_api.py

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import mlflow.pyfunc
import numpy as np

app = FastAPI(title="ML Prediction Service")

# Load model from MLflow
model = mlflow.pyfunc.load_model("models:/predictive-quality/Production")

class PredictionRequest(BaseModel):
    machine_id: str
    features: list[float]

class PredictionResponse(BaseModel):
    machine_id: str
    prediction: float
    confidence: float
    model_version: str

@app.post("/v1/ml/predict", response_model=PredictionResponse)
async def predict_quality(request: PredictionRequest):
    """Predict quality failure probability"""
    try:
        # Prepare input
        features = np.array([request.features])

        # Run prediction
        prediction = model.predict(features)[0]
        confidence = 1.0 - abs(prediction - 0.5) * 2  # Distance from 0.5

        return PredictionResponse(
            machine_id=request.machine_id,
            prediction=float(prediction),
            confidence=float(confidence),
            model_version="v2.3.1"
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/v1/ml/health")
async def health_check():
    """Health check"""
    return {"status": "healthy", "model_loaded": model is not None}
```

## 8. Model Monitoring

### 8.1 Drift Detection

```python
# ml/monitoring/drift_detector.py

from scipy import stats
import numpy as np

class ModelMonitor:
    """Monitor model performance and data drift"""

    def __init__(self, reference_data: np.ndarray):
        """
        Args:
            reference_data: Training data distribution (baseline)
        """
        self.reference_data = reference_data
        self.reference_mean = np.mean(reference_data, axis=0)
        self.reference_std = np.std(reference_data, axis=0)

    def detect_drift(self, new_data: np.ndarray, threshold: float = 0.05) -> dict:
        """
        Detect data drift using KS test
        Returns: {
            'drift_detected': bool,
            'p_value': float,
            'features_drifted': list
        }
        """
        drifted_features = []

        for i in range(new_data.shape[1]):
            # Kolmogorov-Smirnov test
            statistic, p_value = stats.ks_2samp(
                self.reference_data[:, i],
                new_data[:, i]
            )

            if p_value < threshold:
                drifted_features.append({
                    'feature_index': i,
                    'ks_statistic': statistic,
                    'p_value': p_value
                })

        return {
            'drift_detected': len(drifted_features) > 0,
            'p_value': min(f['p_value'] for f in drifted_features) if drifted_features else 1.0,
            'features_drifted': drifted_features,
            'recommendation': 'Retrain model' if len(drifted_features) > 2 else 'Monitor closely'
        }

    def calculate_psi(self, new_data: np.ndarray, bins: int = 10) -> float:
        """
        Calculate Population Stability Index (PSI)
        PSI > 0.2 indicates significant drift
        """
        # Bin reference data
        ref_percentiles = np.percentile(self.reference_data, np.linspace(0, 100, bins + 1))

        # Count observations in each bin
        ref_counts, _ = np.histogram(self.reference_data, bins=ref_percentiles)
        new_counts, _ = np.histogram(new_data, bins=ref_percentiles)

        # Calculate percentages
        ref_pct = ref_counts / len(self.reference_data)
        new_pct = new_counts / len(new_data)

        # Add small constant to avoid division by zero
        ref_pct = np.maximum(ref_pct, 0.0001)
        new_pct = np.maximum(new_pct, 0.0001)

        # Calculate PSI
        psi = np.sum((new_pct - ref_pct) * np.log(new_pct / ref_pct))

        return float(psi)
```

## 9. ML Infrastructure

### 9.1 Technology Stack

| Component | Technology | Purpose |
|-----------|-----------|---------|
| **Training** | Azure ML / SageMaker | Managed ML training |
| **Experiment Tracking** | MLflow | Version control, metrics |
| **Feature Store** | Feast | Feature management |
| **Model Registry** | MLflow | Model versioning |
| **Inference (Cloud)** | FastAPI + ONNX | Real-time predictions |
| **Inference (Edge)** | ONNX Runtime | Edge predictions |
| **Monitoring** | Prometheus + Grafana | Model performance |
| **Scheduling** | Airflow / Prefect | Training pipelines |

### 9.2 Training Schedule

| Model | Frequency | Trigger |
|-------|-----------|---------|
| Predictive Quality | Weekly | New data available |
| Root Cause Analysis | Monthly | New failure labels |
| Anomaly Detection | Daily | New normal data |
| Digital Twin | Weekly | New process data |

## 10. Model Performance Targets

| Model | Metric | Target |
|-------|--------|--------|
| Predictive Quality | AUC-ROC | > 0.85 |
| Predictive Quality | Precision | > 0.80 |
| Predictive Quality | Recall | > 0.75 |
| Root Cause Analysis | Accuracy | > 0.75 |
| Anomaly Detection | F1-Score | > 0.80 |
| Digital Twin | MAE (CV%) | < 0.3% |

## 11. Future Enhancements

1. **Reinforcement Learning** - Optimize process parameters automatically
2. **Computer Vision** - Sliver web inspection at card delivery
3. **Transfer Learning** - Adapt models across mills
4. **Federated Learning** - Train across mills without sharing data
5. **Explainable AI** - SHAP values for every prediction