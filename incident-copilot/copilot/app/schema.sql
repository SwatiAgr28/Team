-- ==============================================================================
-- INCIDENT COPILOT DATABASE SCHEMA
-- Idempotent initialization: copilot/app/schema.sql
-- ==============================================================================

-- 1. Ingested raw logs parsed by collector & Drain3
CREATE TABLE IF NOT EXISTS logs (
    id BIGSERIAL PRIMARY KEY,
    ts TIMESTAMPTZ NOT NULL,
    level TEXT NOT NULL,
    service TEXT NOT NULL,
    message TEXT NOT NULL,
    template_id INT NOT NULL,
    method TEXT,
    path TEXT,
    status INT,
    latency_ms INT
);

CREATE INDEX IF NOT EXISTS idx_logs_ts ON logs (ts);
CREATE INDEX IF NOT EXISTS idx_logs_template_ts ON logs (template_id, ts);
CREATE INDEX IF NOT EXISTS idx_logs_level_ts ON logs (level, ts);

-- 2. Drain3 log templates
CREATE TABLE IF NOT EXISTS templates (
    template_id INT PRIMARY KEY,
    template TEXT NOT NULL,
    first_seen TIMESTAMPTZ DEFAULT now(),
    last_seen TIMESTAMPTZ DEFAULT now(),
    count BIGINT DEFAULT 0,
    level_hint TEXT
);

-- 3. Per-template baseline statistics (Welford algorithm)
CREATE TABLE IF NOT EXISTS template_baselines (
    template_id INT PRIMARY KEY,
    mean_per_window DOUBLE PRECISION,
    m2 DOUBLE PRECISION,
    n INT,
    updated_at TIMESTAMPTZ
);

-- 4. 10-second tumbling window feature vectors and anomaly scores
CREATE TABLE IF NOT EXISTS window_scores (
    ts TIMESTAMPTZ PRIMARY KEY, /* window start */
    hst_score DOUBLE PRECISION,
    rule_score DOUBLE PRECISION,
    score DOUBLE PRECISION,
    threshold DOUBLE PRECISION,
    is_anomaly BOOLEAN,
    warmup BOOLEAN,
    features JSONB,
    log_count INT,
    error_count INT,
    new_templates INT
);

-- 5. Detected incidents state machine
CREATE TABLE IF NOT EXISTS incidents (
    id BIGSERIAL PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'open',   -- open | resolved
    severity TEXT NOT NULL DEFAULT 'low', -- low | medium | high | critical
    peak_score DOUBLE PRECISION,
    anomalous_windows INT DEFAULT 0,
    error_count INT DEFAULT 0,
    title TEXT,
    summary JSONB,
    rca_status TEXT NOT NULL DEFAULT 'none', -- none | queued | running | done | failed | skipped
    rca JSONB,
    rca_started_at TIMESTAMPTZ,
    rca_finished_at TIMESTAMPTZ,
    rca_model TEXT,
    rca_mode TEXT,
    tokens_in INT DEFAULT 0,
    tokens_out INT DEFAULT 0,
    est_cost_usd NUMERIC(10,5) DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_incidents_started_at ON incidents (started_at);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents (status);

-- 6. Association between incidents and their anomalous windows
CREATE TABLE IF NOT EXISTS incident_windows (
    incident_id BIGINT REFERENCES incidents(id) ON DELETE CASCADE,
    ts TIMESTAMPTZ,
    score DOUBLE PRECISION,
    PRIMARY KEY (incident_id, ts)
);

-- 7. Step-by-step investigation trail for AI RCA agent
CREATE TABLE IF NOT EXISTS rca_steps (
    id BIGSERIAL PRIMARY KEY,
    incident_id BIGINT REFERENCES incidents(id) ON DELETE CASCADE,
    idx INT,
    kind TEXT, /* tool_call | tool_result | thought | final */
    tool TEXT,
    input JSONB,
    output_summary TEXT,
    ts TIMESTAMPTZ DEFAULT now()
);

-- 8. Periodic metrics samples from demo_app and copilot_host
CREATE TABLE IF NOT EXISTS metrics_samples (
    ts TIMESTAMPTZ NOT NULL,
    source TEXT NOT NULL, /* demo_app | copilot_host */
    cpu_pct REAL,
    mem_pct REAL,
    mem_rss_mb REAL,
    threads INT,
    load1 REAL,
    tcp JSONB, /* {ESTABLISHED:n, TIME_WAIT:n, CLOSE_WAIT:n, ...} */
    pool JSONB, /* {size, in_use, waiting} */
    extra JSONB
);

CREATE INDEX IF NOT EXISTS idx_metrics_samples_ts ON metrics_samples (ts);

-- 9. PostgreSQL database activity and lock samples
CREATE TABLE IF NOT EXISTS db_samples (
    ts TIMESTAMPTZ NOT NULL,
    active INT,
    idle INT,
    idle_in_tx INT,
    waiting_locks INT,
    longest_query_s REAL,
    sample_queries JSONB
);

CREATE INDEX IF NOT EXISTS idx_db_samples_ts ON db_samples (ts);

-- 10. Audit trail of recent configuration and deployment changes
CREATE TABLE IF NOT EXISTS changes (
    id BIGSERIAL PRIMARY KEY,
    ts TIMESTAMPTZ NOT NULL,
    text TEXT NOT NULL
);

-- 11. Demo shop products table (also checked idempotently by demo_app)
CREATE TABLE IF NOT EXISTS products (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    price INT NOT NULL
);

-- 12. Automated evaluation benchmark run reports
CREATE TABLE IF NOT EXISTS eval_runs (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ DEFAULT now(),
    report JSONB
);

-- 13. LLM call usage and token accounting
CREATE TABLE IF NOT EXISTS llm_usage (
    id BIGSERIAL PRIMARY KEY,
    ts TIMESTAMPTZ DEFAULT now(),
    incident_id BIGINT,
    mode TEXT,
    model TEXT,
    tokens_in INT,
    tokens_out INT,
    est_cost_usd NUMERIC(10,5),
    latency_ms INT
);

-- 14. Global application counters for cost savings calculations
CREATE TABLE IF NOT EXISTS app_counters (
    key TEXT PRIMARY KEY,
    value BIGINT NOT NULL DEFAULT 0
);

-- Pre-seed counter keys
INSERT INTO app_counters (key, value) VALUES
    ('logs_processed', 0),
    ('windows_scored', 0),
    ('llm_calls', 0),
    ('incidents_opened', 0)
ON CONFLICT (key) DO NOTHING;
