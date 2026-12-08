-- L2 — surcouche lexiques par utilisateur (candidates + audit)

CREATE TABLE IF NOT EXISTS lexicon_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    lexicon TEXT NOT NULL,
    grp TEXT NOT NULL,
    value TEXT NOT NULL,
    value_norm TEXT NOT NULL,
    op TEXT NOT NULL CHECK (op IN ('add', 'remove')),
    statut TEXT NOT NULL CHECK (statut IN ('pending', 'active', 'rejected', 'retired')),
    source TEXT NOT NULL CHECK (
        source IN ('user_chat', 'user_ui', 'user_api', 'hitl', 'self_improve', 'llm')
    ),
    trigger jsonb NOT NULL,
    evidence jsonb NOT NULL DEFAULT '[]'::jsonb,
    witness_report jsonb,
    short_id INT NOT NULL,
    version INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ,
    decided_by TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS lexicon_entries_active_pending_uniq
    ON lexicon_entries (user_id, lexicon, grp, value_norm, op)
    WHERE statut IN ('pending', 'active');

CREATE UNIQUE INDEX IF NOT EXISTS lexicon_entries_user_short_id_uniq
    ON lexicon_entries (user_id, short_id);

CREATE INDEX IF NOT EXISTS lexicon_entries_user_statut_created_idx
    ON lexicon_entries (user_id, statut, created_at DESC);

CREATE TABLE IF NOT EXISTS lexicon_audit (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    entry_id UUID,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    before jsonb,
    after jsonb
);

CREATE INDEX IF NOT EXISTS lexicon_audit_user_at_idx
    ON lexicon_audit (user_id, at DESC);
