# API Architecture
## Spinning Mill Quality Monitoring Platform

## 1. API Gateway Overview

**Technology:** Python FastAPI  
**Authentication:** OIDC/JWT + mTLS for devices  
**Rate Limiting:** Per-gateway certificate + per-user  
**Versioning:** URL path (`/v1/`, `/v2/`)  
**Format:** JSON (OpenAPI 3.1)  
**Idempotency:** Idempotency-Key header for POST requests

## 2. Base URLs

```
Production:  https://api.mill-quality.example.com/v1
Staging:     https://api-staging.mill-quality.example.com/v1
Local:       http://localhost:8000/v1
```

## 3. Authentication

### 3.1 Operator/User Authentication (OIDC)

```http
POST /v1/auth/token
Content-Type: application/x-www-form-urlencoded

grant_type=password&username=OP-2391&password=******
```

**Response:**
```json
{
  "access_token": "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "Bearer",
  "expires_in": 900,
  "refresh_token": "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

**Usage:**
```http
GET /v1/lots/current
Authorization: Bearer eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9...
```

### 3.2 Device Authentication (mTLS)

Edge gateways authenticate using X.509 certificates:

```http
POST /v1/samples
Client-Certificate: <gateway-cert.pem>
Content-Type: application/json

{
  "sample_id": "01HF8...",
  "lot_id": "C-2026-0622-014",
  ...
}
```

### 3.3 RFID Authentication (Operators)

```http
POST /v1/auth/rfid
Content-Type: application/json

{
  "rfid_tag": "04:A3:5B:2D:8F:91",
  "gateway_id": "GW-CARD-07"
}
```

**Response:**
```json
{
  "access_token": "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9...",
  "operator_id": "OP-2391",
  "operator_name": "Ravi Kumar",
  "expires_in": 900
}
```

## 4. Core API Endpoints

### 4.1 Samples

#### Submit Sample (Edge Gateway)

```http
POST /v1/samples
Authorization: Bearer <gateway-token>
Content-Type: application/json
Idempotency-Key: <unique-key>

{
  "sample_id": "01HF8K2J3M4N5P6Q7R8S9T0UV",  // ULID
  "lot_id": "C-2026-0622-014",
  "machine_id": "CARD-07",
  "operator_id": "OP-2391",
  "shift": "B",
  "weight_g": 38.42,
  "nominal_g": 38.30,
  "ts": "2026-06-22T11:42:08.412Z",
  "scale": {
    "brand": "Mettler",
    "model": "MS3002",
    "serial": "B23456789"
  },
  "stable_ms": 820,
  "gateway_id": "GW-CARD-07"
}
```

**Response:** `201 Created`
```json
{
  "sample_id": "01HF8K2J3M4N5P6Q7R8S9T0UV",
  "status": "accepted",
  "calculated": {
    "mean_g": 38.422,
    "sd_g": 0.155,
    "cv_pct": 0.40,
    "g_pct": 100.32,
    "verdict": "PASS"
  },
  "ts": "2026-06-22T11:42:08.412Z"
}
```

**Error Responses:**
```json
// 400 Bad Request - Validation error
{
  "error": "validation_error",
  "message": "Weight 15.2g is below minimum threshold (0.5 × nominal = 19.15g)",
  "field": "weight_g",
  "code": "WEIGHT_TOO_LOW"
}

// 409 Conflict - Duplicate sample
{
  "error": "duplicate_sample",
  "message": "Sample with this idempotency key already exists",
  "sample_id": "01HF8K2J3M4N5P6Q7R8S9T0UV"
}
```

#### Get Samples for Lot

```http
GET /v1/lots/{lot_id}/samples
Authorization: Bearer <user-token>
```

**Response:** `200 OK`
```json
{
  "lot_id": "C-2026-0622-014",
  "machine_code": "CARD-07",
  "dept_code": "CARD",
  "samples": [
    {
      "sample_id": "01HF8...",
      "weight_g": 38.42,
      "ts": "2026-06-22T11:42:08.412Z",
      "operator_name": "Ravi Kumar",
      "shift": "B",
      "verdict": "PASS"
    }
  ],
  "pagination": {
    "total": 10,
    "page": 1,
    "page_size": 50
  }
}
```

#### Get Live Sample Stream (SSE)

```http
GET /v1/machines/{machine_id}/live
Authorization: Bearer <user-token>
Accept: text/event-stream
```

**Response:** `200 OK` (Server-Sent Events)
```
event: sample
data: {"sample_id":"01HF8...","weight_g":38.42,"verdict":"PASS","ts":"2026-06-22T11:42:08.412Z"}

