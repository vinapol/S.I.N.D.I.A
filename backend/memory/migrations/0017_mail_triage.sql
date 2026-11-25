-- Triage inbox : pub / utile / incertain (boucle HITL world plan)
CREATE TABLE IF NOT EXISTS mail_triage (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    gmail_id TEXT NOT NULL,
    thread_id TEXT,
    from_addr TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    guess TEXT NOT NULL DEFAULT 'incertain'
        CHECK (guess IN ('promo', 'utile', 'incertain')),
    score REAL NOT NULL DEFAULT 0,
    reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    label_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected', 'applied', 'skipped')),
    plan_id UUID,
    batch_id TEXT,
    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ,
    UNIQUE (user_id, gmail_id)
);

CREATE INDEX IF NOT EXISTS mail_triage_user_statut_idx
    ON mail_triage (user_id, statut, created_at DESC);

CREATE INDEX IF NOT EXISTS mail_triage_batch_idx
    ON mail_triage (user_id, batch_id);
