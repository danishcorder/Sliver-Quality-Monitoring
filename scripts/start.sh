#!/bin/bash
# ============================================
# Quality Monitoring Platform - Startup Script
# ============================================

set -e

echo "=========================================="
echo "Quality Monitoring Platform - Starting..."
echo "=========================================="

# Check if Docker is installed
if ! command -v docker &> /dev/null; then
    echo "ERROR: Docker is not installed. Please install Docker first."
    exit 1
fi

if ! command -v docker-compose &> /dev/null; then
    echo "ERROR: Docker Compose is not installed. Please install Docker Compose first."
    exit 1
fi

# Create .env file if it doesn't exist
if [ ! -f .env ]; then
    echo "Creating .env file from .env.example..."
    cp .env.example .env
    echo "WARNING: Using default passwords. Please update .env with secure values."
fi

# Create required directories
echo "Creating required directories..."
mkdir -p logs
mkdir -p database/schema
mkdir -p monitoring/grafana/dashboards
mkdir -p security/keycloak
mkdir -p ml/models

# Pull latest images
echo "Pulling Docker images..."
docker-compose pull

# Start services
echo "Starting services..."
docker-compose up -d

# Wait for services to be healthy
echo "Waiting for services to start..."
sleep 10

# Check service health
echo "Checking service health..."
docker-compose ps

# Display access URLs
echo ""
echo "=========================================="
echo "Services Started Successfully!"
echo "=========================================="
echo ""
echo "Access URLs:"
echo "  - Operator App:       http://localhost:3000"
echo "  - Supervisor Dashboard: http://localhost:3001"
echo "  - API Gateway:        http://localhost:8000"
echo "  - Calculation Engine: http://localhost:8001"
echo "  - Alert Service:      http://localhost:8002"
echo "  - ML Service:         http://localhost:8003"
echo "  - EMQX Dashboard:     http://localhost:18083"
echo "  - Keycloak:           http://localhost:8080"
echo "  - Grafana:            http://localhost:3001"
echo "  - Prometheus:         http://localhost:9090"
echo ""
echo "Database:"
echo "  - TimescaleDB:        localhost:5432"
echo "  - PostgreSQL:         localhost:5433"
echo "  - Redis:              localhost:6379"
echo ""
echo "Default Credentials:"
echo "  - Keycloak: admin / admin"
echo "  - Grafana: admin / admin"
echo "  - Databases: postgres / quality123"
echo ""
echo "To view logs:"
echo "  docker-compose logs -f [service-name]"
echo ""
echo "To stop:"
echo "  docker-compose down"
echo ""
echo "=========================================="