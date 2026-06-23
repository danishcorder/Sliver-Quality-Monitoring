# Security Architecture
## Spinning Mill Quality Monitoring Platform

## 1. Security Overview

### 1.1 Security Principles

1. **Defense in Depth** - Multiple layers of security controls
2. **Least Privilege** - Minimal access rights for users and services
3. **Zero Trust** - Never trust, always verify
4. **OT/IT Segmentation** - Separate networks for operational and enterprise systems
5. **Data Protection** - Encrypt data in transit and at rest
6. **Auditability** - Immutable logs for compliance

### 1.2 Threat Model

| Threat | Impact | Likelihood | Mitigation |
|--------|--------|------------|------------|
| Unauthorized access to operator screens | Medium | Low | RFID + JWT, short-lived tokens |
| Data tampering (sample manipulation) | High | Low | mTLS, audit logs, blockchain-ready |
| MQTT broker compromise | High | Medium | mTLS, certificate rotation, network segmentation |
| Database breach | High | Low | Encryption at rest, RBAC, audit logs |
| Edge device hijacking | Medium | Medium | X.509 certs, secure boot, OTA updates |
| Insider threat (operator fraud) | Medium | Medium | RBAC, audit trails, anomaly detection |
| DDoS attack | Medium | Medium | Rate limiting, WAF, cloud DDoS protection |
| Ransomware | High | Low | Backups, air-gapped storage, network segmentation |

## 2. OT/IT Security Architecture

### 2.1 Purdue Model Implementation

```
┌─────────────────────────────────────────────────────────────────────┐
│  LEVEL 5: Enterprise Network (Corporate IT)                          │
│  - Management Dashboards                                             │
│  - Power BI / Metabase                                               │
│  - ERP Integration (SAP/Odoo)                                        │
│  - VPN / Remote Access                                               │
└──────────────────────────┬──────────────────────────────────────────┘
                           │
                           ▼  Firewall + DMZ (Reverse Proxy)
┌─────────────────────────────────────────────────────────────────────┐
│  LEVEL 4: Site Business Systems                                      │
│  - NGINX Reverse Proxy (TLS termination)                             │
│  - API Gateway (FastAPI)                                             │
│  - Dashboards (Next.js)                                              │
│  - Keycloak (Identity Provider)                                      │
│  - Web Application Firewall (ModSecurity)                            │
└──────────────────────────┬──────────────────────────────────────────┘
                           │
                           ▼  Firewall + DMZ
┌─────────────────────────────────────────────────────────────────────┐
│  LEVEL 3: Site Operations (DMZ)                                      │
│  - MQTT Broker (EMQX) - mTLS only                                   │
│  - Calculation Engine (FastAPI)                                      │
│  - Alert Service (FastAPI)                                           │
│  - ML Service (FastAPI)                                              │
│  - TimescaleDB (encrypted at rest)                                   │
│  - PostgreSQL (encrypted at rest)                                    │
│  - Redis (password protected)                                        │
└──────────────────────────┬──────────────────────────────────────────┘
                           │
                           ▼  Firewall (strict rules)
┌─────────────────────────────────────────────────────────────────────┐
│  LEVEL 2: Control/Monitoring                                         │
│  - Edge Gateways (RPi CM4) - X.509 certs                            │
│  - SCADA (optional, isolated)                                        │
│  - HMIs (industrial touch panels)                                    │
│  - Network: 192.168.10.0/24 (VLAN 10)                               │
└──────────────────────────┬──────────────────────────────────────────┘
                           │
                           ▼  Isolated Network (no internet)
┌─────────────────────────────────────────────────────────────────────┐
│  LEVEL 1: Sensors/Actuators                                          │
│  - Digital Balances (RS232/USB/BLE)                                  │
│  - Card Auto-leveller DIO                                            │
│  - Environmental sensors (RH/T)                                      │
│  - Andon lights (GPIO)                                               │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 Network Segmentation

```yaml
# Network Zones and Firewall Rules

zones:
  - name: shop_floor
    vlan: 10
    subnet: 192.168.10.0/24
    description: "Edge devices, scales, touch panels"
    allowed:
      - to: plant_network
        ports: [8883]  # MQTT/TLS only
        protocols: [tcp]

  - name: plant_network
    vlan: 20
    subnet: 192.168.20.0/24
    description: "MQTT broker, databases, application servers"
    allowed:
      - to: dmz
        ports: [80, 443]  # HTTP/HTTPS
        protocols: [tcp]
      - from: shop_floor
        ports: [8883]
        protocols: [tcp]

  - name: dmz
    vlan: 30
    subnet: 192.168.30.0/24
    description: "Reverse proxy, API gateway"
    allowed:
      - to: enterprise
        ports: [443]
        protocols: [tcp]
      - from: plant_network
        ports: [8000, 8001, 8002, 8003]  # Internal APIs
        protocols: [tcp]

  - name: enterprise
    vlan: 100
    subnet: 10.0.100.0/24
    description: "Corporate network, management dashboards"
    allowed:
      - to: dmz
        ports: [443]
        protocols: [tcp]

# Firewall Rules (iptables/nftables example)
rules:
  - zone: shop_floor
    direction: OUTPUT
    action: DROP
    dest: any
    ports: "!8883"

  - zone: plant_network
    direction: INPUT
    action: ACCEPT
    source: shop_floor
    ports: [8883]

  - zone: dmz
    direction: INPUT
    action: DROP
    source: any
    ports: "!80,!443"
```

## 3. Authentication & Authorization

### 3.1 Authentication Methods

#### 3.1.1 Operator Authentication (RFID + JWT)

```python
# backend/api-gateway/app/auth/rfid_auth.py

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from datetime import datetime, timedelta
from jose import JWTError, jwt
from passlib.context import CryptContext
import secrets

