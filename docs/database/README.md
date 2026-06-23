# Database Schema
## Spinning Mill Quality Monitoring Platform

## 1. Entity Relationship Diagram

```
┌─────────────┐
│    mills    │ (1)
└──────┬──────┘
       │ 1
       │
┌──────▼──────────────────────────────────────────────────────────┐
│  departments  (many)                                             │
│  - code: CARD, BD, FD, SIMPLEX                                   │
│  - nominal_g, cv_limit, g_lo, g_hi                               │
└──────┬──────────────────────────────────────────────────────────┘
       │ 1
       │
┌──────▼──────────────────────────────────────────────────────────┐
│  machines  (many)                                                │
│  - code, serial, scale_brand, scale_model, gateway_id            │
└──────┬──────────────────────────────────────────────────────────┘
       │ 1
       │
       ├──────────────────────────────────────────┐
       │                                          │
       │ 1                                        │ 1
       │                                          │
┌──────▼──────────────┐              ┌─────────────▼──────────────┐
│      lots           │              │      operators              │
│  - code, status     │              │  - code, name, rfid         │
│  - opened_at, closed│              └─────────────────────────────┘
│  - nominal_g        │
└──────┬──────────────┘
       │ 1
       │
       │ many
       │
┌──────▼──────────────────────────────────────────────────────────┐
│  samples  (time-series, hypertable)                              │
│  - weight_g, ts, stable_ms                                       │
│  - shift, source, retake_of                                      │
└──────┬──────────────────────────────────────────────────────────┘
       │ 1
       │
       │ 1
       │
┌──────▼──────────────────────────────────────────────────────────┐
│  quality_results  (1 per lot)                                    │
│  - mean_g, sd_g, cv_pct, g_pct, verdict                         │
└──────────────────────────────────────────────────────────────────┘

┌─────────────┐
│ cotton_mixes│ (optional - for AI/ML)
│  - code, name, origin
│  - micronaire, strength, staple_length
└─────────────┘

┌─────────────┐
│   shifts    │
│  - code (A/B/C)
│  - starts, ends
└─────────────┘

┌─────────────┐
│   alerts    │ (many per machine/lot)
│  - severity, code, payload
│  - ack_by, ack_at
└─────────────┘

┌──────────────────────────────────────────────────────────────────┐
│  audit_logs  (append-only, all tables reference)                 │
│  - actor, action, entity, entity_id                              │
│  - before, after (JSONB)                                         │
└──────────────────────────────────────────────────────────────────┘
```

## 2. Complete Database Schema (PostgreSQL + TimescaleDB)

### 2.1 Master Data Tables

