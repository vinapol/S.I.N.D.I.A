-- S3 — registre des faiblesses (auto-critique)

CREATE TABLE IF NOT EXISTS faiblesses (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    module TEXT NOT NULL,
    symptom TEXT NOT NULL,
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    frequency DOUBLE PRECISION NOT NULL DEFAULT 1,
    impact DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    hypothesis TEXT,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.4,
    statut TEXT NOT NULL DEFAULT 'ouverte'
        CHECK (statut IN ('ouverte', 'etudiee', 'proposee', 'corrigee', 'verifiee')),
    pr_number INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS faiblesses_user_statut_idx
    ON faiblesses (user_id, statut);

CREATE INDEX IF NOT EXISTS faiblesses_user_module_idx
    ON faiblesses (user_id, module);