router = APIRouter()

# Configuration
SECRET_KEY = "your-256-bit-secret-key-here"  # Load from environment
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15  # Short-lived for operators

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

class RFIDLoginRequest(BaseModel):
    rfid_tag: str
    gateway_id: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    operator_id: str
    operator_name: str
    permissions: list[str]

@router.post("/v1/auth/rfid-login", response_model=TokenResponse)
async def rfid_login(request: RFIDLoginRequest, db=Depends(get_db)):
    """
    Authenticate operator via RFID badge
    Returns short-lived JWT token (15 minutes)
    """
    # Hash RFID tag (never store plain RFID)
    rfid_hash = pwd_context.hash(request.rfid_tag)

    # Look up operator
    operator = await db.operators.find_one({
        "rfid_hash": rfid_hash,
        "status": "active"
    })

    if not operator:
        # Try to verify without hashing (for demo)
        operator = await db.operators.find_one({
            "rfid_hash": request.rfid_tag,
            "status": "active"
        })

    if not operator:
        raise HTTPException(
            status_code=403,
            detail="RFID not registered or inactive"
        )

    # Check if operator is authorized for this gateway/machine
    gateway = await db.gateways.find_one({
        "gateway_id": request.gateway_id,
        "machine_id": {"$in": operator.get("authorized_machines", [])}
    })

    if not gateway:
        raise HTTPException(
            status_code=403,
            detail="Not authorized for this machine"
        )

    # Create JWT token
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    token_data = {
        "sub": operator["id"],
        "operator_id": operator["code"],
        "name": operator["name"],
        "role": "operator",
        "permissions": ["confirm_sample", "view_lot", "retake_sample"],
        "gateway_id": request.gateway_id,
        "exp": expire
    }

    access_token = jwt.encode(token_data, SECRET_KEY, algorithm=ALGORITHM)

    # Log authentication
    await db.audit_logs.insert_one({
        "ts": datetime.utcnow(),
        "actor": operator["id"],
        "actor_type": "operator",
        "action": "auth.rfid_login",
        "entity": "operator",
        "entity_id": operator["id"],
        "after": {"gateway_id": request.gateway_id}
    })

    return TokenResponse(
        access_token=access_token,
        token_type="Bearer",
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        operator_id=operator["code"],
        operator_name=operator["name"],
        permissions=token_data["permissions"]
    )

class PINLoginRequest(BaseModel):
    operator_id: str
    pin: str
    gateway_id: str

@router.post("/v1/auth/pin-login", response_model=TokenResponse)
async def pin_login(request: PINLoginRequest, db=Depends(get_db)):
    """
    Fallback authentication via PIN (4 digits)
    """
    # Find operator
    operator = await db.operators.find_one({
        "code": request.operator_id,
        "status": "active"
    })

    if not operator:
        raise HTTPException(status_code=404, detail="Operator not found")

    # Verify PIN (hashed)
    if not pwd_context.verify(request.pin, operator["pin_hash"]):
        # Log failed attempt
        await db.audit_logs.insert_one({
            "ts": datetime.utcnow(),
            "actor": None,
            "action": "auth.pin_failed",
            "entity": "operator",
            "entity_id": operator["id"],
            "after": {"gateway_id": request.gateway_id}
        })

        raise HTTPException(status_code=401, detail="Invalid PIN")

    # Create token (same as RFID)
    # ... (same as above)

    return TokenResponse(...)
```

#### 3.1.2 Supervisor/Manager Authentication (OIDC)

```python
# backend/api-gateway/app/auth/oidc_auth.py

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2AuthorizationCodeBearer
from keycloak import KeycloakOpenID
import httpx

router = APIRouter()

# Keycloak configuration
KEYCLOAK_URL = "https://keycloak.example.com"
KEYCLOAK_REALM = "quality-platform"
KEYCLOAK_CLIENT_ID = "api-gateway"

keycloak_openid = KeycloakOpenID(
    server_url=KEYCLOAK_URL,
    client_id=KEYCLOAK_CLIENT_ID,
    realm_name=KEYCLOAK_REALM
)

oauth2_scheme = OAuth2AuthorizationCodeBearer(
    authorization_url=f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect/auth",
    token_url=f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect/token"
)

async def get_current_user(token: str = Depends(oauth2_scheme)):
    """
    Validate JWT token from Keycloak
    Used for supervisors, managers, QA, admin
    """
    try:
        # Verify token
        token_info = keycloak_openid.decode_token(
            token,
            validate=True
        )

        # Check expiration
        exp = token_info.get("exp")
        if exp and datetime.utcnow().timestamp() > exp:
            raise HTTPException(status_code=401, detail="Token expired")

        # Get user details
        user_id = token_info.get("sub")
        email = token_info.get("email")
        roles = token_info.get("realm_access", {}).get("roles", [])

        return {
            "user_id": user_id,
            "email": email,
            "roles": roles,
            "token": token
        }

    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(e)}")

async def require_role(required_role: str):
    """
    Dependency to require specific role
    Usage: @router.get("/admin", dependencies=[Depends(require_role("admin"))])
    """
    async def role_checker(current_user: dict = Depends(get_current_user)):
        if required_role not in current_user["roles"]:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{required_role}' required"
            )
        return current_user
    return role_checker

# Role-based endpoints
@router.get("/v1/admin/users")
async def list_users(user=Depends(require_role("admin"))):
    """Admin only"""
    pass

@router.get("/v1/supervisor/dashboard")
async def supervisor_dashboard(user=Depends(require_role("supervisor"))):
    """Supervisor or above"""
    pass

@router.get("/v1/qa/reports")
async def qa_reports(user=Depends(require_role("qa_engineer"))):
    """QA or above"""
    pass