```sql
-- Enable extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "timescaledb";

-- ============================================
-- MILLS
-- ============================================
CREATE TABLE mills (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(20) UNIQUE NOT NULL,
    name VARCHAR(200) NOT NULL,
    timezone VARCHAR(50) DEFAULT 'Asia/Kolkata',
    location VARCHAR(200),
    spindle_count INT,
    status VARCHAR(20) DEFAULT 'active',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_mills_code ON mills(code);
CREATE INDEX idx_mills_status ON mills(status);

-- ============================================
-- DEPARTMENTS
-- ============================================
CREATE TABLE departments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    mill_id UUID NOT NULL REFERENCES mills(id) ON DELETE CASCADE,
    code VARCHAR(10) UNIQUE NOT NULL,  -- CARD, BD, FD, SIMPLEX
    name VARCHAR(100) NOT NULL,
    nominal_g NUMERIC(6,3) NOT NULL,   -- Nominal sliver weight (grams)
    cv_limit NUMERIC(5,2) NOT NULL,    -- Max allowed CV%
    g_lo NUMERIC(5,2) NOT NULL,        -- Min G% (e.g., 99.0)
    g_hi NUMERIC(5,2) NOT NULL,        -- Max G% (e.g., 101.0)
    sample_count_per_lot INT DEFAULT 10,
    machine_count INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_departments_mill ON departments(mill_id);
CREATE INDEX idx_departments_code ON departments(code);

-- ============================================
-- MACHINES
-- ============================================
CREATE TABLE machines (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    dept_id UUID NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    code VARCHAR(50) UNIQUE NOT NULL,   -- e.g., CARD-07
    serial_number VARCHAR(100),
    scale_brand VARCHAR(50),            -- Mettler, Sartorius, Essae, Avery
    scale_model VARCHAR(100),
    scale_serial VARCHAR(100),
    gateway_id VARCHAR(100),            -- Edge gateway identifier
    installation_date DATE,
    last_maintenance DATE,
    status VARCHAR(20) DEFAULT 'active', -- active, maintenance, offline
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_machines_dept ON machines(dept_id);
CREATE INDEX idx_machines_code ON machines(code);
CREATE INDEX idx_machines_status ON machines(status);
CREATE INDEX idx_machines_gateway ON machines(gateway_id);

-- ============================================
-- OPERATORS
-- ============================================
CREATE TABLE operators (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    mill_id UUID NOT NULL REFERENCES mills(id) ON DELETE CASCADE,
    code VARCHAR(50) UNIQUE NOT NULL,   -- OP-2391
    name VARCHAR(200) NOT NULL,
    rfid_hash VARCHAR(255),             -- Hashed RFID for security
    department_ids UUID[],              -- Can work in multiple depts
    shift_preference CHAR(1),           -- A, B, C, or NULL
    status VARCHAR(20) DEFAULT 'active',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_operators_mill ON operators(mill_id);
CREATE INDEX idx_operators_code ON operators(code);
CREATE INDEX idx_operators_rfid ON operators(rfid_hash);

-- ============================================
-- SHIFTS
-- ============================================
CREATE TABLE shifts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    mill_id UUID NOT NULL REFERENCES mills(id) ON DELETE CASCADE,
    code CHAR(1) NOT NULL,              -- A, B, C
    name VARCHAR(50) NOT NULL,          -- Morning, Evening, Night
    starts TIME NOT NULL,
    ends TIME NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(mill_id, code)
);

CREATE INDEX idx_shifts_mill ON shifts(mill_id);

-- ============================================
-- COTTON MIXES (for AI/ML correlation)
-- ============================================
CREATE TABLE cotton_mixes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    mill_id UUID NOT NULL REFERENCES mills(id) ON DELETE CASCADE,
    code VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(200) NOT NULL,
    origin VARCHAR(100),
    varieties TEXT[],                    -- Array of cotton varieties
    micronaire_avg NUMERIC(4,2),
    strength_avg NUMERIC(5,2),
    staple_length_avg NUMERIC(4,1),
    rd_plus NUMERIC(4,2),               -- Reflectance + yellowness
    trash_level VARCHAR(20),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_cotton_mixes_mill ON cotton_mixes(mill_id);

-- ============================================
-- LOTS
-- ============================================
CREATE TABLE lots (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    mill_id UUID NOT NULL REFERENCES mills(id) ON DELETE CASCADE,
    dept_id UUID NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    machine_id UUID NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    cotton_mix_id UUID REFERENCES cotton_mixes(id),
    code VARCHAR(100) UNIQUE NOT NULL,  -- e.g., C-2026-0622-014
    operator_id UUID REFERENCES operators(id),
    shift CHAR(1) NOT NULL,
    nominal_g NUMERIC(6,3) NOT NULL,
    sample_count_target INT NOT NULL,
    sample_count_actual INT DEFAULT 0,
    status VARCHAR(20) DEFAULT 'open',  -- open, closed, cancelled
    opened_at TIMESTAMPTZ DEFAULT NOW(),
    closed_at TIMESTAMPTZ,
    closed_by UUID REFERENCES operators(id),
    notes TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_lots_mill ON lots(mill_id);
CREATE INDEX idx_lots_dept ON lots(dept_id);
CREATE INDEX idx_lots_machine ON lots(machine_id);
CREATE INDEX idx_lots_status ON lots(status);
CREATE INDEX idx_lots_opened_at ON lots(opened_at);
CREATE INDEX idx_lots_code ON lots(code);

-- ============================================
-- SAMPLES (Time-series hypertable)
-- ============================================
CREATE TABLE samples (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    lot_id UUID NOT NULL REFERENCES lots(id) ON DELETE CASCADE,
    machine_id UUID NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    operator_id UUID NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
    shift CHAR(1) NOT NULL,
    weight_g NUMERIC(8,3) NOT NULL,
    ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    stable_ms INT,                      -- How long stable before capture
    scale_serial VARCHAR(100),
    gateway_id VARCHAR(100),
    retake_of UUID REFERENCES samples(id),  -- If this is a retake
    source VARCHAR(20) DEFAULT 'auto',  -- auto, manual, import
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Convert to TimescaleDB hypertable
SELECT create_hypertable('samples', 'ts', chunk_time_interval => INTERVAL '1 day');

-- Create continuous aggregate for hourly stats
CREATE MATERIALIZED VIEW samples_hourly
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', ts) AS bucket,
    machine_id,
    COUNT(*) as sample_count,
    AVG(weight_g) as mean_weight,
    STDDEV(weight_g) as stddev_weight,
    MIN(weight_g) as min_weight,
    MAX(weight_g) as max_weight
FROM samples
GROUP BY 1, 2;

-- Create continuous aggregate for daily stats
CREATE MATERIALIZED VIEW samples_daily
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 day', ts) AS bucket,
    machine_id,
    COUNT(*) as sample_count,
    AVG(weight_g) as mean_weight,
    STDDEV(weight_g) as stddev_weight,
    MIN(weight_g) as min_weight,
    MAX(weight_g) as max_weight
FROM samples
GROUP BY 1, 2;

-- Indexes for samples
CREATE INDEX idx_samples_lot ON samples(lot_id);
CREATE INDEX idx_samples_machine ON samples(machine_id);
CREATE INDEX idx_samples_operator ON samples(operator_id);
CREATE INDEX idx_samples_ts ON samples(ts DESC);
CREATE INDEX idx_samples_shift ON samples(shift);

-- ============================================
-- QUALITY RESULTS (1 per lot)
-- ============================================
CREATE TABLE quality_results (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    lot_id UUID UNIQUE NOT NULL REFERENCES lots(id) ON DELETE CASCADE,
    machine_id UUID NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    n INT NOT NULL,                     -- Sample count
    mean_g NUMERIC(8,3) NOT NULL,       -- Mean weight (grams)
    sd_g NUMERIC(8,3) NOT NULL,         -- Standard deviation
    cv_pct NUMERIC(6,3) NOT NULL,       -- Coefficient of variation %
    g_pct NUMERIC(6,3) NOT NULL,        -- Grade % vs nominal
    u_pct NUMERIC(6,3),                 -- Irregularity % (if n >= 30)
    verdict VARCHAR(10) NOT NULL,       -- PASS, FAIL, WARNING
    computed_at TIMESTAMPTZ DEFAULT NOW(),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_quality_results_lot ON quality_results(lot_id);
CREATE INDEX idx_quality_results_machine ON quality_results(machine_id);
CREATE INDEX idx_quality_results_verdict ON quality_results(verdict);
CREATE INDEX idx_quality_results_computed ON quality_results(computed_at);

-- ============================================
-- ALERTS
-- ============================================
CREATE TABLE alerts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    mill_id UUID NOT NULL REFERENCES mills(id) ON DELETE CASCADE,
    machine_id UUID REFERENCES machines(id) ON DELETE CASCADE,
    lot_id UUID REFERENCES lots(id) ON DELETE CASCADE,
    severity VARCHAR(20) NOT NULL,      -- INFO, WARN, CRITICAL
    code VARCHAR(50) NOT NULL,          -- CV_HIGH, G_DRIFT, SCALE_OFFLINE
    title VARCHAR(200) NOT NULL,
    description TEXT,
    payload JSONB,                      -- Full context
    status VARCHAR(20) DEFAULT 'open',  -- open, ack, resolved
    ack_by UUID REFERENCES operators(id),
    ack_at TIMESTAMPTZ,
    resolved_at TIMESTAMPTZ,
    escalation_level INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_alerts_mill ON alerts(mill_id);
CREATE INDEX idx_alerts_machine ON alerts(machine_id);
CREATE INDEX idx_alerts_status ON alerts(status);
CREATE INDEX idx_alerts_severity ON alerts(severity);
CREATE INDEX idx_alerts_created ON alerts(created_at DESC);
CREATE INDEX idx_alerts_code ON alerts(code);

-- ============================================
-- AUDIT LOGS (Append-only, WORM)
-- ============================================
CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,
    ts TIMESTAMPTZ DEFAULT NOW(),
    actor UUID,                         -- User or system ID
    actor_type VARCHAR(20),             -- operator, supervisor, system
    action VARCHAR(100) NOT NULL,       -- sample.confirm, lot.close, alert.ack
    entity VARCHAR(50) NOT NULL,        -- sample, lot, alert, machine
    entity_id UUID NOT NULL,
    before JSONB,                       -- State before change
    after JSONB,                        -- State after change
    ip_address INET,
    user_agent TEXT
);

CREATE INDEX idx_audit_logs_ts ON audit_logs(ts DESC);
CREATE INDEX idx_audit_logs_entity ON audit_logs(entity, entity_id);
CREATE INDEX idx_audit_logs_actor ON audit_logs(actor);

-- ============================================
-- GATEWAY STATUS (Heartbeat tracking)
-- ============================================
CREATE TABLE gateway_status (
    gateway_id VARCHAR(100) PRIMARY KEY,
    mill_id UUID NOT NULL REFERENCES mills(id) ON DELETE CASCADE,
    machine_id UUID REFERENCES machines(id) ON DELETE CASCADE,
    last_seen TIMESTAMPTZ DEFAULT NOW(),
    ip_address INET,
    version VARCHAR(50),
    status VARCHAR(20) DEFAULT 'online',
    samples_sent INT DEFAULT 0,
    samples_failed INT DEFAULT 0,
    uptime_seconds INT DEFAULT 0
);

CREATE INDEX idx_gateway_status_mill ON gateway_status(mill_id);
CREATE INDEX idx_gateway_status_last_seen ON gateway_status(last_seen);

-- ============================================
-- NOTIFICATION LOG
-- ============================================
CREATE TABLE notification_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    alert_id UUID NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    channel VARCHAR(20) NOT NULL,       -- push, sms, email, siren
    recipient VARCHAR(200),
    status VARCHAR(20) NOT NULL,        -- sent, delivered, failed
    sent_at TIMESTAMPTZ DEFAULT NOW(),
    delivered_at TIMESTAMPTZ,
    error_message TEXT,
    metadata JSONB
);

CREATE INDEX idx_notification_logs_alert ON notification_logs(alert_id);
CREATE INDEX idx_notification_logs_sent ON notification_logs(sent_at DESC);
```

