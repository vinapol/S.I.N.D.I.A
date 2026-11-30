-- P1 — snapshots d'audit DigitalState (s_t) avec TTL applicatif.
-- Optionnel : activé via DIGITAL_STATE_SNAPSHOTS=1. Lecture seule côté chat.

CREATE TABLE IF NOT EXISTS digital_state_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    schema_version INT NOT NULL DEFAULT 1,
    t TIMESTAMPTZ NOT NULL,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    slot_vector JSONB NOT NULL DEFAULT '[]'::jsonb,
    state JSONB NOT NULL,
    source TEXT NOT NULL DEFAULT 'perception:tick',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS digital_state_snapshots_user_t_idx
    ON digital_state_snapshots (user_id, t DESC);

CREATE INDEX IF NOT EXISTS digital_state_snapshots_created_idx
    ON digital_state_snapshots (created_at);