```

### 3.2 Device Authentication (mTLS)

```python
# backend/api-gateway/app/auth/device_auth.py

from fastapi import APIRouter, Depends, HTTPException, Request
from cryptography import x509
from cryptography.hazmat.backends import default_backend
import base64

router = APIRouter()

# Trusted CA certificates
TRUSTED_CAS = [
    x509.load_pem_x509_certificate(open("certs/ca.pem", "rb").read(), default_backend()),
    # Add more CAs for rotation
]

async def verify_client_cert(request: Request):
    """
    Verify mTLS client certificate
    Called as dependency for device endpoints
    """
    # Get client cert from request
    client_cert = request.headers.get("X-SSL-Client-Cert")

    if not client_cert:
        raise HTTPException(status_code=401, detail="Client certificate required")

    try:
        # Decode base64 certificate
        cert_pem = base64.b64decode(client_cert)
        cert = x509.load_pem_x509_certificate(cert_pem, default_backend())

        # Verify against trusted CAs
        for ca_cert in TRUSTED_CAS:
            try:
                # Verify signature
                ca_cert.public_key().verify(
                    cert.signature,
                    cert.tbs_certificate_bytes,
                    cert.signature_hash_algorithm
                )

                # Check validity
                now = datetime.utcnow()
                if cert.not_valid_before <= now <= cert.not_valid_after:
                    # Extract gateway ID from CN
                    gateway_id = cert.subject.get_attributes_for_oid(
                        x509.NameOID.COMMON_NAME
                    )[0].value

                    return {
                        "gateway_id": gateway_id,
                        "cert_serial": cert.serial_number,
                        "valid_until": cert.not_valid_after
                    }

            except Exception:
                continue

        raise HTTPException(status_code=401, detail="Invalid certificate")

    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Certificate verification failed: {str(e)}")

# Protected endpoint for edge gateways
@router.post("/v1/samples")
async def submit_sample(
    request: Request,
    device=Depends(verify_client_cert)
):
    """
    Submit sample from edge gateway
    Requires valid mTLS certificate
    """
    # device contains gateway_id, cert_serial, etc.
    gateway_id = device["gateway_id"]

    # Process sample...
    pass
```

### 3.3 Role-Based Access Control (RBAC)

```yaml
# security/rbac/roles.yaml

roles:
  operator:
    description: "Shop floor operator"
    permissions:
      - confirm_sample
      - view_own_lot
      - retake_sample
      - call_supervisor
    constraints:
      - machine: "assigned_only"
      - shift: "current_shift"

  supervisor:
    description: "Department supervisor"
    permissions:
      - operator.permissions
      - view_all_machines_in_dept
      - acknowledge_alert
      - resolve_alert
      - create_lot
      - close_lot
      - view_reports
    constraints:
      - department: "assigned_only"

  qa_engineer:
    description: "Quality assurance engineer"
    permissions:
      - supervisor.permissions
      - view_all_departments
      - configure_quality_limits
      - generate_reports
      - export_data
      - view_ml_predictions

  production_manager:
    description: "Production manager"
    permissions:
      - view_all_departments
      - view_dashboards
      - export_reports
      - view_costs
      - view_oee

  mill_management:
    description: "Mill management / executive"
    permissions:
      - view_all_mills
      - view_executive_dashboards
      - view_financial_reports
      - view_multi_mill_analytics

  admin:
    description: "System administrator"
    permissions:
      - "*"  # All permissions

  it_admin:
    description: "IT administrator"
    permissions:
      - manage_users
      - manage_devices
      - manage_gateways
      - view_system_health
      - manage_certificates
      - "*"  # All except operator functions
```

```python
# backend/api-gateway/app/auth/rbac.py

from enum import Enum
from typing import List, Set

class Permission(str, Enum):
    # Sample operations
    CONFIRM_SAMPLE = "confirm_sample"
    VIEW_OWN_LOT = "view_own_lot"
    RETAKE_SAMPLE = "retake_sample"

    # Supervisor operations
    VIEW_ALL_MACHINES = "view_all_machines"
    ACKNOWLEDGE_ALERT = "acknowledge_alert"
    CREATE_LOT = "create_lot"
    CLOSE_LOT = "close_lot"

    # QA operations
    VIEW_ALL_DEPTS = "view_all_departments"
    CONFIGURE_LIMITS = "configure_limits"
    GENERATE_REPORTS = "generate_reports"

    # Management operations
    VIEW_DASHBOARDS = "view_dashboards"
    VIEW_COSTS = "view_costs"

    # Admin operations
    MANAGE_USERS = "manage_users"
    MANAGE_DEVICES = "manage_devices"

# Role-Permission mapping
ROLE_PERMISSIONS: dict[str, Set[Permission]] = {
    "operator": {
        Permission.CONFIRM_SAMPLE,
        Permission.VIEW_OWN_LOT,
        Permission.RETAKE_SAMPLE,
    },
    "supervisor": {
        Permission.CONFIRM_SAMPLE,
        Permission.VIEW_OWN_LOT,
        Permission.RETAKE_SAMPLE,
        Permission.VIEW_ALL_MACHINES,
        Permission.ACKNOWLEDGE_ALERT,
        Permission.CREATE_LOT,
        Permission.CLOSE_LOT,
    },
    "qa_engineer": {
        Permission.VIEW_ALL_MACHINES,
        Permission.ACKNOWLEDGE_ALERT,
        Permission.VIEW_ALL_DEPTS,
        Permission.CONFIGURE_LIMITS,
        Permission.GENERATE_REPORTS,
    },
    "admin": set(Permission),  # All permissions
}

