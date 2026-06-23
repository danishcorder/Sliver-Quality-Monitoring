# Spinning Mill Quality Monitoring Platform
## Industry 4.0 System - Complete Implementation

A production-ready, IoT-enabled quality monitoring system for spinning mills that eliminates manual data entry and provides real-time quality visibility.

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Start the system
docker-compose up -d

# Access operator interface
open http://localhost:3000/operator

# Access supervisor dashboard
open http://localhost:3000/supervisor
```

## Architecture Overview

```
Edge Layer (Shop Floor)
├── Digital Balance → Edge Gateway (RPi CM4) → MQTT Broker
└── Industrial Touch Panel (Operator UI)

Platform Layer (Plant Network)
├── MQTT Broker (EMQX)
├── API Gateway (FastAPI)
├── Calculation Engine (Python)
├── Time-Series DB (TimescaleDB)
├── Master Data DB (PostgreSQL)
├── Alert Service
├── ML Service
└── Report Service

Application Layer
├── Operator App (Flutter)
├── Supervisor Dashboard (Next.js)
├── QA Dashboard (Next.js)
├── Management Dashboard (Power BI)
└── Mobile App (Flutter)
```

## Project Structure

```
├── docs/                    # Documentation
│   ├── architecture/
│   ├── database/
│   ├── api/
│   └── deployment/
├── edge/                    # Edge Gateway Software
│   ├── scale-drivers/
│   ├── mqtt-publisher/
│   └── local-store/
├── backend/                 # Backend Services
│   ├── api-gateway/
│   ├── calculation-engine/
│   ├── alert-service/
│   ├── ml-service/
│   └── report-service/
├── frontend/                # Frontend Applications
│   ├── operator-app/       # Flutter (Android)
│   ├── supervisor-dashboard/ # Next.js
│   ├── qa-dashboard/       # Next.js
│   └── management-dashboard/ # Power BI
├── database/                # Database Scripts
│   ├── schema/
│   ├── migrations/
│   └── seeds/
├── iot/                     # IoT Configuration
│   ├── mqtt/
│   ├── opc-ua/
│   └── device-management/
├── ml/                      # Machine Learning
│   ├── predictive-quality/
│   ├── root-cause-analysis/
│   ├── anomaly-detection/
│   └── digital-twin/
├── security/                # Security Configuration
│   ├── keycloak/
│   ├── certificates/
│   └── policies/
├── deployment/              # Deployment Scripts
│   ├── docker/
│   ├── kubernetes/
│   └── terraform/
└── tests/                   # Test Suites
    ├── unit/
    ├── integration/
    └── load/
```

## Technology Stack

| Layer | Technology | Version |
|-------|-----------|---------|
| Operator UI | Flutter | 3.24+ |
| Dashboards | Next.js + Tremor | 14+ |
| Backend | Python FastAPI | 0.110+ |
| Database | PostgreSQL + TimescaleDB | 16+ |
| Message Broker | EMQX | 5.5+ |
| Streaming | Redpanda | 23+ |
| Cache | Redis | 7.2+ |
| Identity | Keycloak | 24+ |
| ML Runtime | PyTorch + ONNX | 2.2+ |
| Edge | Raspberry Pi CM4 + Node-RED | - |
| Cloud | Azure / AWS | - |

## Key Features

✅ Ultra-simple operator interface (≤ 3 taps per sample)
✅ Direct digital scale integration (USB/RS232/BLE/WiFi/Ethernet)
✅ Real-time G%, CV%, SD calculation
✅ MQTT-based IoT communication
✅ Role-based dashboards (Operator/Supervisor/QA/Management)
✅ Predictive quality alerts
✅ AI-powered root cause analysis
✅ Anomaly detection
✅ Digital twin ready
✅ Offline-first edge operation
✅ Industrial-grade security
✅ Scalable to 10,000+ machines

## Performance Targets

- Data latency: < 1 second
- Error rate: < 0.1%
- Operator taps per sample: ≤ 3
- System availability: 99.9%
- Alert delivery: < 5 seconds

## ROI

- Payback period: 8-11 months (25,000 spindle mill)
- Annual savings: ₹38-55 lakh
- Labor redeployment: 4-6 FTEs

## Documentation

- [System Architecture](docs/architecture/README.md)
- [Database Schema](docs/database/README.md)
- [API Reference](docs/api/README.md)
- [Deployment Guide](docs/deployment/README.md)
- [Operator Manual](docs/operator-manual.md)
- [Security Policy](docs/security-policy.md)

## License

Proprietary - Spinning Mill Quality Platform v1.0