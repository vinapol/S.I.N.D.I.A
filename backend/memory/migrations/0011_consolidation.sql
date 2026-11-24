-- Phase 10 — Consolidation (« sommeil ») : propositions HITL
-- Rien n'est détruit automatiquement : accept/reject humain.

CREATE TABLE IF NOT EXISTS consolidation_proposals (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     TEXT        NOT NULL,
    kind        TEXT        NOT NULL
                CHECK (kind IN ('dedup_retract', 'symbol_merge')),
    fingerprint TEXT        NOT NULL,
    payload     JSONB       NOT NULL DEFAULT '{}',
    statut      TEXT        NOT NULL DEFAULT 'pending'
                CHECK (statut IN ('pending', 'accepted', 'rejected')),
    source      TEXT        NOT NULL DEFAULT 'consolidation',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, fingerprint)
);

CREATE INDEX IF NOT EXISTS idx_consolidation_proposals_user_statut
    ON consolidation_proposals (user_id, statut);
