-- Migration 0010 : Mémoire des snippets de code validés par exécution (Niveau 2)
-- SINDIA stocke ici uniquement les snippets qui ont PASSÉ leurs assertions.
-- Les snippets échoués sont tracés mais non conservés (verdict = 'failed').

CREATE TABLE IF NOT EXISTS code_snippets (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     TEXT        NOT NULL,
    langage     TEXT        NOT NULL DEFAULT 'python',
    sujet       TEXT        NOT NULL,
    description TEXT        NOT NULL,
    code        TEXT        NOT NULL,
    verdict     TEXT        NOT NULL
                CHECK (verdict IN ('passed', 'failed', 'skipped')),
    erreur      TEXT,                           -- stderr en cas d'échec
    tentatives  INT         NOT NULL DEFAULT 1,
    source      TEXT        NOT NULL DEFAULT 'exploration:level2',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_code_snippets_user_sujet
    ON code_snippets (user_id, sujet);

CREATE INDEX IF NOT EXISTS idx_code_snippets_verdict
    ON code_snippets (verdict, user_id);

CREATE TABLE IF NOT EXISTS code_challenges (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    sujet       TEXT        NOT NULL,
    description TEXT        NOT NULL,
    assertions  TEXT        NOT NULL,           -- bloc assert à injecter
    difficulte  INT         NOT NULL DEFAULT 1 CHECK (difficulte BETWEEN 1 AND 5),
    statut      TEXT        NOT NULL DEFAULT 'pending'
                CHECK (statut IN ('pending', 'passed', 'failed', 'skipped')),
    tentatives  INT         NOT NULL DEFAULT 0,
    snippet_id  UUID        REFERENCES code_snippets(id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_code_challenges_statut
    ON code_challenges (statut);
