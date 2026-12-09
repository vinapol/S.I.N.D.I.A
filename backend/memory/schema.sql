CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Fait universel ; la validité temporelle distingue l'assertion (valide de… à…,
-- NULL = sans fin) de l'événement (fenêtre nulle ou brève). La source et la
-- confiance alimentent la révision de croyances (Phase 2 du plan world model).
CREATE TABLE IF NOT EXISTS facts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    content TEXT NOT NULL,
    tags TEXT[],
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    user_id TEXT,
    valid_from TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    valid_until TIMESTAMP,
    source TEXT NOT NULL DEFAULT 'user',
    confiance REAL NOT NULL DEFAULT 1.0 CHECK (confiance >= 0.0 AND confiance <= 1.0),
    -- Phase 2 : les deux faits rivaux coexistent, flag posés par detect_conflit
    conflit BOOLEAN NOT NULL DEFAULT FALSE
);
-- Rendu n'affecte pas les lectures existantes (fenêtre par défaut = maintenant)
CREATE INDEX IF NOT EXISTS facts_user_valid_idx ON facts (user_id, valid_from);

-- Phase 2 — révision de croyances : une source = un canal déclaratif
-- (user|doc|web|mcp|capteur|inference, suffixé si besoin : « capteur:sysmon »).
-- Trancher un conflit abaisse la confiance de la source perdante.
CREATE TABLE IF NOT EXISTS sources (
    source        TEXT PRIMARY KEY,
    confiance     REAL NOT NULL DEFAULT 1.0 CHECK (confiance >= 0.0 AND confiance <= 1.0),
    derniere_vue  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- A ⊆ B
CREATE TABLE IF NOT EXISTS relation_subsets (
    user_id TEXT NOT NULL,
    child TEXT NOT NULL,
    parent TEXT NOT NULL,
    PRIMARY KEY (user_id, child, parent)
);
-- x ∈ A (poids = force d'appartenance, apprentissage mail / feedback)
CREATE TABLE IF NOT EXISTS relation_instances (
    user_id TEXT NOT NULL,
    element TEXT NOT NULL,
    set_name TEXT NOT NULL,
    poids REAL NOT NULL DEFAULT 1.0 CHECK (poids >= 0.0 AND poids <= 10.0),
    media_uri TEXT,
    obs_id TEXT,
    PRIMARY KEY (user_id, element, set_name)
);

-- C = A op B  (op ∈ union|intersection|difference|product)
CREATE TABLE IF NOT EXISTS relation_set_ops (
    user_id TEXT NOT NULL,
    result TEXT NOT NULL,
    op TEXT NOT NULL,
    left_set TEXT NOT NULL,
    right_set TEXT NOT NULL,
    PRIMARY KEY (user_id, result)
);

-- R ⊆ A × B
CREATE TABLE IF NOT EXISTS relation_decls (
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    domain TEXT NOT NULL,
    codomain TEXT NOT NULL,
    PRIMARY KEY (user_id, name)
);

-- (a, b) ∈ R
CREATE TABLE IF NOT EXISTS relation_pairs (
    user_id TEXT NOT NULL,
    rel_name TEXT NOT NULL,
    left_el TEXT NOT NULL,
    right_el TEXT NOT NULL,
    PRIMARY KEY (user_id, rel_name, left_el, right_el)
);

-- Règle si/alors : x ∈ cond ⇒ x ∈ concl, sauf si x ∈ exception ('' = sans exception)
CREATE TABLE IF NOT EXISTS relation_rules (
    user_id TEXT NOT NULL,
    condition TEXT NOT NULL,
    conclusion TEXT NOT NULL,
    exception TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, condition, conclusion, exception)
);

-- Négation explicite : kind ∈ not_instance (x ∉ A) | not_subset (A ⊄ B)
CREATE TABLE IF NOT EXISTS relation_negatives (
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    left_el TEXT NOT NULL,
    right_el TEXT NOT NULL,
    PRIMARY KEY (user_id, kind, left_el, right_el)
);

-- Déclencheurs d'outils : « quand on parle de condition → tool_name utilisable »
CREATE TABLE IF NOT EXISTS relation_tool_triggers (
    user_id TEXT NOT NULL,
    condition TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    PRIMARY KEY (user_id, condition, tool_name)
);

-- Documents uploadés (fichier disque + métadonnées / texte extrait)
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime_type TEXT,
    storage_path TEXT NOT NULL,
    text_content TEXT,
    byte_size INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS documents_user_id_idx ON documents (user_id);
CREATE INDEX IF NOT EXISTS documents_title_idx ON documents (user_id, title);

-- Conversations (historique chat persisté)
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT 'Nouvelle conversation',
    turns JSONB NOT NULL DEFAULT '[]'::jsonb,
    project_id UUID,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS conversations_user_updated_idx
    ON conversations (user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS conversations_user_project_updated_idx
    ON conversations (user_id, project_id, updated_at DESC);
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
    support INT NOT NULL DEFAULT 1 CHECK (support >= 1),
    auto_accepted BOOLEAN NOT NULL DEFAULT FALSE,
    media_uri TEXT,
    obs_id TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS relation_candidates_user_statut_idx
    ON relation_candidates (user_id, statut);
CREATE UNIQUE INDEX IF NOT EXISTS relation_candidates_uniques_idx
    ON relation_candidates (user_id, kind, gauche, rel, droite, statut);
CREATE INDEX IF NOT EXISTS relation_candidates_auto_idx
    ON relation_candidates (user_id, auto_accepted, statut)
    WHERE auto_accepted = TRUE;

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

-- Migration 0008 — Phase 7 : candidates causales apprises des mesures.
-- Le watcher apprend « anomalie de A → anomalie de B dans X s » sur la table
-- mesures ; rien n'entre dans causal_rules sans validation humaine (Phase 2bis).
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
    auto_accepted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS causal_candidates_user_statut_idx
    ON causal_candidates (user_id, statut);
CREATE UNIQUE INDEX IF NOT EXISTS causal_candidates_paire_statut_idx
    ON causal_candidates (user_id, metrique_a, metrique_b, statut);
CREATE INDEX IF NOT EXISTS causal_candidates_auto_idx
    ON causal_candidates (user_id, auto_accepted, statut)
    WHERE auto_accepted = TRUE;

-- Migration 0009 — Phase 8 : temps propre et événements.
-- events = observations ponctuelles datées (anomalies capteurs, événements de
-- règles causales) — les faits universels restent dans facts.
CREATE TABLE IF NOT EXISTS events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,               -- capteur → sindia-system ; règles → user
    contenu TEXT NOT NULL,
    source TEXT NOT NULL,                -- capteur:machine / inference:regle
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

-- Agrégats horaires des mesures : survivent à la purge des mesures brutes.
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

-- Migration 0010 — Niveau 2 : snippets de code validés par exécution.
CREATE TABLE IF NOT EXISTS code_snippets (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     TEXT        NOT NULL,
    langage     TEXT        NOT NULL DEFAULT 'python',
    sujet       TEXT        NOT NULL,
    description TEXT        NOT NULL,
    code        TEXT        NOT NULL,
    verdict     TEXT        NOT NULL
                CHECK (verdict IN ('passed', 'failed', 'skipped')),
    erreur      TEXT,
    tentatives  INT         NOT NULL DEFAULT 1,
    source      TEXT        NOT NULL DEFAULT 'exploration:level2',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_code_snippets_user_sujet
    ON code_snippets (user_id, sujet);

CREATE INDEX IF NOT EXISTS idx_code_snippets_verdict
    ON code_snippets (verdict, user_id);

CREATE TABLE IF NOT EXISTS code_challenges (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    sujet       TEXT        NOT NULL,
    description TEXT        NOT NULL,
    assertions  TEXT        NOT NULL,
    difficulte  INT         NOT NULL DEFAULT 1 CHECK (difficulte BETWEEN 1 AND 5),
    statut      TEXT        NOT NULL DEFAULT 'pending'
                CHECK (statut IN ('pending', 'passed', 'failed', 'skipped')),
    tentatives  INT         NOT NULL DEFAULT 0,
    snippet_id  UUID        REFERENCES code_snippets(id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    langage     TEXT        NOT NULL DEFAULT 'python',
    pack        TEXT        NOT NULL DEFAULT 'builtin',
    slug        TEXT,
    project_agnostic BOOLEAN NOT NULL DEFAULT TRUE,
    tags        TEXT[]      NOT NULL DEFAULT '{}',
    source_project_id UUID
);

CREATE INDEX IF NOT EXISTS idx_code_challenges_statut
    ON code_challenges (statut);

CREATE UNIQUE INDEX IF NOT EXISTS idx_code_challenges_slug
    ON code_challenges (slug) WHERE slug IS NOT NULL;

CREATE TABLE IF NOT EXISTS code_projects (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         TEXT NOT NULL,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL DEFAULT 'code'
                    CHECK (kind IN ('pro', 'code')),
    description     TEXT,
    root_path       TEXT,
    stack           TEXT NOT NULL DEFAULT 'fullstack'
                    CHECK (stack IN ('python', 'react', 'fullstack')),
    targets         TEXT[] NOT NULL DEFAULT '{}',
    test_cmd        TEXT,
    lint_cmd        TEXT,
    ignore_globs    TEXT[] NOT NULL DEFAULT '{}',
    active          BOOLEAN NOT NULL DEFAULT FALSE,
    remote_provider TEXT
                    CHECK (remote_provider IS NULL OR remote_provider IN ('github', 'gitlab')),
    remote_url      TEXT,
    default_branch  TEXT NOT NULL DEFAULT 'main',
    clone_path      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_code_projects_user ON code_projects (user_id);
CREATE INDEX IF NOT EXISTS idx_code_projects_user_kind ON code_projects (user_id, kind);
CREATE INDEX IF NOT EXISTS idx_code_projects_user_active ON code_projects (user_id, active);

CREATE TABLE IF NOT EXISTS code_challenge_daily (
    user_id     TEXT NOT NULL,
    day         DATE NOT NULL DEFAULT CURRENT_DATE,
    count       INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);

-- Migration 0011 — Phase 10 : propositions de consolidation (HITL).
CREATE TABLE IF NOT EXISTS consolidation_proposals (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     TEXT        NOT NULL,
    kind        TEXT        NOT NULL
                CHECK (kind IN ('dedup_retract', 'symbol_merge')),
    fingerprint TEXT        NOT NULL,
    payload     JSONB       NOT NULL DEFAULT '{}',
    statut      TEXT        NOT NULL DEFAULT 'pending'
                CHECK (statut IN ('pending', 'accepted', 'rejected')),
    source      TEXT        NOT NULL DEFAULT 'consolidation',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, fingerprint)
);

CREATE INDEX IF NOT EXISTS idx_consolidation_proposals_user_statut
    ON consolidation_proposals (user_id, statut);

-- Migration 0013 — Phase 15 : plans courts HITL
CREATE TABLE IF NOT EXISTS world_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    goal TEXT NOT NULL,
    scenario TEXT NOT NULL DEFAULT 'organisation'
        CHECK (scenario IN ('machine', 'code', 'mixte', 'organisation', 'mail', 'prospection')),
    steps JSONB NOT NULL DEFAULT '[]'::jsonb,
    simulation JSONB,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'running', 'accepted', 'rejected', 'executed')),
    source TEXT NOT NULL DEFAULT 'plan:v1',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS world_plans_user_statut_idx
    ON world_plans (user_id, statut, created_at DESC);

-- Migration 0017 — triage mails pub / utiles
CREATE TABLE IF NOT EXISTS mail_triage (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    gmail_id TEXT NOT NULL,
    thread_id TEXT,
    from_addr TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    guess TEXT NOT NULL DEFAULT 'incertain'
        CHECK (guess IN ('promo', 'utile', 'incertain')),
    score REAL NOT NULL DEFAULT 0,
    reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    label_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected', 'applied', 'skipped')),
    plan_id UUID,
    batch_id TEXT,
    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ,
    UNIQUE (user_id, gmail_id)
);
CREATE INDEX IF NOT EXISTS mail_triage_user_statut_idx
    ON mail_triage (user_id, statut, created_at DESC);
CREATE INDEX IF NOT EXISTS mail_triage_batch_idx
    ON mail_triage (user_id, batch_id);

-- Migration 0018 — authentification
CREATE TABLE IF NOT EXISTS auth_users (
    user_id TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    token_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS auth_token_revoke (
    jti TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);

-- Migration 0026 — registre factures
CREATE TABLE IF NOT EXISTS invoice_sequences (
    user_id TEXT NOT NULL,
    period TEXT NOT NULL,
    last_seq INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, period)
);
CREATE TABLE IF NOT EXISTS invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    invoice_number TEXT NOT NULL,
    client_name TEXT NOT NULL,
    client_siren TEXT,
    client_tva TEXT,
    client_address TEXT,
    issuer_name TEXT,
    issuer_siren TEXT,
    issuer_siret TEXT,
    issuer_address TEXT,
    issue_date DATE NOT NULL DEFAULT CURRENT_DATE,
    service_date DATE,
    due_date DATE,
    total_ht NUMERIC(12, 2) NOT NULL DEFAULT 0,
    total_tva NUMERIC(12, 2) NOT NULL DEFAULT 0,
    total_ttc NUMERIC(12, 2) NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'EUR',
    description TEXT,
    lines JSONB NOT NULL DEFAULT '[]'::jsonb,
    media_uri TEXT,
    document_id UUID,
    sha256 TEXT,
    status TEXT NOT NULL DEFAULT 'archived'
        CHECK (status IN ('draft', 'archived', 'cancelled', 'paid')),
    franchise_293b BOOLEAN NOT NULL DEFAULT FALSE,
    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, invoice_number)
);
CREATE INDEX IF NOT EXISTS invoices_user_created_idx
    ON invoices (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS invoices_user_client_idx
    ON invoices (user_id, client_name);
CREATE INDEX IF NOT EXISTS invoices_user_number_idx
    ON invoices (user_id, invoice_number);

-- Migration 0027 — P1 DigitalState snapshots (audit TTL)
CREATE TABLE IF NOT EXISTS digital_state_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    schema_version INT NOT NULL DEFAULT 1,
    t TIMESTAMPTZ NOT NULL,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    slot_vector JSONB NOT NULL DEFAULT '[]'::jsonb,
    state JSONB NOT NULL,
    source TEXT NOT NULL DEFAULT 'perception:tick',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS digital_state_snapshots_user_t_idx
    ON digital_state_snapshots (user_id, t DESC);
CREATE INDEX IF NOT EXISTS digital_state_snapshots_created_idx
    ON digital_state_snapshots (created_at);

-- Migration 0028 — propositions d'actions du monde commun (HITL)
CREATE TABLE IF NOT EXISTS monde_proposals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected')),
    name TEXT NOT NULL,
    preconditions JSONB NOT NULL DEFAULT '[]'::jsonb,
    add_effects JSONB NOT NULL DEFAULT '[]'::jsonb,
    delete_effects JSONB NOT NULL DEFAULT '[]'::jsonb,
    summary TEXT NOT NULL DEFAULT '',
    symbolic JSONB NOT NULL DEFAULT '{}'::jsonb,
    execution JSONB NOT NULL DEFAULT '{}'::jsonb,
    outcome JSONB,
    prediction JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ
);
-- Migration 0031 — prédiction avant approbation (bases déjà créées)
ALTER TABLE monde_proposals ADD COLUMN IF NOT EXISTS prediction JSONB;
CREATE INDEX IF NOT EXISTS monde_proposals_user_statut_idx
    ON monde_proposals (user_id, statut, created_at);

