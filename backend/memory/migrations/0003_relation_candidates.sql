-- Migration 0003 — auto-alimentation du graphe : file de validation
-- Chaque fait structuré (fact content) propose des relations candidates ;
-- seul l'accept écrit dans les tables de relations (subset/instance/pair).
CREATE TABLE IF NOT EXISTS relation_candidates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('subset', 'instance', 'pair')),
    gauche TEXT NOT NULL,
    rel TEXT NOT NULL DEFAULT '',
    droite TEXT NOT NULL,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected')),
    fact_id UUID,
    source TEXT NOT NULL DEFAULT 'user',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS relation_candidates_user_statut_idx
    ON relation_candidates (user_id, statut);
CREATE UNIQUE INDEX IF NOT EXISTS relation_candidates_uniques_idx
    ON relation_candidates (user_id, kind, gauche, rel, droite, statut);
