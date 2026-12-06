-- S1 — télémétrie de soi (observations, jamais le texte brut des conversations)

CREATE TABLE IF NOT EXISTS self_traces (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    step TEXT NOT NULL,
    latency_ms DOUBLE PRECISION,
    outcome_class TEXT,
    module TEXT,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    source TEXT NOT NULL DEFAULT 'telemetry',
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.85,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ttl_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS self_traces_user_obs_idx
    ON self_traces (user_id, observed_at DESC);

CREATE INDEX IF NOT EXISTS self_traces_ttl_idx
    ON self_traces (ttl_at);

CREATE INDEX IF NOT EXISTS self_traces_user_module_idx
    ON self_traces (user_id, module);