### 2.2 Database Functions & Triggers

```sql
-- ============================================
-- AUTO-UPDATE TIMESTAMPS
-- ============================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply to relevant tables
CREATE TRIGGER update_mills_updated_at BEFORE UPDATE ON mills
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_departments_updated_at BEFORE UPDATE ON departments
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_machines_updated_at BEFORE UPDATE ON machines
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_lots_updated_at BEFORE UPDATE ON lots
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_alerts_updated_at BEFORE UPDATE ON alerts
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ============================================
-- AUTO-CALCULATE QUALITY RESULTS ON LOT CLOSE
-- ============================================
CREATE OR REPLACE FUNCTION calculate_quality_results()
RETURNS TRIGGER AS $$
DECLARE
    stats RECORD;
    nominal_g NUMERIC;
    cv_limit NUMERIC;
    g_lo NUMERIC;
    g_hi NUMERIC;
BEGIN
    -- Only calculate when lot is closed
    IF NEW.status = 'closed' AND OLD.status != 'closed' THEN
        -- Get department limits
        SELECT d.nominal_g, d.cv_limit, d.g_lo, d.g_hi
        INTO nominal_g, cv_limit, g_lo, g_hi
        FROM departments d
        WHERE d.id = NEW.dept_id;

        -- Calculate statistics
        SELECT
            COUNT(*) as n,
            AVG(weight_g) as mean_g,
            STDDEV(weight_g) as sd_g,
            (STDDEV(weight_g) / AVG(weight_g)) * 100 as cv_pct,
            (AVG(weight_g) / nominal_g) * 100 as g_pct
        INTO stats
        FROM samples
        WHERE lot_id = NEW.id;

        -- Determine verdict
        IF stats.cv_pct <= cv_limit AND
           (AVG(weight_g) / nominal_g) * 100 BETWEEN g_lo AND g_hi THEN
            stats.verdict := 'PASS';
        ELSIF stats.cv_pct > cv_limit * 1.5 OR
              (AVG(weight_g) / nominal_g) * 100 NOT BETWEEN g_lo AND g_hi THEN
            stats.verdict := 'FAIL';
        ELSE
            stats.verdict := 'WARNING';
        END IF;

        -- Insert or update quality_results
        INSERT INTO quality_results (
            lot_id, machine_id, n, mean_g, sd_g, cv_pct, g_pct, verdict
        ) VALUES (
            NEW.id,
            NEW.machine_id,
            stats.n,
            stats.mean_g,
            stats.sd_g,
            stats.cv_pct,
            stats.g_pct,
            stats.verdict
        )
        ON CONFLICT (lot_id) DO UPDATE SET
            n = EXCLUDED.n,
            mean_g = EXCLUDED.mean_g,
            sd_g = EXCLUDED.sd_g,
            cv_pct = EXCLUDED.cv_pct,
            g_pct = EXCLUDED.g_pct,
            verdict = EXCLUDED.verdict,
            computed_at = NOW();
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER calculate_quality_on_close
    BEFORE UPDATE OF status ON lots
    FOR EACH ROW
    WHEN (NEW.status = 'closed')
    EXECUTE FUNCTION calculate_quality_results();

-- ============================================
-- AUDIT TRIGGER (Generic)
-- ============================================
CREATE OR REPLACE FUNCTION audit_trigger()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO audit_logs (actor, action, entity, entity_id, after)
        VALUES (
            current_setting('app.current_user_id', true)::UUID,
            TG_OP || '.' || TG_TABLE_NAME,
            TG_TABLE_NAME,
            NEW.id,
            to_jsonb(NEW)
        );
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        INSERT INTO audit_logs (actor, action, entity, entity_id, before, after)
        VALUES (
            current_setting('app.current_user_id', true)::UUID,
            TG_OP || '.' || TG_TABLE_NAME,
            TG_TABLE_NAME,
            NEW.id,
            to_jsonb(OLD),
            to_jsonb(NEW)
        );
        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        INSERT INTO audit_logs (actor, action, entity, entity_id, before)
        VALUES (
            current_setting('app.current_user_id', true)::UUID,
            TG_OP || '.' || TG_TABLE_NAME,
            TG_TABLE_NAME,
            OLD.id,
            to_jsonb(OLD)
        );
        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

-- Apply audit trigger to critical tables
CREATE TRIGGER audit_samples AFTER INSERT OR UPDATE OR DELETE ON samples
    FOR EACH ROW EXECUTE FUNCTION audit_trigger();

CREATE TRIGGER audit_lots AFTER INSERT OR UPDATE OR DELETE ON lots
    FOR EACH ROW EXECUTE FUNCTION audit_trigger();

CREATE TRIGGER audit_alerts AFTER INSERT OR UPDATE OR DELETE ON alerts
    FOR EACH ROW EXECUTE FUNCTION audit_trigger();

-- ============================================
-- CLEANUP OLD DATA (Retention policy)
-- ============================================
CREATE OR REPLACE FUNCTION cleanup_old_samples()
RETURNS void AS $$
BEGIN
    -- Delete samples older than 90 days from hot storage
    -- (They will be in warm/cold storage)
    DELETE FROM samples
    WHERE ts < NOW() - INTERVAL '90 days';
END;
$$ LANGUAGE plpgsql;

-- Schedule cleanup (requires pg_cron extension)
-- SELECT cron.schedule('cleanup-old-samples', '0 2 * * *', 'SELECT cleanup_old_samples();');
```

