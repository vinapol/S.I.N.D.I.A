-- Migration 0015 : curriculum N2 étendu + registre multi-projets (prépare GH/GL)

ALTER TABLE code_challenges
    ADD COLUMN IF NOT EXISTS langage TEXT NOT NULL DEFAULT 'python',
    ADD COLUMN IF NOT EXISTS pack TEXT NOT NULL DEFAULT 'builtin',
    ADD COLUMN IF NOT EXISTS slug TEXT,
    ADD COLUMN IF NOT EXISTS project_agnostic BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS source_project_id UUID;

CREATE UNIQUE INDEX IF NOT EXISTS idx_code_challenges_slug
    ON code_challenges (slug) WHERE slug IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_code_challenges_lang_diff
    ON code_challenges (langage, difficulte, statut);

CREATE TABLE IF NOT EXISTS code_projects (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         TEXT NOT NULL,
    name            TEXT NOT NULL,
    root_path       TEXT NOT NULL,
    stack           TEXT NOT NULL DEFAULT 'fullstack'
                    CHECK (stack IN ('python', 'react', 'fullstack')),
    targets         TEXT[] NOT NULL DEFAULT '{}',
    test_cmd        TEXT,
    lint_cmd        TEXT,
    ignore_globs    TEXT[] NOT NULL DEFAULT '{}',
    active          BOOLEAN NOT NULL DEFAULT FALSE,
    remote_provider TEXT
                    CHECK (remote_provider IS NULL OR remote_provider IN ('github', 'gitlab')),
    remote_url      TEXT,
    default_branch  TEXT NOT NULL DEFAULT 'main',
    clone_path      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_code_projects_user
    ON code_projects (user_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_code_projects_one_active
    ON code_projects (user_id) WHERE active = TRUE;

CREATE TABLE IF NOT EXISTS code_challenge_daily (
    user_id     TEXT NOT NULL,
    day         DATE NOT NULL DEFAULT CURRENT_DATE,
    count       INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);
