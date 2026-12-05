-- Modèles d'action : essais (valeur du slot avant l'action) et paramètres
-- de seuil approuvés / refusés (HITL). Demi-vie 30 j côté application.
-- status = active : valeur appliquée ; rejected : cooldown 14 j sans
-- re-proposer la même valeur. Rien n'est écrit sans Approuver.

CREATE TABLE IF NOT EXISTS monde_action_trials (
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    tunable_key TEXT NOT NULL,
    slot TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    ok BOOLEAN NOT NULL,
    at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS monde_action_params (
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    tunable_key TEXT NOT NULL,
    slot TEXT NOT NULL,
    cmp TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    high DOUBLE PRECISION,
    status TEXT NOT NULL
        CHECK (status IN ('active', 'rejected')),
    source_proposal_id TEXT,
    since DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (user_id, action, tunable_key)
);
