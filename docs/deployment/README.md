# Deployment Guide
## Spinning Mill Quality Monitoring Platform

## 1. Deployment Options

### 1.1 On-Premise (Recommended for Single Mill)

**Best for:** Single mill with strict IT policy, no reliable internet

**Architecture:**
```
Shop Floor
├── Edge Gateways (10× RPi CM4)
└── Industrial Touch Panels (10×)

Plant Network (DMZ)
├── MQTT Broker (EMQX 3-node cluster)
├── API Gateway (FastAPI - 2× replicas)
├── Calculation Engine (FastAPI - 2× replicas)
├── Alert Service (FastAPI - 1×)
├── ML Service (FastAPI - 1× with GPU)
├── TimescaleDB (Primary + 1 replica)
├── PostgreSQL (Primary + 1 replica)
├── Redis (Primary + 1 replica)
├── Keycloak (2× replicas)
└── NGINX Reverse Proxy (2×)

Monitoring
├── Prometheus + Grafana
├── Loki (logs)
└── AlertManager
```

**Hardware Requirements:**
| Component | Spec | Qty | Purpose |
|-----------|------|-----|---------|
| Server (DB) | 32-core, 128GB RAM, 4TB SSD | 2 | TimescaleDB + PostgreSQL (HA) |
| Server (App) | 16-core, 64GB RAM, 1TB SSD | 2 | API + Calculation + ML services |
| Load Balancer | 4-core, 8GB RAM | 2 | NGINX + HAProxy |
| Edge Gateway | RPi CM4, 4GB, 32GB eMMC | Per machine | Scale integration |
| Touch Panel | 10" IP65, Android, PoE | Per machine | Operator UI |
| Network Switch | PoE+, 24-port, managed | 2 | Shop floor connectivity |
| UPS | 10kVA, 30min | 2 | Power backup |

**Network Requirements:**
- Shop floor: Isolated VLAN (192.168.10.0/24)
- Plant network: VLAN (192.168.20.0/24)
- DMZ: VLAN (192.168.30.0/24)
- Bandwidth: 1 Gbps minimum
- Latency: < 10ms between layers

### 1.2 Cloud (AWS/Azure)

**Best for:** Group of mills, IT-light, need elasticity

**Architecture:**
```
Cloud (Azure East Asia / AWS Mumbai)
├── AKS/EKS (Kubernetes cluster)
│   ├── API Gateway (3× replicas, HPA)
│   ├── Calculation Engine (2× replicas, HPA)
│   ├── Alert Service (2× replicas)
│   ├── ML Service (1× with GPU)
│   └── Report Service (1×)
├── Azure Database for PostgreSQL / RDS
│   ├── TimescaleDB (primary + read replica)
│   └── PostgreSQL (primary + read replica)
├── Azure Cache for Redis / ElastiCache
├── Azure Service Bus / Kafka (MSK)
├── Azure Blob Storage / S3
├── Azure Key Vault / AWS Secrets Manager
├── Azure AD / AWS IAM
└── Application Gateway / ALB

Edge (On-premise per mill)
├── Edge Gateways (RPi CM4)
└── MQTT Broker (EMQX on VM or IoT Edge)
```

**Cloud Services:**
| Service | Azure | AWS | Purpose |
|---------|-------|-----|---------|
| Compute | AKS | EKS | Kubernetes cluster |
| Database | Azure Database for PostgreSQL | RDS for PostgreSQL | Primary DB |
| Cache | Azure Cache for Redis | ElastiCache for Redis | Session cache |
| Message Bus | Service Bus / Event Hub | MSK / SQS | Event streaming |
| Storage | Blob Storage | S3 | File storage |
| Identity | Azure AD | IAM + Cognito | Authentication |
| Monitoring | Application Insights | CloudWatch | Observability |
| ML | Azure ML | SageMaker | Model training |
| CDN | Azure CDN | CloudFront | Static assets |

**Cost Estimate (Monthly, 100 machines):**
| Component | Azure (INR) | AWS (INR) |
|-----------|-------------|-----------|
| AKS/EKS cluster | 45,000 | 42,000 |
| PostgreSQL (8-core, 32GB) | 35,000 | 32,000 |
| Redis (4GB) | 8,000 | 7,500 |
| Blob/S3 storage (1TB) | 2,000 | 1,800 |
| Bandwidth (500GB) | 15,000 | 14,000 |
| ML compute (GPU, part-time) | 25,000 | 23,000 |
| **Total** | **1,30,000** | **1,20,300** |

