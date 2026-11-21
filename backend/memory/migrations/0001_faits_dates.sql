-- Migration 0001 — faits datés (plan world model, Phase 1).
-- Idempotente ; disponible aussi via schema.sql pour les bases neuves.
ALTER TABLE facts ADD COLUMN IF NOT EXISTS valid_from TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP;
ALTER TABLE facts ADD COLUMN IF NOT EXISTS valid_until TIMESTAMP;
ALTER TABLE facts ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'user';
ALTER TABLE facts ADD COLUMN IF NOT EXISTS confiance REAL NOT NULL DEFAULT 1.0;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'facts_confiance_check') THEN
        ALTER TABLE facts ADD CONSTRAINT facts_confiance_check
            CHECK (confiance >= 0.0 AND confiance <= 1.0);
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS facts_user_valid_idx ON facts (user_id, valid_from);
