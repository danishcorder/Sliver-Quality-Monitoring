# Quick Start Guide
## Spinning Mill Quality Monitoring Platform

Run the complete system locally with Docker Compose.

## Prerequisites

- Docker Desktop (Windows/Mac) or Docker Engine (Linux)
- Docker Compose
- 8GB RAM minimum
- 20GB disk space

## Installation

### 1. Clone or Extract the Project

```bash
# If using git
git clone <repository-url>
cd quality-platform

# Or extract the zip file
# Navigate to the extracted folder
cd quality-platform
```

### 2. Configure Environment

```bash
# Copy example environment file
cp .env.example .env

# Edit .env with your settings (optional for local dev)
# Default values work for local testing
```

### 3. Start the System

**Windows (PowerShell):**
```powershell
.\scripts\start.ps1
```

**Linux/Mac:**
```bash
chmod +x scripts/start.sh
./scripts/start.sh
```

**Or manually:**
```bash
docker-compose up -d
```

### 4. Access the Applications

| Service | URL | Credentials |
|---------|-----|-------------|
| **Operator App** | http://localhost:3000 | - |
| **Supervisor Dashboard** | http://localhost:3001 | - |
| **API Gateway** | http://localhost:8000 | - |
| **API Docs** | http://localhost:8000/docs | - |
| **EMQX Dashboard** | http://localhost:18083 | admin / public |
| **Keycloak** | http://localhost:8080 | admin / admin |
| **Grafana** | http://localhost:3001 | admin / admin |
| **Prometheus** | http://localhost:9090 | - |

### 5. Initialize Database

The database schema is automatically loaded on first run. To verify:

```bash
# Connect to TimescaleDB
docker exec -it quality-timescaledb psql -U postgres -d quality_platform

# Check tables
\dt

# Check sample data
SELECT * FROM departments;
SELECT * FROM machines;
SELECT * FROM operators;
```

## Testing the System

### Test 1: Operator Workflow

1. Open http://localhost:3000 (Operator App)
2. You'll see the ultra-simple operator interface
3. The screen shows:
   - Department: CARD
   - Shift: B
   - Lot: C-2026-0622-014
   - Live weight (simulated)
   - G% and CV% calculations
   - PASS/FAIL indicator
4. Click "CONFIRM SAMPLE" to record a sample

### Test 2: Supervisor Dashboard

1. Open http://localhost:3001 (Supervisor Dashboard)
2. View real-time machine heatmap
3. Check active alerts
4. Review lot details table
5. Monitor quality trends

### Test 3: API Endpoints

```bash
# Health check
curl http://localhost:8000/health

# Get current lot
curl http://localhost:8000/v1/lots/current

# Submit a sample
curl -X POST http://localhost:8000/v1/samples \
  -H "Content-Type: application/json" \
  -d '{
    "lot_id": "LOT-001",
    "machine_id": "MACHINE-001",
    "operator_id": "OP-001",
    "shift": "B",
    "weight_g": 38.42,
    "ts": "2026-06-22T11:42:08Z"
  }'

# Get machine stats
curl http://localhost:8000/v1/machines/MACHINE-001/stats
```

### Test 4: MQTT Messages

```bash
# Install MQTT client
pip install paho-mqtt

# Subscribe to sample topic
python -c "
import paho.mqtt.client as mqtt

def on_message(client, userdata, msg):
    print(f'Received: {msg.payload.decode()}')

client = mqtt.Client()
client.on_message = on_message
client.connect('localhost', 1883)
client.subscribe('mill/#')
client.loop_forever()
"
```

## Simulating Scale Data

The edge gateway simulator automatically generates sample data:

```bash
# Check simulator logs
docker-compose logs -f edge-gateway-simulator

# The simulator publishes MQTT messages every 2 seconds
# with realistic weight variations around 38.30g
```

## Viewing Logs

```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f api-gateway
docker-compose logs -f calculation-engine
docker-compose logs -f edge-gateway-simulator

# Last 100 lines
docker-compose logs --tail=100 api-gateway
```

## Stopping the System

```bash
# Stop all services (preserves data)
docker-compose down

# Stop and remove all data (fresh start)
docker-compose down -v

# Stop specific service
docker-compose stop api-gateway
```

## Troubleshooting

### Port Already in Use

If ports 3000, 3001, 8000, etc. are already in use:

```bash
# Edit docker-compose.yml
# Change port mappings, e.g., "3000:80" to "3002:80"
```

### Database Connection Issues

```bash
# Check database is running
docker-compose ps timescaledb postgres

# View database logs
docker-compose logs timescaledb

# Restart database
docker-compose restart timescaledb
```

### Out of Memory

```bash
# Check Docker resource allocation
# Docker Desktop: Settings > Resources > Memory
# Allocate at least 8GB

# Or reduce services in docker-compose.yml
# Comment out ml-service, grafana, prometheus if not needed
```

### Permission Denied on start.sh

```bash
# Linux/Mac
chmod +x scripts/start.sh

# Windows (PowerShell as Administrator)
Set-ExecutionPolicy RemoteSigned
.\scripts\start.ps1
```

## Development Mode

### Run Individual Services

```bash
# Start only databases
docker-compose up -d timescaledb postgres redis emqx

# Run API gateway locally
cd backend/api-gateway
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Run calculation engine locally
cd backend/calculation-engine
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001

# Run frontend locally
cd frontend/operator-app
# Just open index.html in browser (static files)
```

### Hot Reload

The Docker Compose setup includes volume mounts for development:

```yaml
volumes:
  - ./backend/api-gateway:/app  # Code changes auto-reload
```

## Next Steps

1. **Configure Real Scale:** Update `edge/scale-driver/scale_driver.py` with your scale's serial port/connection details
2. **Set Up Keycloak:** Import realm configuration from `security/keycloak/realm-export.json`
3. **Configure Alerts:** Add Twilio/SendGrid credentials to `.env` for SMS/email alerts
4. **Load ML Models:** Place trained models in `ml/models/` directory
5. **Production Deployment:** Follow `docs/deployment/README.md` for production setup

## Support

- Documentation: `docs/` directory
- Issues: Check logs with `docker-compose logs`
- Reset: `docker-compose down -v` then `docker-compose up -d`

## What's Running?

After startup, you'll have:

- ✅ 3 databases (TimescaleDB, PostgreSQL, Redis)
- ✅ MQTT broker (EMQX)
- ✅ 4 backend services (API, Calculation, Alert, ML)
- ✅ 2 frontend apps (Operator, Supervisor)
- ✅ Identity management (Keycloak)
- ✅ Monitoring (Prometheus, Grafana, Loki)
- ✅ Edge gateway simulator
- ✅ 15+ Docker containers

**Total startup time:** ~30-60 seconds
**Memory usage:** ~4-6GB
**Disk usage:** ~10GB