-- Migration 0032 — statistiques par action (modèle, exécution, préférence)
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

-- Migration 0033 — essais et paramètres de seuil (modèles d'action)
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

-- Migration 0034 — transitions passives (sans action SINDIA)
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

-- Migration 0030 — ancrage fait ↔ graphe (projection mémoire)
CREATE TABLE IF NOT EXISTS fact_graph_links (
    fact_id UUID NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (kind IN ('subset', 'instance', 'pair', 'symbol')),
    gauche TEXT NOT NULL DEFAULT '',
    rel TEXT NOT NULL DEFAULT '',
    droite TEXT NOT NULL DEFAULT '',
    via TEXT NOT NULL DEFAULT 'extract'
        CHECK (via IN ('extract', 'accept', 'fallback', 'backfill', 'candidate')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (fact_id, kind, gauche, rel, droite)
);
CREATE INDEX IF NOT EXISTS fact_graph_links_user_idx
    ON fact_graph_links (user_id);
CREATE INDEX IF NOT EXISTS fact_graph_links_symbol_idx
    ON fact_graph_links (user_id, gauche)
    WHERE kind = 'symbol';

-- Migration 0036 — télémétrie de soi (S1)
CREATE TABLE IF NOT EXISTS self_traces (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    step TEXT NOT NULL,
    latency_ms DOUBLE PRECISION,
    outcome_class TEXT,
    module TEXT,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    source TEXT NOT NULL DEFAULT 'telemetry',
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.85,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ttl_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS self_traces_user_obs_idx
    ON self_traces (user_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS self_traces_ttl_idx
    ON self_traces (ttl_at);
CREATE INDEX IF NOT EXISTS self_traces_user_module_idx
    ON self_traces (user_id, module);

-- Migration 0037 — registre des faiblesses (S3)
CREATE TABLE IF NOT EXISTS faiblesses (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    module TEXT NOT NULL,
    symptom TEXT NOT NULL,
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    frequency DOUBLE PRECISION NOT NULL DEFAULT 1,
    impact DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    hypothesis TEXT,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.4,
    statut TEXT NOT NULL DEFAULT 'ouverte'
        CHECK (statut IN ('ouverte', 'etudiee', 'proposee', 'corrigee', 'verifiee')),
    pr_number INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS faiblesses_user_statut_idx
    ON faiblesses (user_id, statut);
CREATE INDEX IF NOT EXISTS faiblesses_user_module_idx
    ON faiblesses (user_id, module);