class RBAC:
    """Role-Based Access Control checker"""

    def __init__(self, db):
        self.db = db

    async def check_permission(
        self,
        user_id: str,
        permission: Permission,
        resource: str = None
    ) -> bool:
        """
        Check if user has permission
        Optionally check resource-level access (e.g., specific department)
        """
        # Get user roles
        user = await self.db.users.find_one({"id": user_id})
        if not user:
            return False

        roles = user.get("roles", [])

        # Check if any role has the permission
        for role in roles:
            if permission in ROLE_PERMISSIONS.get(role, set()):
                # Additional resource-level check
                if resource and not await self._check_resource_access(user, resource):
                    return False
                return True

        return False

    async def _check_resource_access(self, user: dict, resource: str) -> bool:
        """Check if user can access specific resource"""
        # Example: Check if supervisor can access department
        if "department" in resource:
            user_depts = user.get("department_ids", [])
            return resource["department"] in user_depts

        return True
```

## 4. Data Protection

### 4.1 Encryption at Rest

```sql
-- PostgreSQL encryption (transparent data encryption)
-- Enable in postgresql.conf:
-- ssl = on
-- ssl_cert_file = 'server.crt'
-- ssl_key_file = 'server.key'

-- Encrypt sensitive columns using pgcrypto
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Operators table: Encrypt PII
CREATE TABLE operators (
    id UUID PRIMARY KEY,
    code VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(200) NOT NULL,
    rfid_hash VARCHAR(255),  -- Hashed, not encrypted
    phone_encrypted BYTEA,  -- Encrypted phone number
    email_encrypted BYTEA,  -- Encrypted email
    address_encrypted BYTEA  -- Encrypted address
);

-- Function to encrypt data
CREATE OR REPLACE FUNCTION encrypt_data(data TEXT, key TEXT)
RETURNS BYTEA AS $$
BEGIN
    RETURN pgp_sym_encrypt(data, key);
END;
$$ LANGUAGE plpgsql;

-- Function to decrypt data
CREATE OR REPLACE FUNCTION decrypt_data(encrypted_data BYTEA, key TEXT)
RETURNS TEXT AS $$
BEGIN
    RETURN pgp_sym_decrypt(encrypted_data, key);
END;
$$ LANGUAGE plpgsql;

-- Usage:
INSERT INTO operators (id, code, name, phone_encrypted)
VALUES (
    uuid_generate_v4(),
    'OP-2391',
    'Ravi Kumar',
    encrypt_data('+919876543210', 'encryption-key')
);

-- Decrypt:
SELECT decrypt_data(phone_encrypted, 'encryption-key') as phone
FROM operators
WHERE code = 'OP-2391';
```

### 4.2 Encryption in Transit

```yaml
# TLS Configuration for all services

tls:
  # Minimum TLS version
  min_version: "1.3"

  # Cipher suites (strong only)
  cipher_suites:
    - "TLS_AES_256_GCM_SHA384"
    - "TLS_CHACHA20_POLY1305_SHA256"
    - "TLS_AES_128_GCM_SHA256"

  # Certificate rotation
  cert_rotation_days: 90

  # Services requiring TLS
  services:
    mqtt:
      port: 8883
      cert: "/etc/certs/mqtt-server.crt"
      key: "/etc/certs/mqtt-server.key"
      ca: "/etc/certs/ca.crt"
      require_client_cert: true  # mTLS

    api_gateway:
      port: 443
      cert: "/etc/certs/api-gateway.crt"
      key: "/etc/certs/api-gateway.key"
      ca: "/etc/certs/ca.crt"

    postgresql:
      ssl: "on"
      ssl_cert_file: "/etc/certs/postgres.crt"
      ssl_key_file: "/etc/certs/postgres.key"
      ssl_ca_file: "/etc/certs/ca.crt"

    redis:
      tls: true
      cert: "/etc/certs/redis.crt"
      key: "/etc/certs/redis.key"
      ca: "/etc/certs/ca.crt"
```

### 4.3 Data Classification

```yaml
# data-classification.yaml

data_classes:
  - class: PUBLIC
    description: "Non-sensitive, can be shared"
    examples:
      - Dashboard aggregations
      - Anonymous statistics
    encryption: "None"
    retention: "1 year"

  - class: INTERNAL
    description: "Internal use only"
    examples:
      - Machine performance metrics
      - Shift schedules
    encryption: "TLS in transit"
    retention: "3 years"

  - class: CONFIDENTIAL
    description: "Sensitive business data"
    examples:
      - Quality results
      - Production volumes
      - Operator names
    encryption: "TLS + AES-256 at rest"
    retention: "7 years"
    access_control: "RBAC"

  - class: RESTRICTED
    description: "Highly sensitive, regulatory"
    examples:
      - Audit logs
      - RFID hashes
      - Financial data
    encryption: "TLS + AES-256 + column-level encryption"
    retention: "10 years"
    access_control: "RBAC + ABAC"
    audit: "Full audit trail"
```

## 5. Certificate Management

### 5.1 Certificate Authority (CA)

```bash
#!/bin/bash
# scripts/setup-ca.sh

# Create Root CA
openssl genrsa -out ca.key 4096
openssl req -x509 -new -nodes -key ca.key -sha256 -days 3650 -out ca.crt \
  -subj "/C=IN/ST=Tamil Nadu/L=Coimbatore/O=Spinning Mill/OU=IT/CN=Quality Platform Root CA"

# Create Intermediate CA (for service certificates)
openssl genrsa -out intermediate-ca.key 4096
openssl req -new -key intermediate-ca.key -out intermediate-ca.csr \
  -subj "/C=IN/ST=Tamil Nadu/L=Coimbatore/O=Spinning Mill/OU=IT/CN=Quality Platform Intermediate CA"
openssl x509 -req -in intermediate-ca.csr -CA ca.crt -CAkey ca.key \
  -CAcreateserial -out intermediate-ca.crt -days 1825 -sha256

