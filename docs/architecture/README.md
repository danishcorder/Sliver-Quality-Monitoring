# System Architecture
## Industry 4.0 Spinning Mill Quality Platform

## 1. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        SPINNING MILL ECOSYSTEM                      │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│  LAYER 1: EDGE (Shop Floor)                                         │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────────────┐  │
│  │   Digital    │    │    Edge      │    │  Industrial Touch    │  │
│  │   Balance    │───▶│  Gateway     │◀───│  Panel (Operator)    │  │
│  │  (Scale)     │    │  (RPi CM4)   │    │  10" IP65 Tablet     │  │
│  └──────────────┘    └──────────────┘    └──────────────────────┘  │
│                            │                                         │
│                            │ MQTT/TLS (8883)                        │
│                            │ Wi-Fi/Ethernet                          │
└────────────────────────────┼─────────────────────────────────────────┘
                             │
┌────────────────────────────┼─────────────────────────────────────────┐
│  LAYER 2: PLANT NETWORK   │                                         │
│  ┌────────────────────────▼──────────────────────────────────────┐ │
│  │                    MQTT BROKER (EMQX)                          │ │
│  │                    - Message routing                           │ │
│  │                    - QoS 1 guaranteed delivery                 │ │
│  │                    - Retained messages                         │ │
│  │                    - TLS 1.3 encryption                        │ │
│  └────────────────────────┬──────────────────────────────────────┘ │
│                            │                                        │
│  ┌────────────────────────▼──────────────────────────────────────┐ │
│  │              STREAM PROCESSING (Redpanda/Kafka)                │ │
│  │              - Message replay capability                       │ │
│  │              - Multiple consumers                             │ │
│  │              - Event sourcing                                 │ │
│  └────────────────────────┬──────────────────────────────────────┘ │
│                            │                                        │
│  ┌────────────────────────▼──────────────────────────────────────┐ │
│  │              CALCULATION ENGINE (Python FastAPI)               │ │
│  │              - G%, CV%, SD, Mean                              │ │
│  │              - Trend analysis                                  │ │
│  │              - Validation rules                                │ │
│  └────────────────────────┬──────────────────────────────────────┘ │
│                            │                                        │
│  ┌────────────────────────▼──────────────────────────────────────┐ │
│  │              TIME-SERIES DATABASE (TimescaleDB)                │ │
│  │              - Raw samples (90 days hot)                       │ │
│  │              - Continuous aggregates (2 years warm)            │ │
│  │              - Hypertables by day                              │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  ┌────────────────────────┬──────────────────────────────────────┐ │
│  │  MASTER DATA (PostgreSQL)                                       │ │
│  │  - Mills, Departments, Machines, Lots, Operators, Shifts       │ │
│  │  - Quality limits, Cotton mixes                                │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  ┌────────────────────────┬──────────────────────────────────────┐ │
│  │  ALERT SERVICE                                                      │ │
│  │  - Rule engine (CV_HIGH, G_DRIFT, MACHINE_UNSTABLE)            │ │
│  │  - Escalation logic (T+0, T+5m, T+15m, T+30m)                 │ │
│  │  - Multi-channel (Push, SMS, Siren, Email)                     │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  ┌────────────────────────┬──────────────────────────────────────┐ │
│  │  ML SERVICE                                                       │ │
│  │  - Predictive quality (TFT/LightGBM)                           │ │
│  │  - Root cause analysis (SHAP)                                  │ │
│  │  - Anomaly detection (Isolation Forest)                        │ │
│  │  - Digital twin (state-space model)                            │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  ┌────────────────────────┬──────────────────────────────────────┐ │
│  │  REPORT SERVICE                                                   │ │
│  │  - PDF generation (daily/weekly/monthly)                       │ │
│  │  - Excel export                                                 │ │
│  │  - S3/MinIO object storage                                      │ │
│  └──────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  ┌────────────────────────┬──────────────────────────────────────┐ │
│  │  IDENTITY & ACCESS (Keycloak)                                    │ │
│  │  - OIDC/OAuth2                                                  │ │
│  │  - RBAC + ABAC                                                  │ │
│  │  - RFID integration for operators                               │ │
│  └──────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────┘
                             │
                             │ HTTPS/REST
                             │ WebSocket/SSE
                             │