### 2.3 Sample Queries

```sql
-- ============================================
-- Get current lot status with quality
-- ============================================
SELECT
    l.code as lot_code,
    m.code as machine_code,
    d.code as dept_code,
    l.sample_count_actual,
    l.sample_count_target,
    qr.mean_g,
    qr.cv_pct,
    qr.g_pct,
    qr.verdict,
    l.status
FROM lots l
JOIN machines m ON l.machine_id = m.id
JOIN departments d ON l.dept_id = d.id
LEFT JOIN quality_results qr ON l.id = qr.lot_id
WHERE l.machine_id = 'MACHINE_UUID'
  AND l.status = 'open'
ORDER BY l.opened_at DESC
LIMIT 1;

-- ============================================
-- Get machine performance last 30 days
-- ============================================
SELECT
    m.code as machine_code,
    COUNT(DISTINCT l.id) as lot_count,
    AVG(qr.cv_pct) as avg_cv,
    AVG(qr.g_pct) as avg_g,
    COUNT(CASE WHEN qr.verdict = 'PASS' THEN 1 END) as pass_count,
    COUNT(CASE WHEN qr.verdict = 'FAIL' THEN 1 END) as fail_count,
    (COUNT(CASE WHEN qr.verdict = 'PASS' THEN 1 END)::FLOAT /
     COUNT(*) * 100) as pass_rate
FROM machines m
JOIN lots l ON m.id = l.machine_id
JOIN quality_results qr ON l.id = qr.lot_id
WHERE m.dept_id = 'DEPT_UUID'
  AND l.closed_at >= NOW() - INTERVAL '30 days'
GROUP BY m.code
ORDER BY pass_rate ASC;

-- ============================================
-- Get trend analysis (Theil-Sen estimator)
-- ============================================
SELECT
    time_bucket('1 day', s.ts) as day,
    AVG(s.weight_g) as daily_mean,
    STDDEV(s.weight_g) as daily_stddev,
    COUNT(*) as sample_count
FROM samples s
JOIN machines m ON s.machine_id = m.id
WHERE m.code = 'CARD-07'
  AND s.ts >= NOW() - INTERVAL '30 days'
GROUP BY 1
ORDER BY 1;

-- ============================================
-- Get active alerts for supervisor
-- ============================================
SELECT
    a.id,
    a.severity,
    a.code,
    a.title,
    a.description,
    m.code as machine_code,
    d.code as dept_code,
    a.created_at,
    EXTRACT(EPOCH FROM (NOW() - a.created_at))/60 as age_minutes
FROM alerts a
JOIN machines m ON a.machine_id = m.id
JOIN departments d ON m.dept_id = d.id
WHERE a.status = 'open'
  AND a.mill_id = 'MILL_UUID'
ORDER BY
    CASE a.severity WHEN 'CRITICAL' THEN 1 WHEN 'WARN' THEN 2 ELSE 3 END,
    a.created_at ASC;

-- ============================================
-- Calculate Cp, Cpk (Process Capability)
-- ============================================
WITH lot_stats AS (
    SELECT
        machine_id,
        AVG(qr.cv_pct) as avg_cv,
        STDDEV(qr.cv_pct) as stddev_cv
    FROM quality_results qr
    JOIN lots l ON qr.lot_id = l.id
    WHERE l.dept_id = 'DEPT_UUID'
      AND l.closed_at >= NOW() - INTERVAL '90 days'
    GROUP BY machine_id
)
SELECT
    machine_id,
    avg_cv,
    stddev_cv,
    d.cv_limit as usl,  -- Upper spec limit
    0 as lsl,           -- Lower spec limit (theoretical)
    (d.cv_limit - avg_cv) / (3 * stddev_cv) as cpk
FROM lot_stats
JOIN departments d ON lot_stats.machine_id IN (
    SELECT id FROM machines WHERE dept_id = d.id
)
WHERE stddev_cv > 0;
```

