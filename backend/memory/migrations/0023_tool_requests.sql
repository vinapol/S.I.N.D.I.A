-- Migration 0023 — Demandes d'outils HITL (Sindia → Cursor).

CREATE TABLE IF NOT EXISTS tool_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    name_slug TEXT NOT NULL,
    intent TEXT NOT NULL DEFAULT '',
    args_schema JSONB NOT NULL DEFAULT '{}'::jsonb,
    why TEXT NOT NULL DEFAULT '',
    priority INT NOT NULL DEFAULT 5 CHECK (priority >= 1 AND priority <= 10),
    source TEXT NOT NULL DEFAULT 'manual',
    context JSONB NOT NULL DEFAULT '{}'::jsonb,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'approved', 'fulfilled', 'rejected')),
    md_path TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS tool_requests_user_statut_idx
    ON tool_requests (user_id, statut, created_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS tool_requests_pending_slug_idx
    ON tool_requests (user_id, name_slug)
    WHERE statut IN ('pending', 'approved');