┌────────────────────────────┼─────────────────────────────────────────┐
│  LAYER 3: APPLICATION      │                                         │
│  ┌─────────────────────────▼───────────────────────────────────┐  │
│  │  OPERATOR APP (Flutter - Android Tablet)                      │  │
│  │  - Ultra-simple UI (≤ 3 taps)                                 │  │
│  │  - Offline-first                                              │  │
│  │  - Haptic feedback                                            │  │
│  │  - Glove-friendly (80×80px targets)                           │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                                                                     │
│  ┌─────────────────────────┬───────────────────────────────────┐   │
│  │  SUPERVISOR DASHBOARD (Next.js + Tremor)                       │   │
│  │  - Per-machine PASS/FAIL heatmap                               │   │
│  │  - Alert inbox with drilldown                                  │   │
│  │  - Real-time KPI cards                                         │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  ┌─────────────────────────┬───────────────────────────────────┐   │
│  │  QA DASHBOARD (Next.js + Recharts)                             │   │
│  │  - CV% trend charts (I-MR, Xbar-R)                             │   │
│  │  - Capability indices (Cp, Cpk)                                │   │
│  │  - Histograms, Pareto analysis                                 │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  ┌─────────────────────────┬───────────────────────────────────┐   │
│  │  MANAGEMENT DASHBOARD (Power BI / Metabase)                    │   │
│  │  - Multi-mill quality index                                    │   │
│  │  - Cost of poor quality                                        │   │
│  │  - OEE-quality correlation                                     │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  ┌─────────────────────────┬───────────────────────────────────┐   │
│  │  MOBILE APP (Flutter)                                          │   │
│  │  - Supervisor alerts on phone                                  │   │
│  │  - Quick ack/nack                                              │   │
│  │  - Escalation notifications                                    │   │
│  └──────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
                             │
                             │
┌────────────────────────────┼─────────────────────────────────────────┐
│  LAYER 4: CLOUD (Optional) │                                         │
│  ┌─────────────────────────▼───────────────────────────────────┐  │
│  │  AZURE / AWS                                                    │  │
│  │  - Cold storage (S3/Blob, 7 years)                             │  │
│  │  - AI/ML training (GPU instances)                              │  │
│  │  - Multi-mill BI (Power BI Service)                            │  │
│  │  - Disaster recovery replica                                    │  │
│  └──────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

## 2. Data Flow

```
┌──────────┐      ┌──────────┐      ┌──────────┐      ┌──────────┐
│  Balance │─────▶│  Edge    │─────▶│   MQTT   │─────▶│  Calc    │
│  (grams) │      │ Gateway  │      │ Broker   │      │ Engine   │
└──────────┘      └──────────┘      └──────────┘      └──────────┘
                       │                  │                  │
                       │                  │                  │
                       ▼                  ▼                  ▼
                 ┌──────────┐      ┌──────────┐      ┌──────────┐
                 │ Local    │      │  Kafka/  │      │Timescale │
                 │ SQLite   │      │ Redpanda │      │   DB     │
                 │(store &  │      │ (stream) │      │(samples) │
                 │ forward) │      └──────────┘      └──────────┘
                 └──────────┘           │                  │
                                         │                  │
                                         ▼                  ▼
                                   ┌──────────┐      ┌──────────┐
                                   │  Alert   │      │ Quality  │
                                   │ Service  │      │ Results  │
                                   └──────────┘      └──────────┘
```

## 3. Component Details

### 3.1 Edge Gateway

**Hardware:** Raspberry Pi CM4 in DIN-rail carrier or Advantech UNO-137

**Software Stack:**
- OS: Ubuntu Core 24.04 LTS (CIS-benchmarked)
- Runtime: Node-RED for flow orchestration
- Scale drivers: Python (pyserial, bleak, pyusb)
- Local store: SQLite (store-and-forward)
- MQTT client: Eclipse Paho (TLS 1.3)
- Watchdog: systemd + hardware watchdog

**Responsibilities:**
1. Read weight from digital balance (RS232/USB/BLE/WiFi/Ethernet)
2. Apply stable-reading filter (±0.01g for 800ms)
3. Auto-commit sample when stable + weight ≥ minimum
4. Publish to MQTT broker with QoS 1
5. Store locally if network unavailable (SQLite)
6. Forward stored messages when connectivity restored
7. Report scale health (heartbeat every 30s)

### 3.2 MQTT Broker (EMQX)

**Configuration:**
- Cluster: 3 nodes for HA
- Ports: 8883 (MQTT/TLS), 8083 (WebSocket/TLS)
- Auth: mTLS + JWT validation
- Retention: 24 hours for offline clients
- Max message size: 1 MB
- QoS: 0 (telemetry), 1 (samples), 2 (alerts)

**Topics:**
```
mill/{mill_id}/dept/{dept_id}/machine/{machine_id}/sample
mill/{mill_id}/dept/{dept_id}/machine/{machine_id}/status
mill/{mill_id}/dept/{dept_id}/machine/{machine_id}/alert
```

### 3.3 Calculation Engine

**Service:** Python FastAPI microservice

**Input:** Raw sample weight (grams), nominal weight, lot context

**Output:**
```json
{
  "sample_id": "01HF8...",
  "lot_id": "C-2026-0622-014",
  "mean_g": 38.422,
  "sd_g": 0.155,
  "cv_pct": 0.40,
  "g_pct": 100.32,
  "verdict": "PASS",
  "computed_at": "2026-06-22T11:42:08Z"
}
```