# Create gateway certificate
openssl genrsa -out gateway.key 2048
openssl req -new -key gateway.key -out gateway.csr \
  -subj "/C=IN/ST=Tamil Nadu/L=Coimbatore/O=Spinning Mill/OU=Shop Floor/CN=GW-CARD-07"
openssl x509 -req -in gateway.csr -CA intermediate-ca.crt -CAkey intermediate-ca.key \
  -CAcreateserial -out gateway.crt -days 90 -sha256

# Verify certificate
openssl verify -CAfile ca.crt -untrusted intermediate-ca.crt gateway.crt
```

### 5.2 Automated Certificate Rotation

```python
# backend/api-gateway/app/cert_rotation.py

from datetime import datetime, timedelta
from cryptography import x509
from cryptography.hazmat.backends import default_backend
import asyncio

class CertificateRotationService:
    """Automatically rotate certificates before expiry"""

    def __init__(self, db, ca_client):
        self.db = db
        self.ca_client = ca_client
        self.rotation_threshold_days = 30  # Rotate 30 days before expiry

    async def check_and_rotate(self):
        """Check all certificates and rotate if needed"""
        # Get all active gateways
        gateways = await self.db.gateways.find({"status": "active"})

        for gateway in gateways:
            # Check certificate expiry
            cert = x509.load_pem_x509_certificate(
                gateway["cert_pem"].encode(),
                default_backend()
            )

            days_until_expiry = (cert.not_valid_after - datetime.utcnow()).days

            if days_until_expiry <= self.rotation_threshold_days:
                print(f"Rotating certificate for {gateway['gateway_id']} (expires in {days_until_expiry} days)")
                await self.rotate_certificate(gateway)

    async def rotate_certificate(self, gateway: dict):
        """Rotate certificate for gateway"""
        # Generate new CSR
        csr = self.ca_client.generate_csr(
            common_name=gateway["gateway_id"],
            organization="Spinning Mill",
            organizational_unit="Shop Floor"
        )

        # Sign with CA
        new_cert = self.ca_client.sign_certificate(
            csr,
            validity_days=90
        )

        # Update database
        await self.db.gateways.update_one(
            {"gateway_id": gateway["gateway_id"]},
            {
                "$set": {
                    "cert_pem": new_cert.pem,
                    "cert_serial": new_cert.serial_number,
                    "cert_issued_at": datetime.utcnow(),
                    "cert_expires_at": new_cert.not_valid_after
                }
            }
        )

        # Notify gateway to fetch new certificate
        await self.notify_gateway(gateway["gateway_id"], new_cert)

    async def notify_gateway(self, gateway_id: str, cert):
        """Send new certificate to gateway via MQTT"""
        topic = f"mill/{gateway_id}/config/certificate"
        payload = {
            "cert_pem": cert.pem,
            "expires_at": cert.not_valid_after.isoformat()
        }

        # Publish to MQTT
        await self.mqtt_client.publish(topic, str(payload), qos=2)

# Schedule rotation check (run daily)
async def schedule_cert_rotation():
    service = CertificateRotationService(db, ca_client)

    while True:
        await service.check_and_rotate()
        await asyncio.sleep(86400)  # 24 hours
```

## 6. Audit Logging

### 6.1 Audit Log Schema

```sql
-- Immutable audit log table
CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,
    ts TIMESTAMPTZ DEFAULT NOW() NOT NULL,

    -- Actor (who did it)
    actor_id UUID,
    actor_type VARCHAR(20) NOT NULL,  -- operator, supervisor, system, gateway
    actor_name VARCHAR(200),

    -- Action (what was done)
    action VARCHAR(100) NOT NULL,  -- sample.confirm, lot.close, alert.ack
    entity VARCHAR(50) NOT NULL,   -- sample, lot, alert, machine
    entity_id UUID NOT NULL,

    -- Context
    ip_address INET,
    user_agent TEXT,
    gateway_id VARCHAR(100),

    -- State change
    before JSONB,
    after JSONB,

    -- Metadata
    session_id VARCHAR(100),
    request_id VARCHAR(100)
);

-- Index for fast queries
CREATE INDEX idx_audit_logs_ts ON audit_logs(ts DESC);
CREATE INDEX idx_audit_logs_actor ON audit_logs(actor_id, ts);
CREATE INDEX idx_audit_logs_entity ON audit_logs(entity, entity_id, ts);
CREATE INDEX idx_audit_logs_action ON audit_logs(action, ts);

-- WORM (Write Once Read Many) storage for compliance
-- In production, use S3 Glacier or similar
ALTER TABLE audit_logs SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'entity',
    timescaledb.compress_orderby = 'ts DESC'
);

-- Retention: 10 years
SELECT add_retention_policy('audit_logs', INTERVAL '10 years');
```

### 6.2 Audit Log Middleware

```python
# backend/api-gateway/app/middleware/audit.py

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
import json
import uuid