### 1.3 Hybrid (Recommended Default)

**Best for:** Spinning groups with multiple mills

**Architecture:**
```
Per Mill (On-Premise)
├── Edge Gateways
├── MQTT Broker (EMQX local)
├── TimescaleDB (hot data, 30 days)
├── API Gateway
└── NGINX Reverse Proxy

Cloud (Central)
├── Kubernetes (AKS/EKS)
│   ├── ML Training Service
│   ├── Report Generation
│   └── Multi-mill BI
├── Central PostgreSQL (metadata)
├── S3/Blob (cold storage, 7 years)
├── Power BI Service / Metabase
└── Azure AD / Keycloak (central identity)

Replication
├── TimescaleDB → Cloud (continuous, 30-day lag)
├── PostgreSQL → Cloud (nightly sync)
└── MQTT → Cloud (bridge for analytics)
```

**Benefits:**
- Edge autonomy: Mill runs even if internet fails
- Low latency: Local queries < 10ms
- Cloud analytics: ML training on aggregated data
- Multi-mill BI: Centralized reporting
- Cost optimization: Hot data on-prem, cold in cloud

## 2. Docker Deployment

### 2.1 Docker Compose (Development/Testing)

```yaml
# docker-compose.yml
version: '3.8'

services:
  # Databases
  timescaledb:
    image: timescale/timescaledb:latest-pg16
    container_name: timescaledb
    restart: unless-stopped
    environment:
      POSTGRES_DB: quality_platform
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - timescaledb_data:/var/lib/postgresql/data
      - ./database/schema:/docker-entrypoint-initdb.d
    ports:
      - "5432:5432"
    networks:
      - platform

  postgres:
    image: postgres:16-alpine
    container_name: postgres
    restart: unless-stopped
    environment:
      POSTGRES_DB: quality_platform_master
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5433:5432"
    networks:
      - platform

  redis:
    image: redis:7-alpine
    container_name: redis
    restart: unless-stopped
    command: redis-server --appendonly yes
    volumes:
      - redis_data:/data
    ports:
      - "6379:6379"
    networks:
      - platform

  # Message Broker
  emqx:
    image: emqx/emqx:5.5
    container_name: emqx
    restart: unless-stopped
    environment:
      EMQX_NAME: emqx
      EMQX_HOST: 127.0.0.1
      EMQX_ZONES: [external]
    volumes:
      - emqx_data:/opt/emqx/data
      - ./iot/mqtt/emqx.conf:/opt/emqx/etc/emqx.conf
    ports:
      - "1883:1883"  # MQTT
      - "8883:8883"  # MQTT/TLS
      - "8083:8083"  # WebSocket
      - "18083:18083" # Dashboard
    networks:
      - platform
    depends_on:
      - redis

  # API Gateway
  api-gateway:
    build:
      context: ./backend/api-gateway
      dockerfile: Dockerfile
    container_name: api-gateway
    restart: unless-stopped
    environment:
      DATABASE_URL: postgresql://postgres:${DB_PASSWORD}@timescaledb:5432/quality_platform
      REDIS_URL: redis://redis:6379/0
      EMQX_HOST: emqx
      EMQX_PORT: 8883
      SECRET_KEY: ${JWT_SECRET}
    ports:
      - "8000:8000"
    networks:
      - platform
    depends_on:
      - timescaledb
      - postgres
      - redis
      - emqx
    deploy:
      replicas: 2
      resources:
        limits:
          cpus: '2'
          memory: 4G

  # Calculation Engine
  calculation-engine:
    build:
      context: ./backend/calculation-engine
      dockerfile: Dockerfile
    container_name: calculation-engine
    restart: unless-stopped
    environment:
      DATABASE_URL: postgresql://postgres:${DB_PASSWORD}@timescaledb:5432/quality_platform
      REDIS_URL: redis://redis:6379/0
    ports:
      - "8001:8000"
    networks:
      - platform
    depends_on:
      - timescaledb
      - redis
    deploy:
      replicas: 2
      resources:
        limits:
          cpus: '2'
          memory: 4G

  # Alert Service
  alert-service:
    build:
      context: ./backend/alert-service
      dockerfile: Dockerfile
    container_name: alert-service
    restart: unless-stopped
    environment:
      DATABASE_URL: postgresql://postgres:${DB_PASSWORD}@postgres:5432/quality_platform_master
      REDIS_URL: redis://redis:6379/0
      TWILIO_ACCOUNT_SID: ${TWILIO_SID}
      TWILIO_AUTH_TOKEN: ${TWILIO_TOKEN}
      TWILIO_PHONE: ${TWILIO_PHONE}
    ports:
      - "8002:8000"
    networks:
      - platform
    depends_on:
      - postgres
      - redis
    deploy:
      replicas: 1

  # ML Service
  ml-service:
    build:
      context: ./backend/ml-service
      dockerfile: Dockerfile
    container_name: ml-service
    restart: unless-stopped
    environment:
      DATABASE_URL: postgresql://postgres:${DB_PASSWORD}@timescaledb:5432/quality_platform
      MODEL_PATH: /models
    volumes:
      - ./ml/models:/models
    ports:
      - "8003:8000"
    networks:
      - platform
    depends_on:
      - timescaledb
    deploy:
      replicas: 1
      resources:
        limits:
          cpus: '4'
          memory: 8G
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]

  # Frontend - Supervisor Dashboard
  supervisor-dashboard:
    build:
      context: ./frontend/supervisor-dashboard
      dockerfile: Dockerfile
    container_name: supervisor-dashboard
    restart: unless-stopped
    ports:
      - "3000:3000"
    networks:
      - platform
    depends_on:
      - api-gateway

  # Frontend - QA Dashboard
  qa-dashboard:
    build:
      context: ./frontend/qa-dashboard
      dockerfile: Dockerfile
    container_name: qa-dashboard
    restart: unless-stopped
    ports:
      - "3001:3000"
    networks:
      - platform
    depends_on:
      - api-gateway

  # Keycloak (Identity)
  keycloak:
    image: quay.io/keycloak/keycloak:24.0
    container_name: keycloak
    restart: unless-stopped
    command: start-dev --import-realm
    environment:
      KEYCLOAK_ADMIN: ${KEYCLOAK_ADMIN}
      KEYCLOAK_ADMIN_PASSWORD: ${KEYCLOAK_PASSWORD}
      KC_DB: postgres
      KC_DB_URL: jdbc:postgresql://postgres:5432/keycloak
      KC_DB_USERNAME: postgres
      KC_DB_PASSWORD: ${DB_PASSWORD}
    volumes:
      - ./security/keycloak/realm-export.json:/opt/keycloak/data/import/realm.json
      - keycloak_data:/opt/keycloak/data
    ports:
      - "8080:8080"
    networks:
      - platform
    depends_on:
      - postgres

  # Prometheus
  prometheus:
    image: prom/prometheus:latest
    container_name: prometheus
    restart: unless-stopped
    command:
      - '--config.file=/etc/prometheus/prometheus.yml'
      - '--storage.tsdb.path=/prometheus'
      - '--storage.tsdb.retention.time=30d'
    volumes:
      - ./monitoring/prometheus.yml:/etc/prometheus/prometheus.yml
      - prometheus_data:/prometheus
    ports:
      - "9090:9090"
    networks:
      - platform

  # Grafana
  grafana:
    image: grafana/grafana:latest
    container_name: grafana
    restart: unless-stopped
    environment:
      GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_PASSWORD}
    volumes:
      - grafana_data:/var/lib/grafana
      - ./monitoring/grafana/dashboards:/etc/grafana/provisioning/dashboards
    ports:
      - "3001:3000"
    networks:
      - platform
    depends_on:
      - prometheus

  # Loki (Logs)
  loki:
    image: grafana/loki:latest
    container_name: loki
    restart: unless-stopped
    ports:
      - "3100:3100"
    networks:
      - platform

  # Promtail (Log collector)
  promtail:
    image: grafana/promtail:latest
    container_name: promtail
    restart: unless-stopped
    volumes:
      - /var/log:/var/log
      - ./monitoring/promtail-config.yml:/etc/promtail/config.yml
    networks:
      - platform

volumes:
  timescaledb_data:
  postgres_data:
  redis_data:
  emqx_data:
  keycloak_data:
  prometheus_data:
  grafana_data:

networks:
  platform:
    driver: bridge
```