**Validation Rules:**
| Rule | Action |
|------|--------|
| w < 0.5 × nominal | Reject - "Empty pan?" |
| w > 1.5 × nominal | Reject - "Double sample?" |
| Δ from rolling μ > 4σ | Flag outlier, ask retake |
| CV% > spec | FAIL + alert |
| 3 consecutive FAIL | Auto-page supervisor |

### 3.4 Alert Service

**Architecture:**
```
Rule Engine (Flink/Redis Streams)
    │
    ├─▶ Match? ──▶ Alert Generator ──▶ Notification Dispatcher
    │                  │                      │
    │                  │                      ├─▶ Operator Screen (MQTT)
    │                  │                      ├─▶ Supervisor App (Push)
    │                  │                      ├─▶ SMS (Twilio)
    │                  │                      ├─▶ Andon Light (GPIO)
    │                  │                      └─▶ Email (SendGrid)
    │                  │
    │                  └─▶ Alert Store (PostgreSQL)
    │
    └─▶ No match ──▶ Continue monitoring
```

**Escalation Timeline:**
```
T+0    Operator screen + Supervisor app
T+5m   Unacknowledged → SMS to Shift Engineer
T+15m  Unacknowledged → Call to Production Manager
T+30m  Unacknowledged → Email VP Ops + auto-ticket in Maximo
```

### 3.5 ML Service

**Models:**
1. **Predictive Quality** (Temporal Fusion Transformer)
   - Input: Last 90 days of samples, ambient RH/T, cotton mix, machine speed
   - Output: P(CV% > limit) in next 60 minutes
   - Retrain: Weekly

2. **Root Cause Analysis** (SHAP + Multi-class classifier)
   - Input: Failure event + context
   - Output: Top 3 causes (machine/cotton/process/operator) with confidence
   - Retrain: Monthly

3. **Anomaly Detection** (Isolation Forest + EWMA)
   - Input: Per-machine residuals
   - Output: Binary anomaly flag + severity
   - Retrain: Daily

4. **Digital Twin** (State-space model)
   - Input: Process parameters (draft, doubling, autoleveller)
   - Output: Predicted CV% for given settings
   - Calibration: Weekly from real samples

**Deployment:**
- Training: Cloud (Azure ML / AWS SageMaker)
- Inference: Edge (ONNX Runtime) + Cloud (FastAPI)
- Model registry: MLflow
- Feature store: Feast (optional)

## 4. Security Architecture

### 4.1 Purdue Model (OT/IT Segmentation)

```
LEVEL 5: Enterprise Network
├── Management Dashboards
├── Power BI
└── ERP Integration
         │
         ▼  Firewall + DMZ
LEVEL 4: Site Business Systems
├── Reverse Proxy (NGINX)
├── API Gateway
├── Dashboards (Next.js)
└── Keycloak (Identity)
         │
         ▼  Firewall + DMZ
LEVEL 3: Site Operations
├── MQTT Broker (EMQX)
├── Calculation Engine
├── Alert Service
├── ML Service
├── TimescaleDB
└── PostgreSQL
         │
         ▼  Firewall
LEVEL 2: Control/Monitoring
├── Edge Gateways (RPi CM4)
├── SCADA (optional)
└── HMIs
         │
         ▼  Isolated Network
LEVEL 1: Sensors/Actuators
├── Digital Balances
├── Card Auto-leveller DIO
└── Environmental sensors
```

### 4.2 Authentication & Authorization

**Operators:**
- RFID badge scan → short-lived JWT (15 min)
- Fallback: PIN code (4 digits)

**Supervisors/Managers:**
- Username/password + FIDO2/OTP
- SSO via Keycloak (Azure AD integration)

**Devices (Gateways):**
- Per-gateway X.509 certificate
- mTLS to MQTT broker
- Certificate rotation every 90 days (step-ca)

**RBAC Roles:**
| Role | Permissions |
|------|-------------|
| operator | Confirm samples, view own lot |
| supervisor | View all machines in dept, ack alerts, close lots |
| qa_engineer | View all data, generate reports, configure limits |
| production_manager | View dashboards, export reports |
| mill_management | Executive dashboards, multi-mill view |
| admin | Full system access, user management |
| it_admin | Device management, network config |

### 4.3 Data Protection

- **In transit:** TLS 1.3 everywhere (MQTT, HTTPS, database)
- **At rest:** AES-256 (TimescaleDB, PostgreSQL, S3)
- **PII:** pgcrypto for operator names, RFID hashes
- **Backup:** PITR every 5 min (WAL-G to S3), nightly full backup
- **Audit:** Every write logged to append-only `audit_logs` table
- **Retention:** Audit logs 10 years (WORM bucket)