## 3. Data Retention Strategy

| Tier | Data | Storage | Duration | Purpose |
|------|------|---------|----------|---------|
| **Hot** | Raw samples | TimescaleDB hypertable | 90 days | Real-time queries, live dashboards |
| **Warm** | Hourly/daily aggregates | TimescaleDB continuous aggregates | 2 years | Trend analysis, monthly reports |
| **Cold** | Parquet files | S3/MinIO | 7 years | Compliance, historical analysis |
| **Audit** | Audit logs | WORM bucket (S3 Glacier) | 10 years | Regulatory compliance |
| **ML** | Training datasets | Data lake (Parquet) | 7 years | Model retraining |

### 3.1 Retention Implementation

```sql
-- Add retention policy to hypertable (90 days hot)
SELECT add_retention_policy('samples', INTERVAL '90 days');

-- Add retention policy to continuous aggregates (2 years)
SELECT add_retention_policy('samples_hourly', INTERVAL '2 years');
SELECT add_retention_policy('samples_daily', INTERVAL '2 years');

-- Compression policy (compress chunks older than 7 days)
ALTER TABLE samples SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'machine_id'
);

SELECT add_compression_policy('samples', INTERVAL '7 days');
```

## 4. Database Performance Optimization

### 4.1 Indexes

```sql
-- Composite indexes for common queries
CREATE INDEX idx_samples_machine_ts ON samples(machine_id, ts DESC);
CREATE INDEX idx_samples_lot_ts ON samples(lot_id, ts);
CREATE INDEX idx_quality_results_machine_verdict ON quality_results(machine_id, verdict, computed_at DESC);

-- Partial indexes for active data
CREATE INDEX idx_lots_open ON lots(machine_id, opened_at DESC) WHERE status = 'open';
CREATE INDEX idx_alerts_open ON alerts(machine_id, created_at DESC) WHERE status = 'open';

-- GIN indexes for JSONB
CREATE INDEX idx_alerts_payload ON alerts USING GIN(payload);
CREATE INDEX idx_audit_logs_after ON audit_logs USING GIN(after);
```

