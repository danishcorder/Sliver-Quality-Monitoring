-- ============================================
-- TimescaleDB Initialization
-- Quality Platform - Time Series Data
-- ============================================

-- Create extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ============================================
-- SAMPLES TABLE (Hypertable)
-- ============================================
CREATE TABLE samples (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lot_id UUID NOT NULL,
    machine_id UUID NOT NULL,
    operator_id UUID NOT NULL,
    shift CHAR(1) NOT NULL CHECK (shift IN ('A', 'B', 'C')),
    weight_g NUMERIC(8,3) NOT NULL,
    ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    stable_ms INT,
    scale_serial TEXT,
    gateway_id TEXT,
    retake_of UUID NULL,
    source TEXT DEFAULT 'auto' CHECK (source IN ('auto', 'manual')),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Create hypertable
SELECT create_hypertable('samples', 'ts', chunk_time_interval => INTERVAL '1 day');

-- Indexes
CREATE INDEX idx_samples_lot_id ON samples(lot_id);
CREATE INDEX idx_samples_machine_id ON samples(machine_id);
CREATE INDEX idx_samples_operator_id ON samples(operator_id);
CREATE INDEX idx_samples_ts ON samples(ts DESC);
CREATE INDEX idx_samples_machine_ts ON samples(machine_id, ts DESC);

-- Compression policy (compress after 7 days)
ALTER TABLE samples SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'machine_id',
    timescaledb.compress_orderby = 'ts DESC'
);

SELECT add_compression_policy('samples', INTERVAL '7 days');

-- Retention policy (keep raw samples for 90 days)
SELECT add_retention_policy('samples', INTERVAL '90 days');

-- ============================================
-- QUALITY RESULTS TABLE
-- ============================================
CREATE TABLE quality_results (
    lot_id UUID PRIMARY KEY,
    n INT NOT NULL,
    mean_g NUMERIC(8,3) NOT NULL,
    sd_g NUMERIC(8,3) NOT NULL,
    cv_pct NUMERIC(6,3) NOT NULL,
    g_pct NUMERIC(6,3) NOT NULL,
    u_pct NUMERIC(6,3),
    verdict TEXT NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'WARNING')),
    computed_at TIMESTAMPTZ DEFAULT NOW(),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Create hypertable for time-series queries
SELECT create_hypertable('quality_results', 'computed_at', chunk_time_interval => INTERVAL '1 day');

-- Indexes
CREATE INDEX idx_quality_results_lot_id ON quality_results(lot_id);
CREATE INDEX idx_quality_results_verdict ON quality_results(verdict);
CREATE INDEX idx_quality_results_computed_at ON quality_results(computed_at DESC);

-- Compression
ALTER TABLE quality_results SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'lot_id',
    timescaledb.compress_orderby = 'computed_at DESC'
);

SELECT add_compression_policy('quality_results', INTERVAL '30 days');
SELECT add_retention_policy('quality_results', INTERVAL '2 years');

-- ============================================
-- CONTINUOUS AGGREGATES
-- ============================================

-- Hourly aggregations
CREATE MATERIALIZED VIEW hourly_quality
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', s.ts) AS bucket,
    s.machine_id,
    COUNT(*) as sample_count,
    AVG(s.weight_g) as avg_weight,
    STDDEV(s.weight_g) as stddev_weight,
    MIN(s.weight_g) as min_weight,
    MAX(s.weight_g) as max_weight
FROM samples s
GROUP BY bucket, s.machine_id;

-- Refresh policy
SELECT add_continuous_aggregate_policy('hourly_quality',
    start_offset => INTERVAL '3 hours',
    end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour'
);

-- Daily aggregations
CREATE MATERIALIZED VIEW daily_quality
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 day', s.ts) AS bucket,
    s.machine_id,
    COUNT(*) as sample_count,
    AVG(s.weight_g) as avg_weight,
    STDDEV(s.weight_g) as stddev_weight,
    COUNT(DISTINCT s.lot_id) as lot_count