## 5. Scalability

### 5.1 Horizontal Scaling

| Component | Scaling Strategy |
|-----------|-----------------|
| Edge Gateways | Add per machine (stateless) |
| MQTT Broker | EMQX cluster (add nodes) |
| Calculation Engine | Kubernetes HPA (CPU-based) |
| TimescaleDB | Read replicas + hypertable partitioning |
| API Gateway | Kubernetes HPA + load balancer |
| ML Service | GPU nodes for inference |

### 5.2 Multi-Mill Tenancy

```
Tenant: Mill A (Coimbatore)
├── Machines: 100
├── Data: TimescaleDB (partitioned by mill_id)
├── Users: Keycloak realm "mill-a"
└── Dashboards: Filtered by mill_id

Tenant: Mill B (Ahmedabad)
├── Machines: 80
├── Data: TimescaleDB (partitioned by mill_id)
├── Users: Keycloak realm "mill-b"
└── Dashboards: Filtered by mill_id

Central BI: Cross-mill aggregation (data lake)
```

## 6. Observability

### 6.1 Metrics (Prometheus)

| Metric | Source | Alert Threshold |
|--------|--------|-----------------|
| `samples_received_total` | Edge gateway | < 100/hr during shift |
| `sample_latency_seconds` | API gateway | p99 > 2s |
| `mqtt_messages_dropped_total` | EMQX | > 0 |
| `calculation_errors_total` | Calc engine | > 0 |
| `alert_delivery_time_seconds` | Alert service | p99 > 5s |
| `gateway_offline_duration_seconds` | Heartbeat | > 300s |

### 6.2 Logging (Loki)

- Structured JSON logs
- Correlation ID per sample (trace through entire pipeline)
- Retention: 30 days hot, 1 year cold

### 6.3 Tracing (OpenTelemetry)

- Sample ingestion trace: Edge → MQTT → Calc → DB → Alert
- Dashboard load trace: API → DB → Frontend

## 7. Disaster Recovery

### 7.1 RTO/RPO Targets

| Scenario | RTO | RPO |
|----------|-----|-----|
| Single gateway failure | 5 min | 0 (local SQLite) |
| MQTT broker failure | 15 min | 0 (Kafka replay) |
| Database failure | 4 hours | 5 min (PITR) |
| Plant network failure | N/A | N/A (edge autonomous) |
| Cloud failure | 24 hours | 1 hour (replica lag) |

### 7.2 Backup Strategy

```
Every 5 min:  WAL archiving to S3 (PITR)
Daily:        Full PostgreSQL + TimescaleDB backup
Weekly:       Full backup to tape/off-site
Quarterly:    DR drill (restore to secondary site)
```

## 8. Performance Targets

| Metric | Target | Measurement |
|--------|--------|-------------|
| Sample ingestion latency | < 1s | Edge → DB |
| Calculation latency | < 500ms | Sample → result |
| Alert delivery | < 5s | Trigger → notification |
| Dashboard load time | < 3s | First contentful paint |
| Operator tap-to-confirm | < 1s | UI response |
| System availability | 99.9% | Monthly uptime |
| Concurrent users | 500+ | Load test |
| Samples per day | 10,000+ | Stress test |

## 9. Integration Points

### 9.1 External Systems

| System | Integration Method | Data Flow |
|--------|-------------------|-----------|
| ERP (SAP/Odoo) | REST API / IDoc | Lots, cotton mix, production |
| Autoleveller | OPC-UA | Draft, speed, delivery |
| USTER Tester | OPC-UA / TestLink | CV%m, IPI, hairiness |
| HVI (Cotton classing) | REST API | Bale data, micronaire, strength |
| Maximo (CMMS) | REST API | Maintenance tickets |
| HR System | LDAP/SCIM | Operator roster, shifts |
| Energy meters | Modbus/TCP | kWh per machine |

### 9.2 Future Integrations

- Ring Frame quality capture
- Autoconer data
- Packing/shipping system
- Laboratory information management (LIMS)
- Supply chain traceability (blockchain)

## 10. Monitoring & Maintenance

### 10.1 Health Checks

| Component | Check | Frequency |
|-----------|-------|-----------|
| Edge Gateway | Heartbeat to broker | 30s |
| Scale | Weight stability test | 5 min |
| MQTT Broker | Connection count, message rate | 1 min |
| Database | Query latency, connection pool | 1 min |
| API Gateway | Response time, error rate | 1 min |
| ML Service | Model drift detection | 1 hour |

### 10.2 Maintenance Windows

- **Daily:** Log rotation, metric aggregation
- **Weekly:** Certificate rotation check, model retrain
- **Monthly:** Security patches, performance tuning
- **Quarterly:** DR drill, capacity planning review
- **Annually:** Architecture review, tech stack update