-- File HITL des actions imaginées (monde commun).
-- Le popup frontend lit les lignes pending. Repli mémoire si Postgres est absent.

CREATE TABLE IF NOT EXISTS monde_proposals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected')),
    name TEXT NOT NULL,
    preconditions JSONB NOT NULL DEFAULT '[]'::jsonb,
    add_effects JSONB NOT NULL DEFAULT '[]'::jsonb,
    delete_effects JSONB NOT NULL DEFAULT '[]'::jsonb,
    summary TEXT NOT NULL DEFAULT '',
    symbolic JSONB NOT NULL DEFAULT '{}'::jsonb,
    execution JSONB NOT NULL DEFAULT '{}'::jsonb,
    outcome JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS monde_proposals_user_statut_idx
    ON monde_proposals (user_id, statut, created_at);
