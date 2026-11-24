-- Suivi des mails envoyés + relances (temps propre via app)
CREATE TABLE IF NOT EXISTS mail_threads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    gmail_id TEXT,
    thread_id TEXT,
    to_addr TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    sent_at TIMESTAMPTZ NOT NULL,
    due_relance_at TIMESTAMPTZ,
    last_relance_at TIMESTAMPTZ,
    statut TEXT NOT NULL DEFAULT 'open'
        CHECK (statut IN ('open', 'waiting', 'replied', 'closed', 'snoozed')),
    relance_count INT NOT NULL DEFAULT 0,
    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS mail_threads_user_due_idx
    ON mail_threads (user_id, statut, due_relance_at);

CREATE INDEX IF NOT EXISTS mail_threads_user_sent_idx
    ON mail_threads (user_id, sent_at DESC);
