"""
Calculation Engine Service
Computes G%, CV%, SD, Mean and other quality parameters
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime
import numpy as np
from scipy import stats
import logging


logger = logging.getLogger(__name__)
app = FastAPI(title="Calculation Engine", version="1.0.0")


# ============================================
# Data Models
# ============================================

class SampleInput(BaseModel):
    """Single sample input"""
    sample_id: str
    lot_id: str
    machine_id: str
    operator_id: str
    shift: str
    weight_g: float = Field(..., gt=0, description="Weight in grams")
    nominal_g: float = Field(..., gt=0, description="Nominal weight in grams")
    ts: datetime
    stable_ms: int


class LotQualityRequest(BaseModel):
    """Request to calculate quality for a lot"""
    lot_id: str
    samples: List[SampleInput]
    nominal_g: float
    cv_limit: float = Field(..., gt=0)
    g_lo: float = Field(..., ge=0, le=200)
    g_hi: float = Field(..., ge=0, le=200)


class QualityResult(BaseModel):
    """Quality calculation result"""
    lot_id: str
    n: int
    mean_g: float
    sd_g: float
    cv_pct: float
    g_pct: float
    u_pct: Optional[float] = None
    verdict: str  # PASS, FAIL, WARNING
    computed_at: datetime


class ValidationResult(BaseModel):
    """Sample validation result"""
    valid: bool
    error_code: Optional[str] = None
    error_message: Optional[str] = None


# ============================================
# Calculation Functions
# ============================================

class QualityCalculator:
    """Core quality calculation engine"""

    @staticmethod
    def calculate_mean(weights: List[float]) -> float:
        """Calculate arithmetic mean"""
        return np.mean(weights)

    @staticmethod
    def calculate_sd(weights: List[float]) -> float:
        """Calculate sample standard deviation (n-1)"""
        if len(weights) < 2:
            return 0.0
        return np.std(weights, ddof=1)

    @staticmethod
    def calculate_cv_percent(mean: float, sd: float) -> float:
        """Calculate Coefficient of Variation %"""
        if mean == 0:
            return 0.0
        return (sd / mean) * 100

    @staticmethod
    def calculate_g_percent(mean: float, nominal: float) -> float:
        """Calculate Grade % vs nominal"""
        if nominal == 0:
            return 0.0
        return ( (mean / nominal) * 15.432)/6

    @staticmethod
    def calculate_u_percent(cv_percent: float, n: int) -> Optional[float]:
        """
        Calculate Irregularity % using Martindale approximation
        Only valid when n >= 30
        """
        if n < 30:
            return None
        # U% ≈ CV% × 0.8 (Martindale)
        return cv_percent * 0.8

    @staticmethod
    def determine_verdict(
        cv_pct: float,
        g_pct: float,
        cv_limit: float,
        g_lo: float,
        g_hi: float
    ) -> str:
        """
        Determine PASS/FAIL/WARNING based on limits
        """
        cv_pass = cv_pct <= cv_limit
        g_pass = g_lo <= g_pct <= g_hi

        if cv_pass and g_pass:
            return "PASS"
        elif cv_pct > cv_limit * 1.5 or not (g_lo * 0.9 <= g_pct <= g_hi * 1.1):
            return "FAIL"
        else:
            return "WARNING"

    @staticmethod
    def calculate_trend_slope(weights: List[float]) -> float:
        """
        Calculate trend using Theil-Sen estimator (robust to outliers)
        Returns slope in g per sample
        """
        if len(weights) < 3:
            return 0.0

        # Theil-Sen estimator
        x = np.arange(len(weights))
        slope, intercept, _, _ = stats.theilslopes(weights, x)
        return slope

    @staticmethod
    def detect_outlier(
        weight: float,
        mean: float,
        sd: float,
        threshold_sigma: float = 4.0
    ) -> bool:
        """
        Detect if weight is an outlier (> threshold_sigma from mean)
        """
        if sd == 0:
            return False
        z_score = abs(weight - mean) / sd
        return z_score > threshold_sigma


class SampleValidator:
    """Validates individual samples"""

    @staticmethod
    def validate_weight(
        weight_g: float,
        nominal_g: float
    ) -> ValidationResult:
        """
        Validate sample weight against thresholds
        """
        # Check minimum (0.5 × nominal)
        min_weight = 0.5 * nominal_g
        if weight_g < min_weight:
            return ValidationResult(
                valid=False,
                error_code="WEIGHT_TOO_LOW",
                error_message=f"Weight {weight_g:.2f}g below minimum ({min_weight:.2f}g) - Empty pan?"
            )

        # Check maximum (1.5 × nominal)
        max_weight = 1.5 * nominal_g
        if weight_g > max_weight:
            return ValidationResult(
                valid=False,
                error_code="WEIGHT_TOO_HIGH",
                error_message=f"Weight {weight_g:.2f}g above maximum ({max_weight:.2f}g) - Double sample?"
            )

        return ValidationResult(valid=True)

    @staticmethod
    def validate_sample_count(n: int, min_count: int = 3) -> ValidationResult:
        """
        Validate minimum sample count for statistical significance
        """
        if n < min_count:
            return ValidationResult(
                valid=False,
                error_code="INSUFFICIENT_SAMPLES",
                error_message=f"Need at least {min_count} samples for reliable statistics (have {n})"
            )

        return ValidationResult(valid=True)


# ============================================
# API Endpoints
# ============================================

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "calculation-engine"}


@app.post("/v1/validate-sample", response_model=ValidationResult)
async def validate_sample(weight_g: float, nominal_g: float):
    """
    Validate a single sample weight
    """
    try:
        validator = SampleValidator()
        result = validator.validate_weight(weight_g, nominal_g)
        return result

    except Exception as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/v1/calculate-lot", response_model=QualityResult)
async def calculate_lot_quality(request: LotQualityRequest):
    """
    Calculate quality metrics for a complete lot
    """
    try:
        # Extract weights
        weights = [s.weight_g for s in request.samples]
        n = len(weights)

        # Validate sample count
        validator = SampleValidator()
        count_valid = validator.validate_sample_count(n)
        if not count_valid.valid:
            raise HTTPException(status_code=400, detail=count_valid.error_message)

        # Calculate statistics
        calculator = QualityCalculator()
        mean_g = calculator.calculate_mean(weights)
        sd_g = calculator.calculate_sd(weights)
        cv_pct = calculator.calculate_cv_percent(mean_g, sd_g)
        g_pct = calculator.calculate_g_percent(mean_g, request.nominal_g)
        u_pct = calculator.calculate_u_percent(cv_pct, n)

        # Determine verdict
        verdict = calculator.determine_verdict(
            cv_pct, g_pct,
            request.cv_limit,
            request.g_lo,
            request.g_hi
        )

        # Calculate trend
        trend_slope = calculator.calculate_trend_slope(weights)

        logger.info(
            f"Lot {request.lot_id}: n={n}, mean={mean_g:.3f}g, "
            f"SD={sd_g:.3f}g, CV%={cv_pct:.2f}%, G%={g_pct:.2f}%, "
            f"verdict={verdict}, trend={trend_slope:.4f}g/sample"
        )

        result = QualityResult(
            lot_id=request.lot_id,
            n=n,
            mean_g=round(mean_g, 3),
            sd_g=round(sd_g, 3),
            cv_pct=round(cv_pct, 3),
            g_pct=round(g_pct, 3),
            u_pct=round(u_pct, 3) if u_pct is not None else None,
            verdict=verdict,
            computed_at=datetime.utcnow()
        )

        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Calculation error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Calculation failed: {str(e)}")


@app.post("/v1/calculate-incremental")
async def calculate_incremental(
    lot_id: str,
    new_weight: float,
    existing_samples: List[float],
    nominal_g: float,
    cv_limit: float,
    g_lo: float,
    g_hi: float
):
    """
    Incrementally update quality metrics with new sample
    More efficient than recalculating entire lot
    """
    try:
        # Add new weight to existing samples
        all_weights = existing_samples + [new_weight]
        n = len(all_weights)

        # Calculate statistics
        calculator = QualityCalculator()
        mean_g = calculator.calculate_mean(all_weights)
        sd_g = calculator.calculate_sd(all_weights)
        cv_pct = calculator.calculate_cv_percent(mean_g, sd_g)
        g_pct = calculator.calculate_g_percent(mean_g, nominal_g)

        # Determine verdict
        verdict = calculator.determine_verdict(
            cv_pct, g_pct,
            cv_limit, g_lo, g_hi
        )

        # Check for outlier
        is_outlier = calculator.detect_outlier(new_weight, mean_g, sd_g)

        result = {
            "lot_id": lot_id,
            "n": n,
            "mean_g": round(mean_g, 3),
            "sd_g": round(sd_g, 3),
            "cv_pct": round(cv_pct, 3),
            "g_pct": round(g_pct, 3),
            "verdict": verdict,
            "is_outlier": is_outlier,
            "computed_at": datetime.utcnow().isoformat() + "Z"
        }

        return result

    except Exception as e:
        logger.error(f"Incremental calculation error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/v1/detect-anomaly")
async def detect_anomaly(
    weights: List[float],
    window_size: int = 10
):
    """
    Detect anomalies in recent samples using EWMA
    """
    try:
        if len(weights) < 3:
            return {"anomaly": False, "reason": "Insufficient data"}

        calculator = QualityCalculator()

        # Calculate recent statistics
        recent = weights[-window_size:] if len(weights) >= window_size else weights
        mean = calculator.calculate_mean(recent)
        sd = calculator.calculate_sd(recent)

        # EWMA (Exponentially Weighted Moving Average)
        alpha = 0.3  # Smoothing factor
        ewma = [recent[0]]
        for i in range(1, len(recent)):
            ewma.append(alpha * recent[i] + (1 - alpha) * ewma[-1])

        # Check if latest weight deviates significantly from EWMA
        latest = weights[-1]
        ewma_latest = ewma[-1]

        # Anomaly if deviation > 3σ from EWMA
        threshold = 3 * sd if sd > 0 else 0.01
        deviation = abs(latest - ewma_latest)

        is_anomaly = deviation > threshold

        result = {
            "anomaly": is_anomaly,
            "latest_weight": latest,
            "ewma": round(ewma_latest, 3),
            "mean": round(mean, 3),
            "sd": round(sd, 3),
            "deviation": round(deviation, 3),
            "threshold": round(threshold, 3),
            "severity": "HIGH" if deviation > 2 * threshold else "MEDIUM" if is_anomaly else "LOW"
        }

        return result

    except Exception as e:
        logger.error(f"Anomaly detection error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/v1/calculate-trend")
async def calculate_trend(
    lot_means: List[float],
    method: str = "theil-sen"
):
    """
    Calculate trend across multiple lots
    Methods: theil-sen (robust), linear (OLS)
    """
    try:
        if len(lot_means) < 3:
            return {"trend": "insufficient_data", "slope": 0.0}

        x = np.arange(len(lot_means))

        if method == "theil-sen":
            # Robust to outliers
            slope, intercept, lo_slope, up_slope = stats.theilslopes(lot_means, x)
            method_used = "Theil-Sen"
        else:
            # Ordinary Least Squares
            slope, intercept, r_value, p_value, std_err = stats.linregress(x, lot_means)
            method_used = "OLS"

        # Determine trend direction
        if abs(slope) < 0.001:
            trend_direction = "stable"
        elif slope > 0:
            trend_direction = "increasing"
        else:
            trend_direction = "decreasing"

        result = {
            "method": method_used,
            "slope": round(slope, 6),
            "intercept": round(intercept, 3),
            "trend": trend_direction,
            "r_squared": round(r_value ** 2, 3) if method == "linear" else None,
            "data_points": len(lot_means),
            "interpretation": f"Quality {'improving' if slope < 0 else 'deteriorating' if slope > 0 else 'stable'}"
        }

        return result

    except Exception as e:
        logger.error(f"Trend calculation error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# Batch Calculations
# ============================================

@app.post("/v1/batch-validate")
async def batch_validate(
    samples: List[dict],
    nominal_g: float
):
    """
    Validate multiple samples at once
    """
    try:
        validator = SampleValidator()
        results = []

        for sample in samples:
            weight = sample.get("weight_g")
            if weight is None:
                continue

            validation = validator.validate_weight(weight, nominal_g)
            results.append({
                "sample_id": sample.get("sample_id"),
                "weight_g": weight,
                "valid": validation.valid,
                "error_code": validation.error_code,
                "error_message": validation.error_message
            })

        valid_count = sum(1 for r in results if r["valid"])
        invalid_count = len(results) - valid_count

        return {
            "total": len(results),
            "valid": valid_count,
            "invalid": invalid_count,
            "results": results
        }

    except Exception as e:
        logger.error(f"Batch validation error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# Statistics & Analytics
# ============================================

@app.get("/v1/statistics/summary")
async def get_statistics_summary(
    weights: List[float],
    nominal_g: float
):
    """
    Get comprehensive statistics for a set of weights
    """
    try:
        calculator = QualityCalculator()

        mean = calculator.calculate_mean(weights)
        sd = calculator.calculate_sd(weights)
        cv = calculator.calculate_cv_percent(mean, sd)
        g = calculator.calculate_g_percent(mean, nominal_g)

        # Additional statistics
        median = np.median(weights)
        q1, q3 = np.percentile(weights, [25, 75])
        iqr = q3 - q1
        min_w = min(weights)
        max_w = max(weights)
        range_w = max_w - min_w

        # Normality test (Shapiro-Wilk)
        if len(weights) >= 3:
            shapiro_stat, shapiro_p = stats.shapiro(weights)
            is_normal = shapiro_p > 0.05
        else:
            shapiro_stat, shapiro_p, is_normal = None, None, None

        return {
            "count": len(weights),
            "mean": round(mean, 3),
            "median": round(median, 3),
            "sd": round(sd, 3),
            "cv_percent": round(cv, 3),
            "g_percent": round(g, 3),
            "min": round(min_w, 3),
            "max": round(max_w, 3),
            "range": round(range_w, 3),
            "q1": round(q1, 3),
            "q3": round(q3, 3),
            "iqr": round(iqr, 3),
            "normality": {
                "test": "Shapiro-Wilk",
                "statistic": shapiro_stat,
                "p_value": shapiro_p,
                "is_normal": is_normal
            }
        }

    except Exception as e:
        logger.error(f"Statistics error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)