event: alert
data: {"code":"CV_HIGH","severity":"WARN","message":"CV% exceeded limit"}

event: status
data: {"status":"online","samples_today":47}
```

### 4.2 Lots

#### Get Current Lot

```http
GET /v1/lots/current
Authorization: Bearer <user-token>
Query Params:
  - machine_id: UUID (optional, defaults to operator's assigned machine)
```

**Response:** `200 OK`
```json
{
  "lot_id": "C-2026-0622-014",
  "code": "C-2026-0622-014",
  "machine_code": "CARD-07",
  "dept_code": "CARD",
  "operator_name": "Ravi Kumar",
  "shift": "B",
  "nominal_g": 38.30,
  "sample_count_target": 10,
  "sample_count_actual": 7,
  "status": "open",
  "opened_at": "2026-06-22T08:00:00Z",
  "progress_pct": 70,
  "quality": {
    "mean_g": 38.422,
    "sd_g": 0.155,
    "cv_pct": 0.40,
    "g_pct": 100.32,
    "verdict": "PASS"
  }
}
```

#### Create Lot

```http
POST /v1/lots
Authorization: Bearer <supervisor-token>
Content-Type: application/json

{
  "machine_id": "CARD-07",
  "operator_id": "OP-2391",
  "shift": "B",
  "cotton_mix_id": "CM-2026-045",
  "sample_count_target": 10,
  "nominal_g": 38.30
}
```

**Response:** `201 Created`
```json
{
  "lot_id": "C-2026-0622-014",
  "code": "C-2026-0622-014",
  "status": "open",
  "opened_at": "2026-06-22T11:45:00Z"
}
```

#### Close Lot

```http
POST /v1/lots/{lot_id}/close
Authorization: Bearer <operator-token>
Content-Type: application/json

{
  "notes": "Lot completed normally"
}
```

**Response:** `200 OK`
```json
{
  "lot_id": "C-2026-0622-014",
  "status": "closed",
  "closed_at": "2026-06-22T12:30:00Z",
  "quality": {
    "n": 10,
    "mean_g": 38.422,
    "sd_g": 0.155,
    "cv_pct": 0.40,
    "g_pct": 100.32,
    "verdict": "PASS"
  }
}
```

### 4.3 Machines

#### Get Machine Status

```http
GET /v1/machines/{machine_id}
Authorization: Bearer <user-token>
```

**Response:** `200 OK`
```json
{
  "machine_id": "CARD-07",
  "code": "CARD-07",
  "dept_code": "CARD",
  "status": "active",
  "scale": {
    "brand": "Mettler",
    "model": "MS3002",
    "serial": "B23..."
  },
  "gateway": {
    "gateway_id": "GW-CARD-07",
    "status": "online",
    "last_seen": "2026-06-22T11:42:08Z",
    "uptime_seconds": 86400
  },
  "current_lot": {
    "lot_id": "C-2026-0622-014",
    "status": "open",
    "progress_pct": 70
  },
  "today_stats": {
    "samples_count": 47,
    "pass_count": 45,
    "fail_count": 2,
    "pass_rate": 95.7,
    "avg_cv_pct": 0.42
  }
}
```

#### Get All Machines (Supervisor)

```http
GET /v1/departments/{dept_id}/machines
Authorization: Bearer <supervisor-token>
```

**Response:** `200 OK`
```json
{
  "department": "CARD",
  "machines": [
    {
      "machine_id": "CARD-01",
      "code": "CARD-01",
      "status": "active",
      "current_lot_status": "open",
      "today_pass_rate": 98.2,
      "active_alerts": 0
    },
    {
      "machine_id": "CARD-02",
      "code": "CARD-02",
      "status": "active",
      "current_lot_status": "open",
      "today_pass_rate": 85.3,
      "active_alerts": 2
    }
  ]
}
```

### 4.4 Alerts

#### Get Active Alerts

```http
GET /v1/alerts
Authorization: Bearer <user-token>
Query Params:
  - status: open|ack|resolved (default: open)
  - severity: INFO|WARN|CRITICAL
  - machine_id: UUID
  - limit: 50 (default: 50)
  - offset: 0
```

**Response:** `200 OK`
```json
{
  "alerts": [
    {
      "alert_id": "ALT-001",
      "severity": "CRITICAL",
      "code": "CV_CRIT",
      "title": "CV% critically high",
      "description": "CV% = 2.45% exceeds 1.5× limit (1.5%) for 3 consecutive lots",
      "machine_code": "CARD-07",
      "dept_code": "CARD",
      "lot_code": "C-2026-0622-014",
      "status": "open",
      "escalation_level": 1,
      "created_at": "2026-06-22T11:30:00Z",
      "age_minutes": 12
    }
  ],
  "pagination": {
    "total": 3,
    "limit": 50,
    "offset": 0
  }
}
```

#### Acknowledge Alert

```http
POST /v1/alerts/{alert_id}/ack
Authorization: Bearer <supervisor-token>
Content-Type: application/json

{
  "notes": "Investigating with maintenance team"
}
```

**Response:** `200 OK`
```json
{
  "alert_id": "ALT-001",
  "status": "ack",
  "ack_by": "SUP-001",
  "ack_at": "2026-06-22T11:42:00Z"
}
```

#### Resolve Alert

```http
POST /v1/alerts/{alert_id}/resolve
Authorization: Bearer <supervisor-token>
Content-Type: application/json

{
  "resolution": "Replaced load cell, recalibrated scale",
  "root_cause": "Dirty load cell"
}
```

### 4.5 Dashboards

#### Supervisor Dashboard Data

```http
GET /v1/dashboards/supervisor
Authorization: Bearer <supervisor-token>
Query Params:
  - dept_id: UUID (required)
  - date: YYYY-MM-DD (default: today)
```

**Response:** `200 OK`
```json
{
  "department": "CARD",
  "date": "2026-06-22",
  "shift": "B",
  "summary": {
    "total_machines": 12,
    "active_machines": 11,
    "total_lots": 11,
    "open_lots": 8,
    "closed_lots": 3,
    "total_samples": 127,
    "pass_rate": 94.5,
    "avg_cv_pct": 0.43,
    "active_alerts": 3
  },
  "machines": [
    {
      "machine_code": "CARD-01",
      "status": "active",
      "lot_status": "open",
      "progress_pct": 80,
      "verdict": "PASS",
      "cv_pct": 0.38,
      "g_pct": 100.15,
      "alerts": []
    },
    {
      "machine_code": "CARD-02",
      "status": "active",
      "lot_status": "open",
      "progress_pct": 60,
      "verdict": "FAIL",
      "cv_pct": 1.85,
      "g_pct": 99.45,
      "alerts": [
        {
          "code": "CV_HIGH",
          "severity": "WARN",
          "message": "CV% exceeds limit"
        }
      ]
    }
  ],
  "top_offenders": [
    {
      "machine_code": "CARD-02",
      "fail_count": 3,
      "last_7_days": [1.2, 1.5, 1.8, 1.6, 1.9, 2.1, 1.85]
    }
  ]
}
```

#### QA Dashboard Data

```http
GET /v1/dashboards/qa
Authorization: Bearer <qa-token>
Query Params:
  - dept_id: UUID (optional)
  - start_date: YYYY-MM-DD
  - end_date: YYYY-MM-DD
```

**Response:** `200 OK`
```json
{
  "department": "ALL",
  "date_range": {
    "start": "2026-06-01",
    "end": "2026-06-22"
  },
  "summary": {
    "total_lots": 450,
    "pass_count": 423,
    "fail_count": 27,
    "pass_rate": 94.0,
    "avg_cv_pct": 0.45,
    "cpk": 1.67
  },
  "trends": {
    "daily_pass_rate": [
      {"date": "2026-06-01", "pass_rate": 95.2},
      {"date": "2026-06-02", "pass_rate": 94.8},
      ...
    ],
    "cv_pct_trend": [
      {"date": "2026-06-01", "avg_cv": 0.42},
      {"date": "2026-06-02", "avg_cv": 0.44},
      ...
    ]
  },
  "control_charts": {
    "xbar_r": {
      "data_points": [...],
      "ucl": 0.60,
      "lcl": 0.20,
      "center_line": 0.40
    }
  },
  "pareto": {
    "defects": [
      {"code": "CV_HIGH", "count": 15, "pct": 55.6},
      {"code": "G_DRIFT", "count": 8, "pct": 29.6},
      {"code": "SCALE_OFFLINE", "count": 4, "pct": 14.8}
    ]
  }
}
```

#### Management Dashboard Data

```http
GET /v1/dashboards/management
Authorization: Bearer <manager-token>
Query Params:
  - mill_id: UUID (optional, defaults to user's mill)
  - period: day|week|month|quarter (default: month)
```

**Response:** `200 OK`
```json
{
  "mill": "Spinning Mill - Coimbatore",
  "period": "2026-06",
  "quality_index": 94.5,
  "departments": [
    {
      "dept_code": "CARD",
      "pass_rate": 95.2,
      "avg_cv_pct": 0.41,
      "samples": 1250,
      "alerts": 5
    },
    {
      "dept_code": "BREAKER DRAWING",
      "pass_rate": 93.8,
      "avg_cv_pct": 0.48,
      "samples": 980,
      "alerts": 8
    },
    {
      "dept_code": "FINISHER DRAWING",
      "pass_rate": 94.1,
      "avg_cv_pct": 0.45,
      "samples": 1120,
      "alerts": 6
    },
    {
      "dept_code": "SIMPLEX",
      "pass_rate": 94.9,
      "avg_cv_pct": 0.43,
      "samples": 1050,
      "alerts": 4
    }
  ],
  "cost_of_poor_quality": {
    "off_quality_kg": 2450,
    "cost_per_kg": 180,
    "total_cost_inr": 441000,
    "target_cost_inr": 220500,
    "savings_potential_inr": 220500
  },
  "oee_quality": {
    "availability": 0.92,
    "performance": 0.88,
    "quality": 0.945,
    "oee": 0.765
  },
  "trends": {
    "monthly_quality_index": [
      {"month": "2026-01", "index": 91.2},
      {"month": "2026-02", "index": 92.5},
      ...
    ]
  }
}
```

### 4.6 ML Predictions

#### Get Quality Prediction

```http
GET /v1/ml/predict
Authorization: Bearer <user-token>
Query Params:
  - machine_id: UUID (required)
  - horizon_minutes: 60 (default: 60)
```

**Response:** `200 OK`
```json
{
  "machine_id": "CARD-07",
  "prediction_ts": "2026-06-22T12:42:08Z",
  "horizon_minutes": 60,
  "predictions": {
    "p_cv_high": 0.15,
    "p_fail": 0.08,
    "predicted_cv_pct": 0.52,
    "confidence": 0.87
  },
  "recommendation": {
    "action": "monitor",
    "message": "Low risk of quality deviation. Continue normal operation.",
    "priority": "low"
  },
  "model_version": "v2.3.1",
  "model_accuracy": 0.91
}
```

#### Get Root Cause Analysis

```http
GET /v1/ml/rca/{alert_id}
Authorization: Bearer <qa-token>
```

**Response:** `200 OK`
```json
{
  "alert_id": "ALT-001",
  "machine_code": "CARD-07",
  "predicted_causes": [
    {
      "cause": "machine",
      "subcause": "load_cell_drift",
      "confidence": 0.72,
      "description": "Load cell calibration drift detected",
      "recommended_action": "Schedule maintenance for load cell recalibration"
    },
    {
      "cause": "process",
      "subcause": "draft_variation",
      "confidence": 0.18,
      "description": "Draft variation in carding process",
      "recommended_action": "Check autoleveller settings"
    },
    {
      "cause": "cotton",
      "subcause": "blend_irregularity",
      "confidence": 0.10,
      "description": "Cotton blend micronaire variation",
      "recommended_action": "Review cotton mix consistency"
    }
  ],
  "model_version": "v1.5.0"
}
```

### 4.7 Reports

#### Generate Daily Report

```http
POST /v1/reports/daily
Authorization: Bearer <manager-token>
Content-Type: application/json

{
  "mill_id": "MILL-UUID",
  "dept_id": "DEPT-UUID",  // optional
  "date": "2026-06-22",
  "format": "pdf"  // or "excel", "csv"
}
```

**Response:** `202 Accepted`
```json
{
  "report_id": "RPT-2026-06-22-CARD",
  "status": "processing",
  "estimated_completion_seconds": 30,
  "download_url": null
}
```

**Webhook Notification (when ready):**
```http
POST <webhook-url>
Content-Type: application/json

{
  "event": "report.ready",
  "report_id": "RPT-2026-06-22-CARD",
  "download_url": "https://storage.example.com/reports/RPT-2026-06-22-CARD.pdf",
  "expires_at": "2026-06-29T00:00:00Z"
}
```

#### Get Report Status

```http
GET /v1/reports/{report_id}/status
Authorization: Bearer <user-token>
```

### 4.8 Operators

#### Get Operator Profile

```http
GET /v1/operators/me
Authorization: Bearer <operator-token>
```

**Response:** `200 OK`
```json
{
  "operator_id": "OP-2391",
  "code": "OP-2391",
  "name": "Ravi Kumar",
  "mill": "Spinning Mill - Coimbatore",
  "departments": ["CARD", "BREAKER DRAWING"],
  "shift_preference": "B",
  "status": "active",
  "today_stats": {
    "samples_taken": 47,
    "lots_completed": 5,
    "avg_tap_time_ms": 850
  }
}
```

#### RFID Login

```http
POST /v1/auth/rfid-login
Content-Type: application/json

{
  "rfid_tag": "04:A3:5B:2D:8F:91",
  "gateway_id": "GW-CARD-07"
}
```

## 5. Webhooks

### 5.1 Webhook Events

| Event | Payload | When |
|-------|---------|------|
| `sample.created` | Sample data + calculated quality | After each sample |
| `lot.closed` | Lot summary + quality results | When lot closed |
| `quality.failed` | Lot details + failure reason | When lot verdict = FAIL |
| `alert.created` | Alert details | When alert triggered |
| `alert.acknowledged` | Alert ID + ack details | When supervisor acks |
| `alert.resolved` | Alert ID + resolution | When alert resolved |
| `report.ready` | Report ID + download URL | When report generated |
| `gateway.offline` | Gateway ID + last seen | When gateway disconnects |
| `gateway.online` | Gateway ID + IP | When gateway reconnects |

### 5.2 Webhook Payload Example

```json
{
  "event": "sample.created",
  "timestamp": "2026-06-22T11:42:08Z",
  "data": {
    "sample_id": "01HF8K2J3M4N5P6Q7R8S9T0UV",
    "lot_id": "C-2026-0622-014",
    "machine_code": "CARD-07",
    "dept_code": "CARD",
    "operator_name": "Ravi Kumar",
    "shift": "B",
    "weight_g": 38.42,
    "calculated": {
      "mean_g": 38.422,
      "sd_g": 0.155,
      "cv_pct": 0.40,
      "g_pct": 100.32,
      "verdict": "PASS"
    },
    "ts": "2026-06-22T11:42:08Z"
  }
}
```

### 5.3 Webhook Configuration

```http
POST /v1/webhooks
Authorization: Bearer <admin-token>
Content-Type: application/json

{
  "url": "https://erp.example.com/webhooks/quality",
  "events": ["sample.created", "lot.closed", "quality.failed"],
  "secret": "whsec_abc123...",
  "active": true
}
```

**Response:** `201 Created`
```json
{
  "webhook_id": "WH-001",
  "url": "https://erp.example.com/webhooks/quality",
  "events": ["sample.created", "lot.closed", "quality.failed"],
  "active": true,
  "created_at": "2026-06-22T10:00:00Z"
}
```

## 6. Error Handling

### 6.1 Standard Error Response

```json
{
  "error": "error_code",
  "message": "Human-readable error message",
  "details": {},
  "timestamp": "2026-06-22T11:42:08Z",
  "path": "/v1/samples",
  "request_id": "req_abc123"
}
```

### 6.2 Common Error Codes

| HTTP Status | Error Code | Description |
|-------------|------------|-------------|
| 400 | `validation_error` | Invalid input data |
| 400 | `weight_too_low` | Weight below minimum threshold |
| 400 | `weight_too_high` | Weight above maximum threshold |
| 401 | `unauthorized` | Missing or invalid token |
| 403 | `forbidden` | Insufficient permissions |
| 403 | `rfid_not_registered` | RFID tag not in system |
| 404 | `not_found` | Resource not found |
| 409 | `duplicate_sample` | Sample already exists |
| 409 | `lot_already_closed` | Lot is already closed |
| 422 | `invalid_state` | Operation not allowed in current state |
| 429 | `rate_limit_exceeded` | Too many requests |
| 500 | `internal_error` | Server error |
| 503 | `service_unavailable` | Service temporarily unavailable |

## 7. Rate Limiting

### 7.1 Limits

| Client Type | Limit | Window |
|-------------|-------|--------|
| Edge Gateway | 1000 req/min | Per gateway certificate |
| Operator App | 100 req/min | Per user token |
| Supervisor | 500 req/min | Per user token |
| Public API | 50 req/min | Per IP address |

### 7.2 Rate Limit Headers

```http
X-RateLimit-Limit: 1000
X-RateLimit-Remaining: 987
X-RateLimit-Reset: 1687448528
```

### 7.3 Rate Limit Exceeded Response

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 60

{
  "error": "rate_limit_exceeded",
  "message": "Rate limit exceeded. Retry after 60 seconds.",
  "retry_after": 60
}
```

## 8. Pagination

### 8.1 Cursor-Based Pagination (Preferred for time-series)

```http
GET /v1/samples?machine_id=CARD-07&limit=50&cursor=01HF8K2J3M4N5P6Q7R8S9T0UV
```

**Response:**
```json
{
  "data": [...],
  "pagination": {
    "next_cursor": "01HF8K2J3M4N5P6Q7R8S9T0ZZ",
    "has_more": true,
    "limit": 50
  }
}
```

### 8.2 Offset-Based Pagination (For master data)

```http
GET /v1/lots?machine_id=CARD-07&limit=20&offset=40
```

**Response:**
```json
{
  "data": [...],
  "pagination": {
    "total": 150,
    "limit": 20,
    "offset": 40,
    "has_more": true
  }
}
```

## 9. Filtering & Sorting

### 9.1 Common Filters

```http
# Date range
GET /v1/samples?start_date=2026-06-01&end_date=2026-06-22

# Machine
GET /v1/samples?machine_id=CARD-07

# Shift
GET /v1/samples?shift=B

# Verdict
GET /v1/samples?verdict=PASS

# Combined
GET /v1/samples?machine_id=CARD-07&shift=B&verdict=PASS&start_date=2026-06-01&end_date=2026-06-22
```

### 9.2 Sorting

```http
GET /v1/samples?sort=-ts,weight_g  # Descending timestamp, then ascending weight
```

**Sort Fields:**
- `ts` - Timestamp
- `weight_g` - Weight
- `cv_pct` - CV%
- `g_pct` - G%

**Prefix:** `-` for descending, no prefix for ascending

## 10. OpenAPI Specification

Full OpenAPI 3.1 specification available at:

```
GET /v1/openapi.json
GET /v1/docs  # Swagger UI
GET /v1/redoc  # ReDoc
```

## 11. SDKs & Client Libraries

### 11.1 Python SDK

```python
from quality_platform import QualityPlatformClient

client = QualityPlatformClient(
    base_url="https://api.mill-quality.example.com",
    token="eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9..."
)

# Submit sample
sample = client.samples.create(
    lot_id="C-2026-0622-014",
    machine_id="CARD-07",
    weight_g=38.42,
    operator_id="OP-2391",
    shift="B"
)

# Get current lot
lot = client.lots.get_current(machine_id="CARD-07")

# Get alerts
alerts = client.alerts.list(status="open", severity="CRITICAL")
```

### 11.2 JavaScript/TypeScript SDK

```typescript
import { QualityPlatform } from '@mill-quality/sdk';

const client = new QualityPlatform({
  baseURL: 'https://api.mill-quality.example.com',
  token: 'eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9...'
});

// Submit sample
const sample = await client.samples.create({
  lot_id: 'C-2026-0622-014',
  machine_id: 'CARD-07',
  weight_g: 38.42,
  operator_id: 'OP-2391',
  shift: 'B'
});

// Subscribe to live samples
client.machines.subscribeLive('CARD-07', (sample) => {
  console.log('New sample:', sample);
});
```

## 12. Integration Examples

### 12.1 ERP Integration (SAP/Odoo)

```python
# Sync lots from ERP
@app.post("/v1/integrations/erp/lots")
async def sync_lots_from_erp(erp_data: dict):
    lot = await create_lot_from_erp(erp_data)
    webhook.send("lot.created", lot)
    return {"status": "synced", "lot_id": lot.id}
```

### 12.2 OPC-UA Integration (Autoleveller)

```python
# Read autoleveller parameters via OPC-UA
async def read_autoleveller_params(machine_id: str):
    client = OPCUAClient("opc.tcp://autoleveller:4840")
    draft = await client.read("ns=2;s=Machine.Draft")
    speed = await client.read("ns=2;s=Machine.Speed")
    return {"draft": draft, "speed": speed}
```

### 12.3 USTER Tester Integration

```python
# Import USTER test results
@app.post("/v1/integrations/uster/import")
async def import_uster_test(lot_id: str, uster_data: dict):
    quality_result = await calculate_quality(lot_id)
    quality_result.cv_pct_m = uster_data["cv_percent_m"]
    quality_result.ipi = uster_data["ipi"]
    quality_result.hairiness = uster_data["hairiness"]
    await save_quality_result(quality_result)
    return {"status": "imported"}
```

## 13. Performance & SLAs

| Endpoint | Target Latency | SLA |
|----------|---------------|-----|
| POST /v1/samples | < 500ms | 99.9% |
| GET /v1/lots/current | < 200ms | 99.9% |
| GET /v1/machines/{id}/live | < 100ms (SSE) | 99.5% |
| GET /v1/dashboards/supervisor | < 1s | 99.0% |
| POST /v1/alerts/{id}/ack | < 300ms | 99.9% |
| GET /v1/ml/predict | < 2s | 99.0% |

## 14. Monitoring & Observability

### 14.1 Health Check

```http
GET /v1/health
```

**Response:** `200 OK`
```json
{
  "status": "healthy",
  "version": "1.2.3",
  "timestamp": "2026-06-22T11:42:08Z",
  "checks": {
    "database": {"status": "healthy", "latency_ms": 2.3},
    "mqtt": {"status": "healthy", "latency_ms": 5.1},
    "redis": {"status": "healthy", "latency_ms": 1.2},
    "ml_service": {"status": "healthy", "latency_ms": 150.5}
  }
}
```

### 14.2 Metrics Endpoint

```http
GET /v1/metrics
Accept: text/plain
```

**Response:** Prometheus format metrics
```
# HELP http_requests_total Total HTTP requests
# TYPE http_requests_total counter
http_requests_total{method="POST",path="/v1/samples",status="201"} 1523
http_requests_total{method="GET",path="/v1/lots/current",status="200"} 8456

# HELP http_request_duration_seconds HTTP request duration
# TYPE http_request_duration_seconds histogram
http_request_duration_seconds_bucket{method="POST",path="/v1/samples",le="0.5"} 1489
http_request_duration_seconds_bucket{method="POST",path="/v1/samples",le="1.0"} 1523