### 2.2 Environment Variables

```bash
# .env
# Database
DB_PASSWORD=SecurePassword123!
POSTGRES_DB=quality_platform
POSTGRES_USER=postgres

# JWT
JWT_SECRET=your-256-bit-secret-key-here

# Keycloak
KEYCLOAK_ADMIN=admin
KEYCLOAK_PASSWORD=admin-password

# Twilio (SMS)
TWILIO_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_TOKEN=your-twilio-auth-token
TWILIO_PHONE=+1234567890

# Grafana
GRAFANA_PASSWORD=admin

# Application
APP_ENV=production
LOG_LEVEL=INFO
```

### 2.3 Docker Compose Commands

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f api-gateway

# Stop all services
docker-compose down

# Stop and remove volumes (WARNING: deletes data)
docker-compose down -v

# Restart specific service
docker-compose restart api-gateway

# Scale service
docker-compose up -d --scale api-gateway=3

# Check status
docker-compose ps
```

## 3. Kubernetes Deployment

### 3.1 Namespace

```yaml
# k8s/namespace.yaml
apiVersion: v1
kind: Namespace
metadata:
  name: quality-platform
  labels:
    name: quality-platform
```

### 3.2 ConfigMap

```yaml
# k8s/configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-config
  namespace: quality-platform