### 4.2 Partitioning Strategy

```sql
-- TimescaleDB automatically partitions by time (daily chunks)
-- Additional space partitioning by mill_id for multi-tenant isolation
SELECT add_dimension('samples', 'mill_id', num_partitions => 10);
```

## 5. Backup & Recovery

### 5.1 Backup Commands

```bash
# Continuous archiving (WAL-G)
wal-g backup-push /var/lib/postgresql/data

# Daily full backup
pg_dump -h localhost -U postgres -d quality_platform \
  --format=custom --compress=9 \
  > /backups/quality_platform_$(date +%Y%m%d).dump

# Restore
pg_restore -h localhost -U postgres -d quality_platform_restored \
  --clean --create /backups/quality_platform_20260622.dump
```

### 5.2 Point-in-Time Recovery

```sql
-- Restore to specific timestamp
SELECT pg_pitr_recovery(
    target_time => '2026-06-22 14:30:00+00',
    recovery_target_timeline => 'latest'
);
```

## 6. Migration Strategy

```sql
-- Version tracking table
CREATE TABLE schema_migrations (
    version VARCHAR(50) PRIMARY KEY,
    applied_at TIMESTAMPTZ DEFAULT NOW(),
    description TEXT
);

-- Example migration
INSERT INTO schema_migrations (version, description)
VALUES ('001_initial_schema', 'Create all core tables');
```

## 7. Monitoring Queries

```sql
-- Table sizes
SELECT
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) as size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;

-- Index usage
SELECT
    indexrelname,
    idx_scan,
    idx_tup_read,
    idx_tup_fetch
FROM pg_stat_user_indexes
ORDER BY idx_scan DESC;

-- Slow queries
SELECT
    query,
    calls,
    mean_exec_time,
    total_exec_time
FROM pg_stat_statements
ORDER BY mean_exec_time DESC
LIMIT 20;

-- Connection count
SELECT count(*) FROM pg_stat_activity WHERE datname = 'quality_platform';