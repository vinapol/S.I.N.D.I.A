-- Migration 0022 — Poids sur déclencheurs d'outils (condition → tool).

ALTER TABLE relation_tool_triggers
    ADD COLUMN IF NOT EXISTS poids DOUBLE PRECISION NOT NULL DEFAULT 1.0
        CHECK (poids >= 0 AND poids <= 10);

CREATE INDEX IF NOT EXISTS relation_tool_triggers_user_poids_idx
    ON relation_tool_triggers (user_id, poids DESC);