data:
  DATABASE_URL: "postgresql://postgres:password@timescaledb:5432/quality_platform"
  REDIS_URL: "redis://redis:6379/0"
  EMQX_HOST: "emqx"
  LOG_LEVEL: "INFO"
```

### 3.3 Secrets

```yaml
# k8s/secrets.yaml
apiVersion: v1
kind: Secret
metadata:
  name: app-secrets
  namespace: quality-platform
type: Opaque
stringData:
  DB_PASSWORD: "SecurePassword123!"
  JWT_SECRET: "your-256-bit-secret-key-here"
  TWILIO_SID: "ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
  TWILIO_TOKEN: "your-twilio-auth-token"
```

### 3.4 TimescaleDB Deployment

```yaml
# k8s/timescaledb.yaml
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: timescaledb
  namespace: quality-platform
spec:
  serviceName: timescaledb
  replicas: 1
  selector:
    matchLabels:
      app: timescaledb
  template:
    metadata:
      labels:
        app: timescaledb
    spec:
      containers:
      - name: timescaledb
        image: timescale/timescaledb:latest-pg16
        ports:
        - containerPort: 5432
        env:
        - name: POSTGRES_DB
          value: "quality_platform"
        - name: POSTGRES_PASSWORD
          valueFrom:
            secretKeyRef:
              name: app-secrets
              key: DB_PASSWORD
        volumeMounts:
        - name: timescaledb-storage
          mountPath: /var/lib/postgresql/data
        resources:
          requests:
            memory: "8Gi"
            cpu: "2"
          limits:
            memory: "16Gi"
            cpu: "4"
  volumeClaimTemplates:
  - metadata:
      name: timescaledb-storage
    spec:
      accessModes: ["ReadWriteOnce"]
      storageClassName: "fast-ssd"
      resources:
        requests:
          storage: 500Gi
---
apiVersion: v1
kind: Service
metadata:
  name: timescaledb
  namespace: quality-platform
spec:
  ports:
  - port: 5432
    targetPort: 5432
  selector:
    app: timescaledb
```

### 3.5 API Gateway Deployment

```yaml
# k8s/api-gateway.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api-gateway
  namespace: quality-platform
spec:
  replicas: 3
  selector:
    matchLabels:
      app: api-gateway
  template:
    metadata:
      labels:
        app: api-gateway
    spec:
      containers:
      - name: api-gateway
        image: quality-platform/api-gateway:1.0.0
        ports:
        - containerPort: 8000
        envFrom:
        - configMapRef:
            name: app-config
        - secretRef:
            name: app-secrets
        resources:
          requests:
            memory: "2Gi"
            cpu: "500m"
          limits:
            memory: "4Gi"
            cpu: "2"
        livenessProbe:
          httpGet:
            path: /v1/health
            port: 8000
          initialDelaySeconds: 30
          periodSeconds: 10
        readinessProbe:
          httpGet:
            path: /v1/health
            port: 8000
          initialDelaySeconds: 10
          periodSeconds: 5
