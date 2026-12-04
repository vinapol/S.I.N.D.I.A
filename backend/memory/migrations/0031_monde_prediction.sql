-- Prédiction enregistrée avant l'approbation (boucle prédire → agir → comparer).
-- Effets attendus (directs, dérivés, retraits) avec confiance, horizon, base.
-- La comparaison après exécution reste dans outcome.comparison.

ALTER TABLE monde_proposals
    ADD COLUMN IF NOT EXISTS prediction JSONB;
