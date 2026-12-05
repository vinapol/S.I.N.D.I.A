-- Statistiques par action (boucle prédire → agir → comparer → apprendre).
-- Compteurs décroissants (demi-vie 30 j), d'où DOUBLE PRECISION.
-- effect_key = '' : l'action entière ; sinon « add:digital:file », etc.
-- Trois signaux séparés : modèle (k_confirmed/k_partial/k_contradicted),
-- exécution (n_exec/k_run_failed), préférence (n_decided/k_rejected).
-- last_at : horodatage epoch (secondes) de la dernière mise à jour.

CREATE TABLE IF NOT EXISTS monde_action_stats (
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    effect_key TEXT NOT NULL DEFAULT '',
    n_model DOUBLE PRECISION NOT NULL DEFAULT 0,
    k_confirmed DOUBLE PRECISION NOT NULL DEFAULT 0,
    k_partial DOUBLE PRECISION NOT NULL DEFAULT 0,
    k_contradicted DOUBLE PRECISION NOT NULL DEFAULT 0,
    n_exec DOUBLE PRECISION NOT NULL DEFAULT 0,
    k_run_failed DOUBLE PRECISION NOT NULL DEFAULT 0,
    n_decided DOUBLE PRECISION NOT NULL DEFAULT 0,
    k_rejected DOUBLE PRECISION NOT NULL DEFAULT 0,
    sum_surprise DOUBLE PRECISION NOT NULL DEFAULT 0,
    last_at DOUBLE PRECISION NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, action, effect_key)
);