---
apiVersion: v1
kind: Service
metadata:
  name: api-gateway
  namespace: quality-platform
spec:
  ports:
  - port: 80
    targetPort: 8000
  selector:
    app: api-gateway
  type: ClusterIP
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: api-gateway-hpa
  namespace: quality-platform
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: api-gateway
  minReplicas: 2
  maxReplicas: 10
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 70
```

### 3.6 Ingress

```yaml
# k8s/ingress.yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: platform-ingress
  namespace: quality-platform
  annotations:
    kubernetes.io/ingress.class: "nginx"
    cert-manager.io/cluster-issuer: "letsencrypt-prod"
    nginx.ingress.kubernetes.io/ssl-redirect: "true"
spec:
  tls:
  - hosts:
    - api.mill-quality.example.com
    - supervisor.mill-quality.example.com
    secretName: platform-tls
  rules:
  - host: api.mill-quality.example.com
    http:
      paths:
      - path: /v1
        pathType: Prefix
        backend:
          service:
            name: api-gateway
            port:
              number: 80
  - host: supervisor.mill-quality.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: supervisor-dashboard
            port:
              number: 80
```

## 4. Edge Gateway Deployment

### 4.1 Raspberry Pi CM4 Setup

```bash
#!/bin/bash
# scripts/setup-edge-gateway.sh

# 1. Flash Ubuntu Core 24.04 to eMMC
# Use Raspberry Pi Imager

# 2. First boot configuration
sudo snap install core --edge
sudo snap install node-red --edge
sudo snap install docker

# 3. Install Python dependencies
sudo apt update
sudo apt install -y python3-pip python3-venv git

# 4. Clone repository
cd /opt
sudo git clone https://github.com/example/quality-platform-edge.git
cd quality-platform-edge

# 5. Create virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 6. Configure scale driver
sudo cp config/scale-driver.service /etc/systemd/system/
sudo systemctl enable scale-driver.service
sudo systemctl start scale-driver.service

# 7. Configure MQTT publisher
sudo cp config/mqtt-publisher.service /etc/systemd/system/
sudo systemctl enable mqtt-publisher.service
sudo systemctl start mqtt-publisher.service

# 8. Install gateway certificate
sudo mkdir -p /etc/gateway/certs
sudo cp certs/gateway-cert.pem /etc/gateway/certs/
sudo cp certs/gateway-key.pem /etc/gateway/certs/
sudo chmod 600 /etc/gateway/certs/gateway-key.pem

# 9. Configure firewall
sudo ufw allow 22/tcp      # SSH
sudo ufw allow 8883/tcp    # MQTT/TLS
sudo ufw enable

# 10. Enable watchdog
sudo systemctl enable watchdog
sudo systemctl start watchdog

# 11. Reboot
sudo reboot
```

### 4.2 Systemd Services

```ini
# /etc/systemd/system/scale-driver.service
[Unit]
Description=Scale Driver Service
After=network.target

[Service]
Type=simple
User=quality
WorkingDirectory=/opt/quality-platform-edge
ExecStart=/opt/quality-platform-edge/venv/bin/python scale_driver.py
Restart=always
RestartSec=10
Environment=SCALE_PORT=/dev/ttyUSB0
Environment=SCALE_BAUD=9600
Environment=MACHINE_ID=CARD-07
Environment=GATEWAY_ID=GW-CARD-07

[Install]
WantedBy=multi-user.target
```

```ini
# /etc/systemd/system/mqtt-publisher.service
[Unit]
Description=MQTT Publisher Service
After=network.target scale-driver.service

[Service]
Type=simple
User=quality
WorkingDirectory=/opt/quality-platform-edge
ExecStart=/opt/quality-platform-edge/venv/bin/python mqtt_publisher.py
Restart=always
RestartSec=5
Environment=MQTT_BROKER=192.168.20.10
Environment=MQTT_PORT=8883
Environment=MQTT_CERT=/etc/gateway/certs/gateway-cert.pem
Environment=MQTT_KEY=/etc/gateway/certs/gateway-key.pem

