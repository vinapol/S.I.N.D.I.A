-- Fil de chat de l'éditeur Code (historique persisté, fenêtre LLM séparée)
CREATE TABLE IF NOT EXISTS code_chat_turns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL DEFAULT 'moise',
    session_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'summary')),
    content TEXT NOT NULL,
    path TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_code_chat_turns_session
    ON code_chat_turns (user_id, session_id, created_at);

CREATE TABLE IF NOT EXISTS code_chat_summaries (
    user_id TEXT NOT NULL DEFAULT 'moise',
    session_id TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    turns_covered INT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, session_id)
);