class AuditMiddleware(BaseHTTPMiddleware):
    """Log all API requests to audit_logs"""

    async def dispatch(self, request: Request, call_next):
        # Generate request ID
        request_id = str(uuid.uuid4())

        # Extract user info
        user = getattr(request.state, "user", None)
        actor_id = user.get("user_id") if user else None
        actor_type = user.get("role", "anonymous") if user else "anonymous"

        # Read request body
        body = await request.body()
        body_dict = json.loads(body) if body else {}

        # Call endpoint
        response = await call_next(request)

        # Log audit event
        audit_entry = {
            "ts": datetime.utcnow().isoformat(),
            "actor_id": actor_id,
            "actor_type": actor_type,
            "action": f"{request.method.lower()}.{request.url.path}",
            "entity": self._extract_entity(request.url.path),
            "entity_id": body_dict.get("id") or body_dict.get("lot_id") or body_dict.get("sample_id"),
            "ip_address": request.client.host,
            "user_agent": request.headers.get("user-agent"),
            "before": None,
            "after": body_dict,
            "session_id": request.headers.get("x-session-id"),
            "request_id": request_id
        }

        # Insert into database (async, don't wait)
        asyncio.create_task(self._log_audit(audit_entry))

        return response

    def _extract_entity(self, path: str) -> str:
        """Extract entity type from URL path"""
        if "/samples" in path:
            return "sample"
        elif "/lots" in path:
            return "lot"
        elif "/alerts" in path:
            return "alert"
        elif "/machines" in path:
            return "machine"
        else:
            return "unknown"

    async def _log_audit(self, entry: dict):
        """Insert audit log into database"""
        # Use separate connection to avoid affecting main transaction
        async with get_audit_db() as db:
            await db.execute(
                "INSERT INTO audit_logs (ts, actor_id, actor_type, action, entity, entity_id, ip_address, user_agent, after, request_id) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
                entry["ts"], entry["actor_id"], entry["actor_type"], entry["action"],
                entry["entity"], entry["entity_id"], entry["ip_address"],
                entry["user_agent"], json.dumps(entry["after"]), entry["request_id"]
            )
```

## 7. Backup & Disaster Recovery

### 7.1 Backup Strategy

```yaml
# backup-strategy.yaml

backups:
  # Continuous backup (WAL archiving)
  continuous:
    type: "WAL-G"
    frequency: "Real-time"
    retention: "7 days"
    destination: "s3://backups/wal-archive/"
    encryption: "AES-256"

  # Database full backup
  database:
    postgres:
      frequency: "Daily at 2 AM"
      retention: "30 days"
      destination: "s3://backups/postgres/"
      format: "Custom (pg_dump)"
      compression: "gzip -9"
      encryption: "AES-256"

    timescaledb:
      frequency: "Daily at 2 AM"
      retention: "30 days hot, 7 years cold"
      destination:
        hot: "s3://backups/timescaledb/"
        cold: "s3://backups/timescaledb-cold/"
      format: "Parquet (for cold storage)"

  # Configuration backup
  configuration:
    frequency: "On change"
    retention: "1 year"
    destination: "s3://backups/config/"
    includes:
      - "Keycloak realms"
      - "EMQX configuration"
      - "Docker compose files"
      - "Kubernetes manifests"
      - "TLS certificates"

  # Edge gateway backup
  edge_gateways:
    frequency: "Weekly"
    retention: "3 months"
    destination: "s3://backups/edge-gateways/"
    includes:
      - "Local SQLite database"
      - "Configuration files"
      - "Certificates"

# Recovery Time Objectives (RTO)
rto:
  single_gateway: "5 minutes"
  mqtt_broker: "15 minutes"
  database: "4 hours"
  full_system: "24 hours"

# Recovery Point Objectives (RPO)
rpo:
  continuous: "< 5 minutes"
  database: "< 1 hour"
  configuration: "< 24 hours"
```

### 7.2 Disaster Recovery Plan

```python
# scripts/disaster_recovery.py

class DisasterRecovery:
    """Disaster recovery orchestration"""

    def __init__(self, config: dict):
        self.config = config
        self.backup_s3 = config["backup_s3_bucket"]
        self.dr_site = config["dr_site_url"]

    async def restore_database(self, target_time: datetime = None):
        """
        Restore database to specific point in time
        """
        print(f"Starting database recovery to {target_time}")

        # 1. Stop application services
        await self.stop_services()

        # 2. Download latest base backup
        base_backup = await self.download_latest_backup("postgres")

        # 3. Restore base backup
        await self.restore_pg_dump(base_backup)

        # 4. Replay WAL files to target time
        if target_time:
            await self.replay_wal_files(target_time)

        # 5. Verify data integrity
        await self.verify_database()

        # 6. Restart services
        await self.start_services()

        print("Database recovery completed")

    async def failover_to_dr_site(self):
        """
        Failover to disaster recovery site
        """
        print("Initiating failover to DR site")

        # 1. Promote DR database to primary
        await self.promote_dr_database()

        # 2. Update DNS to point to DR site
        await self.update_dns("api.mill-quality.example.com", self.dr_site)

        # 3. Notify users
        await self.notify_failover()

        # 4. Start services at DR site
        await self.start_dr_services()

        print("Failover completed")

    async def restore_gateway(self, gateway_id: str):
        """
        Restore single edge gateway
        """
        print(f"Restoring gateway {gateway_id}")

        # 1. Download gateway backup
        backup = await self.download_gateway_backup(gateway_id)

        # 2. Flash OS to SD card/eMMC
        await self.flash_os()

        # 3. Restore configuration
        await self.restore_config(backup["config"])

        # 4. Restore certificates
        await self.restore_certificates(backup["certs"])

        # 5. Restore local database
        await self.restore_sqlite(backup["sqlite"])

        # 6. Start services
        await self.start_gateway_services()

        print(f"Gateway {gateway_id} restored")
```

## 8. Security Monitoring

### 8.1 Intrusion Detection

```python
# security/intrusion_detection.py

from collections import defaultdict
from datetime import datetime, timedelta
import numpy as np