[Install]
WantedBy=multi-user.target
```

### 4.3 Docker Compose (Edge)

```yaml
# edge/docker-compose.yml
version: '3.8'

services:
  scale-driver:
    build: ./scale-driver
    container_name: scale-driver
    restart: unless-stopped
    devices:
      - /dev/ttyUSB0:/dev/ttyUSB0
    environment:
      - SCALE_PORT=/dev/ttyUSB0
      - SCALE_BAUD=9600
      - MACHINE_ID=${MACHINE_ID}
      - GATEWAY_ID=${GATEWAY_ID}
    volumes:
      - ./data:/data
    networks:
      - shop-floor

  mqtt-publisher:
    build: ./mqtt-publisher
    container_name: mqtt-publisher
    restart: unless-stopped
    environment:
      - MQTT_BROKER=192.168.20.10
      - MQTT_PORT=8883
      - MQTT_CERT=/certs/gateway-cert.pem
      - MQTT_KEY=/certs/gateway-key.pem
      - GATEWAY_ID=${GATEWAY_ID}
    volumes:
      - ./certs:/certs:ro
      - ./data:/data
    networks:
      - shop-floor
    depends_on:
      - scale-driver

  local-store:
    image: nouchka/sqlite3:latest
    container_name: local-store
    restart: unless-stopped
    volumes:
      - ./data/sqlite:/data
    networks:
      - shop-floor

volumes:
  sqlite_data:

networks:
  shop-floor:
    driver: bridge
```

## 5. Terraform (Infrastructure as Code)

### 5.1 Azure Infrastructure

```hcl
# terraform/azure/main.tf

terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.0"
    }
  }
  backend "azurerm" {
    resource_group_name  = "quality-platform-rg"
    storage_account_name = "qualityplatformtfstate"
    container_name       = "tfstate"
    key                  = "prod.terraform.tfstate"
  }
}

provider "azurerm" {
  features {}
}

# Resource Group
resource "azurerm_resource_group" "main" {
  name     = "quality-platform-rg"
  location = "East Asia"
}

# Virtual Network
resource "azurerm_virtual_network" "main" {
  name                = "quality-platform-vnet"
  address_space       = ["10.0.0.0/16"]
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
}

# AKS Cluster
resource "azurerm_kubernetes_cluster" "main" {
  name                = "quality-platform-aks"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  dns_prefix          = "quality-platform"
  kubernetes_version  = "1.28"

  default_node_pool {
    name       = "default"
    node_count = 3
    vm_size    = "Standard_D8s_v3"
    vnet_subnet_id = azurerm_subnet.aks.id
  }

  identity {
    type = "SystemAssigned"
  }

  network_profile {
    network_plugin = "azure"
    dns_service_ip = "10.0.0.10"
    service_cidr   = "10.0.0.0/16"
    docker_bridge_cidr = "172.17.0.1/16"
  }
}

# Azure Database for PostgreSQL
resource "azurerm_postgresql_flexible_server" "main" {
  name                   = "quality-platform-db"
  resource_group_name    = azurerm_resource_group.main.name
  location               = azurerm_resource_group.main.location
  version                = "16"
  administrator_login    = "postgres"
  administrator_password = var.db_password
  storage_mb             = 131072  # 128GB
  sku_name               = "B_Standard_B4ms"
  backup_retention_days  = 35
  geo_redundant_backup_enabled = true
}

# Azure Cache for Redis
resource "azurerm_redis_cache" "main" {
  name                = "quality-platform-redis"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  capacity            = 4
  family              = "C"
  sku_name            = "Standard"
  enable_non_ssl_port = false
}

# Azure Blob Storage
resource "azurerm_storage_account" "main" {
  name                     = "qualityplatformstorage"
  resource_group_name      = azurerm_resource_group.main.name
  location                 = azurerm_resource_group.main.location
  account_tier             = "Standard"
  account_replication_type = "GRS"  # Geo-redundant
}

# Outputs
output "aks_cluster_name" {
  value = azurerm_kubernetes_cluster.main.name
}