FROM samples s
GROUP BY bucket, s.machine_id;

SELECT add_continuous_aggregate_policy('daily_quality',
    start_offset => INTERVAL '2 days',
    end_offset => INTERVAL '1 day',
    schedule_interval => INTERVAL '1 day'
);

-- ============================================
-- GATEWAY STATUS TABLE
-- ============================================
CREATE TABLE gateway_status (
    gateway_id TEXT PRIMARY KEY,
    machine_id UUID NOT NULL,
    last_seen TIMESTAMPTZ DEFAULT NOW(),
    status TEXT NOT NULL CHECK (status IN ('online', 'offline', 'error')),
    ip_address INET,
    firmware_version TEXT,
    samples_sent_today INT DEFAULT 0,
    errors_today INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Create hypertable
SELECT create_hypertable('gateway_status', 'last_seen', chunk_time_interval => INTERVAL '1 day');

-- Indexes
CREATE INDEX idx_gateway_status_machine_id ON gateway_status(machine_id);
CREATE INDEX idx_gateway_status_status ON gateway_status(status);

-- ============================================
-- FUNCTIONS
# ============================================

-- Function to calculate lot quality
CREATE OR REPLACE FUNCTION calculate_lot_quality(p_lot_id UUID)
RETURNS TABLE (
    lot_id UUID,
    n INT,
    mean_g NUMERIC,
    sd_g NUMERIC,
    cv_pct NUMERIC,
    g_pct NUMERIC,
    verdict TEXT
) AS $$
BEGIN
    RETURN QUERY
    WITH lot_samples AS (
        SELECT weight_g
        FROM samples
        WHERE lot_id = p_lot_id
    ),
    stats AS (
        SELECT
            COUNT(*) as n,
            AVG(weight_g) as mean_g,
            STDDEV(weight_g) as sd_g
        FROM lot_samples
    )
    SELECT
        p_lot_id,
        stats.n,
        stats.mean_g,
        stats.sd_g,
        (stats.sd_g / stats.mean_g) * 100 as cv_pct,
        (stats.mean_g / 38.30) * 100 as g_pct,  -- TODO: Get nominal from lot
        CASE
            WHEN (stats.sd_g / stats.mean_g) * 100 > 1.0 THEN 'FAIL'
            WHEN (stats.sd_g / stats.mean_g) * 100 > 0.8 THEN 'WARNING'
            ELSE 'PASS'
        END as verdict
    FROM stats;
END;
$$ LANGUAGE plpgsql;

-- Function to get machine statistics
CREATE OR REPLACE FUNCTION get_machine_stats(
    p_machine_id UUID,
    p_hours INT DEFAULT 24
)
RETURNS TABLE (
    sample_count BIGINT,
    avg_weight NUMERIC,
    stddev_weight NUMERIC,
    min_weight NUMERIC,
    max_weight NUMERIC,
    pass_count BIGINT,
    fail_count BIGINT,
    warning_count BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        COUNT(s.id)::BIGINT,
        AVG(s.weight_g),
        STDDEV(s.weight_g),
        MIN(s.weight_g),
        MAX(s.weight_g),
        COUNT(CASE WHEN qr.verdict = 'PASS' THEN 1 END)::BIGINT,
        COUNT(CASE WHEN qr.verdict = 'FAIL' THEN 1 END)::BIGINT,
        COUNT(CASE WHEN qr.verdict = 'WARNING' THEN 1 END)::BIGINT
    FROM samples s
    LEFT JOIN quality_results qr ON s.lot_id = qr.lot_id
    WHERE s.machine_id = p_machine_id
    AND s.ts >= NOW() - INTERVAL '1 hour' * p_hours;
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- TRIGGER FOR UPDATED_AT
-- ============================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_gateway_status_updated_at
    BEFORE UPDATE ON gateway_status
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================
-- VIEWS FOR COMMON QUERIES
-- ============================================

-- Current lot status per machine
CREATE VIEW v_current_lots AS
SELECT
    m.id as machine_id,
    m.code as machine_code,
    d.code as dept_code,
    l.id as lot_id,
    l.code as lot_code,
    l.status as lot_status,
    l.opened_at,
    COUNT(s.id) as sample_count,
    AVG(s.weight_g) as current_mean,
    STDDEV(s.weight_g) as current_stddev
FROM machines m
JOIN departments d ON m.dept_id = d.id
LEFT JOIN lots l ON m.id = l.machine_id AND l.status = 'open'
LEFT JOIN samples s ON l.id = s.lot_id
GROUP BY m.id, m.code, d.code, l.id, l.code, l.status, l.opened_at;

-- Machine performance summary
CREATE VIEW v_machine_performance AS
SELECT
    s.machine_id,
    m.code as machine_code,
    d.code as dept_code,
    COUNT(DISTINCT s.lot_id) as total_lots,
    COUNT(s.id) as total_samples,
    AVG(s.weight_g) as avg_weight,
    STDDEV(s.weight_g) as overall_stddev,
    COUNT(CASE WHEN qr.verdict = 'PASS' THEN 1 END) as pass_count,
    COUNT(CASE WHEN qr.verdict = 'FAIL' THEN 1 END) as fail_count,
    ROUND(
        (COUNT(CASE WHEN qr.verdict = 'PASS' THEN 1 END)::NUMERIC /
        NULLIF(COUNT(DISTINCT s.lot_id), 0)) * 100,
        2
    ) as pass_rate_pct
FROM samples s
JOIN machines m ON s.machine_id = m.id
JOIN departments d ON m.dept_id = d.id
LEFT JOIN quality_results qr ON s.lot_id = qr.lot_id
WHERE s.ts >= NOW() - INTERVAL '30 days'
GROUP BY s.machine_id, m.code, d.code;

-- ============================================
-- GRANTS
-- ============================================
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO postgres;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO postgres;
GRANT ALL PRIVILEGES ON ALL FUNCTIONS IN SCHEMA public TO postgres;

-- ============================================
-- SAMPLE DATA (for testing)
-- ============================================

-- Insert test department
INSERT INTO departments (id, code, nominal_g, cv_limit, g_lo, g_hi)
VALUES
    (gen_random_uuid(), 'CARD', 38.30, 1.0, 99.0, 101.0),
    (gen_random_uuid(), 'BD', 38.30, 1.0, 99.0, 101.0),
    (gen_random_uuid(), 'FD', 38.30, 1.0, 99.0, 101.0),
    (gen_random_uuid(), 'SIMPLEX', 38.30, 1.0, 99.0, 101.0);

-- Insert test machine
INSERT INTO machines (id, dept_id, code, scale_brand, scale_model, gateway_id)
SELECT
    gen_random_uuid(),
    d.id,
    'CARD-07',
    'Mettler',
    'MS3002',
    'GW-CARD-07'
FROM departments d
WHERE d.code = 'CARD'
LIMIT 1;

-- Insert test operator
INSERT INTO operators (id, code, name, rfid_hash)
VALUES
    (gen_random_uuid(), 'OP-2391', 'Ravi Kumar', 'hash1'),
    (gen_random_uuid(), 'OP-2392', 'Suresh Kumar', 'hash2'),
    (gen_random_uuid(), 'OP-2393', 'Kumar Ravi', 'hash3');

-- Insert test shifts
INSERT INTO shifts (id, code, starts, ends)
VALUES
    (gen_random_uuid(), 'A', '06:00:00', '14:00:00'),
    (gen_random_uuid(), 'B', '14:00:00', '22:00:00'),
    (gen_random_uuid(), 'C', '22:00:00', '06:00:00');

COMMIT;