-- Migration 0019 : projets unifiés pro/code + conversations.project_id

ALTER TABLE code_projects
    ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'code',
    ADD COLUMN IF NOT EXISTS description TEXT;

-- kind constraint (ignore if already present)
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'code_projects_kind_check'
  ) THEN
    ALTER TABLE code_projects
      ADD CONSTRAINT code_projects_kind_check
      CHECK (kind IN ('pro', 'code'));
  END IF;
END $$;

-- root_path nullable pour kind=pro
ALTER TABLE code_projects ALTER COLUMN root_path DROP NOT NULL;

CREATE INDEX IF NOT EXISTS idx_code_projects_user_kind
    ON code_projects (user_id, kind);

CREATE INDEX IF NOT EXISTS idx_code_projects_user_active
    ON code_projects (user_id, active);

ALTER TABLE conversations
    ADD COLUMN IF NOT EXISTS project_id UUID;

CREATE INDEX IF NOT EXISTS conversations_user_project_updated_idx
    ON conversations (user_id, project_id, updated_at DESC);