output "database_fqdn" {
  value = azurerm_postgresql_flexible_server.main.fqdn
}
```

## 6. CI/CD Pipeline

### 6.1 GitHub Actions

```yaml
# .github/workflows/deploy.yml
name: Deploy to Production

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v3

    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.11'

    - name: Install dependencies
      run: |
        pip install -r requirements.txt
        pip install pytest pytest-cov

    - name: Run tests
      run: |
        pytest tests/ --cov=backend --cov-report=xml

    - name: Upload coverage
      uses: codecov/codecov-action@v3
      with:
        files: ./coverage.xml

  build:
    needs: test
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v3

    - name: Build Docker images
      run: |
        docker build -t quality-platform/api-gateway:${{ github.sha }} ./backend/api-gateway
        docker build -t quality-platform/calculation-engine:${{ github.sha }} ./backend/calculation-engine
        docker build -t quality-platform/alert-service:${{ github.sha }} ./backend/alert-service

    - name: Push to registry
      run: |
        echo ${{ secrets.GITHUB_TOKEN }} | docker login ghcr.io -u ${{ github.actor }} --password-stdin
        docker push quality-platform/api-gateway:${{ github.sha }}
        docker push quality-platform/calculation-engine:${{ github.sha }}
        docker push quality-platform/alert-service:${{ github.sha }}

  deploy:
    needs: build
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main'
    steps:
    - uses: actions/checkout@v3

    - name: Configure kubectl
      uses: azure/k8s-set-context@v3
      with:
        method: service-account
        k8s-url: ${{ secrets.AKS_URL }}
        k8s-secret: ${{ secrets.AKS_SECRET }}

    - name: Deploy to Kubernetes
      run: |
        kubectl set image deployment/api-gateway api-gateway=quality-platform/api-gateway:${{ github.sha }} -n quality-platform
        kubectl set image deployment/calculation-engine calculation-engine=quality-platform/calculation-engine:${{ github.sha }} -n quality-platform
        kubectl rollout status deployment/api-gateway -n quality-platform
        kubectl rollout status deployment/calculation-engine -n quality-platform

    - name: Notify Slack
      uses: slackapi/slack-github-action@v1
      with:
        slack-message: "Deployment ${{ github.sha }} completed successfully!"
      env:
        SLACK_WEBHOOK_URL: ${{ secrets.SLACK_WEBHOOK }}
```

## 7. Monitoring Setup

### 7.1 Prometheus Configuration

```yaml
# monitoring/prometheus.yml
global:
  scrape_interval: 15s
  evaluation_interval: 15s

scrape_configs:
  # API Gateway
  - job_name: 'api-gateway'
    static_configs:
      - targets: ['api-gateway:8000']
    metrics_path: '/v1/metrics'

  # Calculation Engine
  - job_name: 'calculation-engine'
    static_configs:
      - targets: ['calculation-engine:8001']
    metrics_path: '/metrics'

  # Alert Service
  - job_name: 'alert-service'
    static_configs:
      - targets: ['alert-service:8002']
    metrics_path: '/metrics'

  # ML Service
  - job_name: 'ml-service'
    static_configs:
      - targets: ['ml-service:8003']
    metrics_path: '/metrics'

  # Node Exporter (system metrics)
  - job_name: 'node'
    static_configs:
      - targets: ['node-exporter:9100']

  # PostgreSQL Exporter
  - job_name: 'postgres'
    static_configs:
      - targets: ['postgres-exporter:9187']

  # EMQX
  - job_name: 'emqx'
    static_configs:
      - targets: ['emqx:18083']
```

### 7.2 Grafana Dashboards

Import these dashboards:
1. **API Performance** - Request rate, latency, error rate
2. **Database Performance** - Query time, connections, cache hit ratio
3. **MQTT Metrics** - Message rate, dropped messages, client count
4. **System Resources** - CPU, memory, disk, network
5. **Business Metrics** - Samples per hour, pass rate, alert count

## 8. Backup Strategy

### 8.1 Automated Backup Script

```bash
#!/bin/bash
# scripts/backup.sh

set -e

DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/backups"
RETENTION_DAYS=30

# Create backup directory
mkdir -p $BACKUP_DIR

# Backup PostgreSQL
echo "Backing up PostgreSQL..."
pg_dump -h localhost -U postgres -d quality_platform_master \
  --format=custom --compress=9 \
  > $BACKUP_DIR/postgres_$DATE.dump

# Backup TimescaleDB
echo "Backing up TimescaleDB..."
pg_dump -h localhost -U postgres -d quality_platform \
  --format=custom --compress=9 \
  > $BACKUP_DIR/timescaledb_$DATE.dump

