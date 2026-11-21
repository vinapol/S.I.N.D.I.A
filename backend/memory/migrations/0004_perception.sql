-- Migration 0004 — Phase 3 : perception (boucle capteurs)
-- Jobs configurables (intervalle, capteur, seuils déclaratifs JSONB).
CREATE TABLE IF NOT EXISTS perception_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    capteur TEXT NOT NULL,
    intervalle_s INT NOT NULL DEFAULT 300 CHECK (intervalle_s >= 10),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    seuils JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    dernier_run TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS perception_jobs_unique_idx
    ON perception_jobs (user_id, capteur);

-- Mesures brutes (TS) avec TTL applicatif ; anomalie flaguée pour le journal.
CREATE TABLE IF NOT EXISTS mesures (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT NOT NULL,
    capteur TEXT NOT NULL,
    metrique TEXT NOT NULL,
    valeur REAL NOT NULL,
    unite TEXT NOT NULL DEFAULT '',
    anomalie BOOLEAN NOT NULL DEFAULT FALSE,
    detail TEXT,
    mesure_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS mesures_user_time_idx ON mesures (user_id, mesure_at DESC);
