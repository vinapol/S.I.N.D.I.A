-- Migration 0002 — Phase 2 : conflits et révision de croyances
CREATE TABLE IF NOT EXISTS sources (
    source        TEXT PRIMARY KEY,
    confiance     REAL NOT NULL DEFAULT 1.0 CHECK (confiance >= 0.0 AND confiance <= 1.0),
    derniere_vue  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE facts ADD COLUMN IF NOT EXISTS conflit BOOLEAN NOT NULL DEFAULT FALSE;
