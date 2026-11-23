-- Migration 0009 — Phase 8 : temps propre et événements.
-- events = observations ponctuelles datées (anomalies capteurs, événements
-- de règles causales) — plus de « faits » à validité pour ça. Les faits
-- universels restent dans facts ; le cloisonnement recall personnel /
-- sindia-system est inchangé. mesures_rollups = agrégats horaires qui
-- survivent à la purge des mesures brutes (TTL 7 j).

CREATE TABLE IF NOT EXISTS events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,               -- capteur → sindia-system ; règles → user
    contenu TEXT NOT NULL,
    source TEXT NOT NULL,                -- capter:machine / inference:regle
    metrique TEXT,
    valeur REAL,
    unite TEXT,
    seuil REAL,
    rule_id UUID,
    tags TEXT [] NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS events_user_time_idx ON events (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS events_source_idx ON events (source);

-- Agrégats horaires des mesures : une ligne par (user, métrique, heure).
CREATE TABLE IF NOT EXISTS mesures_rollups (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    capteur TEXT NOT NULL,
    metrique TEXT NOT NULL,
    bucket TIMESTAMP NOT NULL,           -- mesure_at tronqué à l'heure
    nb INT NOT NULL DEFAULT 0,
    vmin REAL,
    vmax REAL,
    vmoy REAL,
    nb_anomalies INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, metrique, bucket)
);
CREATE INDEX IF NOT EXISTS mesures_rollups_user_idx ON mesures_rollups (user_id, metrique, bucket DESC);
