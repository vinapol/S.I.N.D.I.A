-- Colonnes d'exécution pour les bases déjà créées par 0028.

ALTER TABLE monde_proposals
    ADD COLUMN IF NOT EXISTS execution JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE monde_proposals
    ADD COLUMN IF NOT EXISTS outcome JSONB;