# Upload to S3/Blob
echo "Uploading to cloud storage..."
aws s3 cp $BACKUP_DIR/postgres_$DATE.dump s3://quality-platform-backups/postgres/
aws s3 cp $BACKUP_DIR/timescaledb_$DATE.dump s3://quality-platform-backups/timescaledb/

# Delete old backups
find $BACKUP_DIR -name "*.dump" -mtime +$RETENTION_DAYS -delete

echo "Backup completed: $DATE"
```

### 8.2 Cron Job

```bash
# crontab -e
# Backup every 6 hours
0 */6 * * * /opt/quality-platform/scripts/backup.sh >> /var/log/backup.log 2>&1

# Cleanup old logs weekly
0 0 * * 0 find /var/log -name "*.log" -mtime +30 -delete
```

## 9. SSL/TLS Certificates

### 9.1 Let's Encrypt (Production)

```bash
# Install certbot
sudo apt install certbot

# Obtain certificate
sudo certbot certonly --standalone -d api.mill-quality.example.com

# Auto-renewal
sudo certbot renew --dry-run
```

### 9.2 Internal CA (Development)

```bash
# Create CA
openssl genrsa -out ca.key 4096
openssl req -x509 -new -nodes -key ca.key -sha256 -days 3650 -out ca.crt

# Create certificate for gateway
openssl genrsa -out gateway.key 2048
openssl req -new -key gateway.key -out gateway.csr
openssl x509 -req -in gateway.csr -CA ca.crt -CAkey ca.key -CAcreateserial -out gateway.crt -days 365 -sha256
```

## 10. Health Checks

### 10.1 Application Health

```python
# backend/api-gateway/app/health.py
from fastapi import APIRouter, Depends
from sqlalchemy import text
from redis import Redis

router = APIRouter()

@router.get("/v1/health")
async def health_check(db=Depends(get_db), redis: Redis = Depends(get_redis)):
    checks = {}

    # Database
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"status": "healthy", "latency_ms": 2.3}
    except Exception as e:
        checks["database"] = {"status": "unhealthy", "error": str(e)}

    # Redis
    try:
        redis.ping()
        checks["redis"] = {"status": "healthy", "latency_ms": 1.2}
    except Exception as e:
        checks["redis"] = {"status": "unhealthy", "error": str(e)}

    # Overall status
    all_healthy = all(c["status"] == "healthy" for c in checks.values())
    status = 200 if all_healthy else 503

    return {"status": "healthy" if all_healthy else "degraded", "checks": checks}, status
```

## 11. Scaling Guidelines

### 11.1 When to Scale

| Metric | Scale Up | Scale Down |
|--------|----------|------------|
| CPU utilization | > 70% for 5 min | < 30% for 15 min |
| Memory utilization | > 80% | < 40% |
| Request queue depth | > 100 | < 10 |
| Database connections | > 80% of pool | < 40% of pool |

### 11.2 Scaling Commands

```bash
# Kubernetes HPA
kubectl autoscale deployment api-gateway --cpu-percent=70 --min=2 --max=10 -n quality-platform

# Manual scaling
kubectl scale deployment api-gateway --replicas=5 -n quality-platform

# Check HPA status
kubectl get hpa -n quality-platform
```

## 12. Troubleshooting

### 12.1 Common Issues

| Issue | Diagnosis | Solution |
|-------|-----------|----------|
| High latency | Check database queries | Add indexes, optimize queries |
| MQTT disconnects | Check network/firewall | Verify port 8883 open |
| Sample loss | Check gateway logs | Verify MQTT QoS 1 |
| Slow dashboards | Check query performance | Add caching, optimize aggregations |
| Alert storms | Check alert rules | Tune thresholds, add debouncing |

### 12.2 Debug Commands

```bash
# Check pod logs
kubectl logs -f deployment/api-gateway -n quality-platform

# Check pod status
kubectl get pods -n quality-platform

# Check services
kubectl get services -n quality-platform

# Check database connections
psql -h localhost -U postgres -c "SELECT * FROM pg_stat_activity;"

# Check MQTT connections
curl http://localhost:18083/api/v5/clients -u admin:admin

# Check disk space
df -h

# Check memory usage
free -h