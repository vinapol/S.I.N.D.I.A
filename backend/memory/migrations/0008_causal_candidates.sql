-- Migration 0008 — Phase 7 : candidates causales apprises des mesures.
-- Même file que relation_candidates (Phase 2bis) appliquée à la causalité :
-- le watcher apprend « anomalie de A → anomalie de B dans X s » sur la table
-- mesures (Phase 3) ; rien n'entre dans causal_rules sans validation humaine.
-- Rejouable (IF NOT EXISTS partout).

CREATE TABLE IF NOT EXISTS causal_candidates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    metrique_a TEXT NOT NULL,           -- antécédent : métrique du déclencheur
    metrique_b TEXT NOT NULL,           -- conséquent : métrique prédite
    op TEXT NOT NULL DEFAULT '>',
    seuil_a REAL NOT NULL,              -- seuil capteur de A (état anomalie)
    seuil_b REAL NOT NULL,              -- seuil capteur de B (verdict prédiction)
    periodes INT NOT NULL DEFAULT 1 CHECK (periodes >= 1),
    occurrences INT NOT NULL DEFAULT 0 CHECK (occurrences >= 0),
    occasions INT NOT NULL DEFAULT 0 CHECK (occasions >= 0),
    taux REAL NOT NULL DEFAULT 0 CHECK (taux >= 0 AND taux <= 1),
    delai_moyen_s INT NOT NULL DEFAULT 0 CHECK (delai_moyen_s >= 0),
    fenetre_s INT NOT NULL DEFAULT 900 CHECK (fenetre_s > 0),
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected')),
    rule_id UUID,
    source TEXT NOT NULL DEFAULT 'learn:mesures',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS causal_candidates_user_statut_idx
    ON causal_candidates (user_id, statut);
CREATE UNIQUE INDEX IF NOT EXISTS causal_candidates_paire_statut_idx
    ON causal_candidates (user_id, metrique_a, metrique_b, statut);