class IntrusionDetector:
    """Detect suspicious activity patterns"""

    def __init__(self, db):
        self.db = db
        self.failed_login_threshold = 5
        self.failed_login_window = timedelta(minutes=5)

    async def check_failed_logins(self, identifier: str) -> dict:
        """
        Check for brute force attacks
        """
        # Count failed logins in last 5 minutes
        since = datetime.utcnow() - self.failed_login_window

        failed_count = await self.db.audit_logs.count_documents({
            "action": "auth.failed",
            "actor_id": identifier,
            "ts": {"$gte": since}
        })

        if failed_count >= self.failed_login_threshold:
            # Alert security team
            await self.create_alert({
                "type": "brute_force_attempt",
                "identifier": identifier,
                "failed_count": failed_count,
                "severity": "CRITICAL"
            })

            # Temporarily block (in Redis)
            await self.block_identifier(identifier, duration_minutes=15)

            return {
                "blocked": True,
                "reason": "Too many failed login attempts",
                "retry_after": 15
            }

        return {"blocked": False}

    async def detect_anomalous_access(self, user_id: str):
        """
        Detect unusual access patterns
        """
        # Get user's typical access pattern
        typical_hours = await self.get_typical_access_hours(user_id)
        typical_machines = await self.get_typical_machines(user_id)

        # Get current access
        current_access = await self.get_current_access(user_id)

        # Check if access is outside normal hours
        current_hour = datetime.utcnow().hour
        if current_hour not in typical_hours:
            await self.create_alert({
                "type": "unusual_access_time",
                "user_id": user_id,
                "current_hour": current_hour,
                "typical_hours": typical_hours
            })

        # Check if accessing unusual machines
        if current_access["machine_id"] not in typical_machines:
            await self.create_alert({
                "type": "unusual_machine_access",
                "user_id": user_id,
                "machine_id": current_access["machine_id"]
            })

    async def detect_data_exfiltration(self, user_id: str):
        """
        Detect potential data exfiltration
        """
        # Check for bulk exports
        recent_exports = await self.db.audit_logs.count_documents({
            "actor_id": user_id,
            "action": {"$regex": "export.*"},
            "ts": {"$gte": datetime.utcnow() - timedelta(hours=1)}
        })

        if recent_exports > 10:  # More than 10 exports in 1 hour
            await self.create_alert({
                "type": "bulk_export",
                "user_id": user_id,
                "export_count": recent_exports,
                "severity": "WARN"
            })
```

## 9. Compliance

### 9.1 Regulatory Compliance

| Regulation | Applicability | Implementation |
|------------|---------------|-----------------|
| **ISO 27001** | Information security | Access control, encryption, audit logs |
| **GDPR** | EU operators (if applicable) | Data privacy, right to erasure |
| **IT Act 2000 (India)** | Indian operations | Data localization, audit requirements |
| **Industry 4.0 Security** | OT/IT convergence | Network segmentation, device auth |
| **SOC 2** | Customer trust | Security controls, monitoring |

### 9.2 Compliance Checklist

```yaml
# compliance/checklist.yaml

iso_27001:
  - control: "A.9 - Access Control"
    implementation: "RBAC + JWT + mTLS"
    status: "Implemented"

  - control: "A.10 - Cryptography"
    implementation: "TLS 1.3, AES-256, pgcrypto"
    status: "Implemented"

  - control: "A.12 - Operations Security"
    implementation: "Audit logs, monitoring, backup"
    status: "Implemented"

  - control: "A.14 - System Acquisition"
    implementation: "Security requirements in specs"
    status: "In Progress"

data_protection:
  - requirement: "Encryption at rest"
    implementation: "PostgreSQL TDE, S3 SSE"
    status: "Implemented"

  - requirement: "Encryption in transit"
    implementation: "TLS 1.3 everywhere"
    status: "Implemented"

  - requirement: "Access logging"
    implementation: "Immutable audit_logs table"
    status: "Implemented"

  - requirement: "Data retention"
    implementation: "Automated retention policies"
    status: "Implemented"

audit_requirements:
  - requirement: "Immutable logs"
    implementation: "Append-only audit_logs, WORM storage"
    status: "Implemented"

  - requirement: "Log retention"
    implementation: "10 years for audit logs"
    status: "Implemented"

  - requirement: "Log integrity"
    implementation: "Hash chaining, digital signatures"
    status: "Planned"
```

## 10. Security Testing

### 10.1 Penetration Testing Checklist

```markdown
# Penetration Testing Checklist

## Network Security
- [ ] Firewall rules verified (no open ports except required)
- [ ] Network segmentation tested (cannot reach Level 3 from Level 1)
- [ ] VLAN hopping attempted
- [ ] Man-in-the-middle attack on MQTT (should fail due to mTLS)

## Application Security
- [ ] SQL injection tested on all endpoints
- [ ] XSS tested on dashboards
- [ ] CSRF tokens validated
- [ ] JWT token tampering attempted (should fail signature check)
- [ ] Rate limiting tested (should block after threshold)
- [ ] Input validation tested (fuzzing)

## Authentication
- [ ] Brute force attack on RFID login (should block after 5 attempts)
- [ ] JWT token expiration tested
- [ ] Privilege escalation attempted (operator → admin)
- [ ] Session fixation tested

