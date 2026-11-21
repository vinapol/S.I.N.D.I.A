-- Migration 0005 — Phase 4 : causalité (règles agenda, prédictions, file d'actions)
-- Une règle = déclencheur perceptif (métrique ± seuil, N périodes) → action.
-- La confiance de la règle bouge avec ses verdicts de prédiction (±0,05/−0,15 borné).

CREATE TABLE IF NOT EXISTS causal_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    declencheur TEXT NOT NULL DEFAULT 'anomalie'
        CHECK (declencheur IN ('anomalie')),
    metrique TEXT NOT NULL,
    op TEXT NOT NULL DEFAULT '>',
    seuil REAL NOT NULL,
    periodes INT NOT NULL DEFAULT 1 CHECK (periodes >= 1),
    action_kind TEXT NOT NULL CHECK (action_kind IN ('evenement', 'tool', 'predire')),
    evenement TEXT,
    tool_name TEXT,
    args_json JSONB,
    prediction TEXT,
    delai_s INT,
    verification JSONB,
    anti_spam_s INT NOT NULL DEFAULT 300 CHECK (anti_spam_s >= 0),
    confiance REAL NOT NULL DEFAULT 0.5 CHECK (confiance >= 0 AND confiance <= 1),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    dernier_declenchement TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS causal_rules_user_idx ON causal_rules (user_id, active);

-- Prédictions : une échéance + un verdict ci-dit non. Sans verdict, la
-- confiance de la règle ne bouge pas.
CREATE TABLE IF NOT EXISTS predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    rule_id UUID NOT NULL REFERENCES causal_rules (id) ON DELETE CASCADE,
    contenu TEXT NOT NULL,
    echeance TIMESTAMP NOT NULL,
    verification JSONB,
    verdict TEXT CHECK (verdict IN ('correcte', 'fausse', 'indeterminee')),
    verifie_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS predictions_user_idx ON predictions (user_id, echeance);

-- File d'actions à effet sortant : écrites en pending, jamais exécutées
-- avant confirmation explicite (sauf tool approuvé opt-in par l'utilisateur).
CREATE TABLE IF NOT EXISTS action_queue (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    rule_id UUID,
    tool_name TEXT NOT NULL,
    args JSONB NOT NULL DEFAULT '{}'::jsonb,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'executed', 'rejected', 'erreur')),
    erreur TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS action_queue_user_statut_idx
    ON action_queue (user_id, statut);

-- Auto-approval opt-in par tool : un insert ici = le tool s'exécute sans file.
CREATE TABLE IF NOT EXISTS tool_approvals (
    user_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    approuve BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, tool_name)
);
