-- Transitions passives : dynamique du monde sans action SINDIA.
-- monde_passive_transitions : compteurs décroissants (demi-vie 30 j) de
-- transitions discrètes (catégorielles / bandes), y compris v→v et v→expiré.
-- monde_passive_drift : taux de variation / h (Welford + oubli) par slot
-- numérique. Aucune mesure brute n'est conservée.

CREATE TABLE IF NOT EXISTS monde_passive_transitions (
    user_id TEXT NOT NULL,
    domain TEXT NOT NULL,
    pred TEXT NOT NULL,
    args_key TEXT NOT NULL,
    from_val TEXT NOT NULL,
    to_val TEXT NOT NULL,
    dt_bucket TEXT NOT NULL,
    n DOUBLE PRECISION NOT NULL DEFAULT 0,
    last_at DOUBLE PRECISION NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, domain, pred, args_key, from_val, to_val, dt_bucket)
);

CREATE TABLE IF NOT EXISTS monde_passive_drift (
    user_id TEXT NOT NULL,
    slot TEXT NOT NULL,
    n DOUBLE PRECISION NOT NULL DEFAULT 0,
    mean_rate DOUBLE PRECISION NOT NULL DEFAULT 0,
    m2 DOUBLE PRECISION NOT NULL DEFAULT 0,
    last_value DOUBLE PRECISION NOT NULL DEFAULT 0,
    last_at DOUBLE PRECISION NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, slot)
);