## Authorization
- [ ] Horizontal privilege escalation (operator A accessing operator B's data)
- [ ] Vertical privilege escalation (operator accessing admin functions)
- [ ] Resource-level access control tested

## Data Protection
- [ ] Sensitive data encrypted in database
- [ ] TLS 1.3 enforced (TLS 1.2 rejected)
- [ ] Certificate validation tested
- [ ] Backup encryption verified

## IoT/Edge Security
- [ ] Gateway certificate spoofing attempted
- [ ] Firmware tampering detected
- [ ] Physical access to gateway (USB, SD card)
- [ ] Scale data injection attempted

## API Security
- [ ] API key leakage tested
- [ ] Endpoint enumeration
- [ ] Mass assignment vulnerability
- [ ] Insecure direct object references (IDOR)
```

### 10.2 Security Scanning

```bash
#!/bin/bash
# scripts/security-scan.sh

echo "Running security scans..."

# 1. Dependency vulnerability scan
echo "Scanning Python dependencies..."
pip install safety
safety check -r requirements.txt

# 2. Container image scan
echo "Scanning Docker images..."
docker scan quality-platform/api-gateway:latest
trivy image quality-platform/api-gateway:latest

# 3. SAST (Static Application Security Testing)
echo "Running SAST..."
bandit -r backend/ -f json -o security-report.json

# 4. Secret scanning
echo "Scanning for secrets..."
gitleaks detect --source . --report-path secrets-report.json

# 5. Network scan
echo "Scanning open ports..."
nmap -sT -p- 192.168.20.0/24

# 6. SSL/TLS scan
echo "Testing SSL configuration..."
testssl.sh api.mill-quality.example.com

echo "Security scan complete. Review reports."
```

## 11. Incident Response

### 11.1 Incident Response Plan

```yaml
# security/incident-response.yaml

incident_levels:
  - level: 1
    severity: LOW
    description: "Minor security event"
    examples:
      - "Single failed login attempt"
      - "Minor configuration issue"
    response_time: "24 hours"
    team: "IT Admin"

  - level: 2
    severity: MEDIUM
    description: "Security incident"
    examples:
      - "Multiple failed logins"
      - "Unauthorized access attempt"
      - "Malware detected"
    response_time: "4 hours"
    team: "IT Admin + Security Officer"

  - level: 3
    severity: HIGH
    description: "Major security breach"
    examples:
      - "Data exfiltration"
      - "System compromise"
      - "Ransomware attack"
    response_time: "1 hour"
    team: "Full incident response team"

  - level: 4
    severity: CRITICAL
    description: "Catastrophic breach"
    examples:
      - "Complete system compromise"
      - "Mass data theft"
      - "OT system sabotage"
    response_time: "15 minutes"
    team: "Executive + Legal + Law enforcement"

response_procedures:
  1:
    action: "Identify"
    steps:
      - "Determine scope of breach"
      - "Identify affected systems"
      - "Preserve evidence"

  2:
    action: "Contain"
    steps:
      - "Isolate affected systems"
      - "Block suspicious IPs/accounts"
      - "Revoke compromised credentials"

  3:
    action: "Eradicate"
    steps:
      - "Remove malware/backdoors"
      - "Patch vulnerabilities"
      - "Rotate all credentials"

  4:
    action: "Recover"
    steps:
      - "Restore from clean backups"
      - "Verify system integrity"
      - "Monitor for re-infection"

  5:
    action: "Lessons Learned"
    steps:
      - "Document incident"
      - "Update security controls"
      - "Train staff"
```

## 12. Security Best Practices

### 12.1 Secure Coding Guidelines

```python
# security/secure_coding_examples.py

# ✅ GOOD: Parameterized queries (prevent SQL injection)
async def get_operator(db, operator_id: str):
    query = "SELECT * FROM operators WHERE id = $1"
    result = await db.fetch(query, operator_id)
    return result

# ❌ BAD: String concatenation (SQL injection vulnerability)
async def get_operator_bad(db, operator_id: str):
    query = f"SELECT * FROM operators WHERE id = '{operator_id}'"
    result = await db.fetch(query)
    return result

# ✅ GOOD: Input validation
from pydantic import BaseModel, validator

class SampleInput(BaseModel):
    weight_g: float

    @validator('weight_g')
    def validate_weight(cls, v):
        if v < 0 or v > 10000:
            raise ValueError('Weight out of range')
        return v

# ❌ BAD: No validation
class SampleInputBad(BaseModel):
    weight_g: float

# ✅ GOOD: Secure password hashing
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

hashed_password = pwd_context.hash("password123")
is_valid = pwd_context.verify("password123", hashed_password)

# ❌ BAD: Plain text or weak hashing
import hashlib
hashed_password = hashlib.md5("password123".encode()).hexdigest()  # NEVER DO THIS

# ✅ GOOD: Secure random token
import secrets

token = secrets.token_urlsafe(32)  # Cryptographically secure

# ❌ BAD: Insecure random
import random
token = random.randint(100000, 999999)  # Predictable!
```

### 12.2 Security Headers

```python
# backend/api-gateway/app/middleware/security_headers.py

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to all responses"""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)

        # Prevent MIME type sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"

        # Prevent clickjacking
        response.headers["X-Frame-Options"] = "DENY"

        # XSS protection
        response.headers["X-XSS-Protection"] = "1; mode=block"

        # HSTS (force HTTPS)
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        # Content Security Policy
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'"

        # Referrer Policy
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Permissions Policy
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

        return response
```

## 13. Security Audit Checklist

```markdown
# Monthly Security Audit Checklist

## Access Control
- [ ] Review all user accounts (remove inactive)
- [ ] Verify role assignments
- [ ] Check for privilege escalation
- [ ] Audit admin account usage

## Certificates
- [ ] Check certificate expiry dates
- [ ] Verify certificate revocation list
- [ ] Review certificate permissions
- [ ] Test certificate rotation

## Logs & Monitoring
- [ ] Review audit logs for anomalies
- [ ] Check failed login attempts
- [ ] Verify alert responsiveness
- [ ] Review access patterns

## Backups
- [ ] Test backup restoration
- [ ] Verify backup encryption
- [ ] Check backup retention
- [ ] Validate backup integrity

## Network
- [ ] Review firewall rules
- [ ] Check for unauthorized devices
- [ ] Test network segmentation
- [ ] Scan for open ports

## Applications
- [ ] Update dependencies
- [ ] Review security advisories
- [ ] Test authentication flows
- [ ] Validate input sanitization

## Compliance
- [ ] Review regulatory requirements
- [ ] Update documentation
- [ ] Conduct training
- [ ] Prepare audit reports