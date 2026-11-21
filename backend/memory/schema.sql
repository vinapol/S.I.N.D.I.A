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
    confiance REAL NOT NULL DEFAULT 1.0 CHECK (confiance >= 0.0 AND confiance <= 1.0)
);
-- Rendu n'affecte pas les lectures existantes (fenêtre par défaut = maintenant)
CREATE INDEX IF NOT EXISTS facts_user_valid_idx ON facts (user_id, valid_from);
-- A ⊆ B
CREATE TABLE IF NOT EXISTS relation_subsets (
    user_id TEXT NOT NULL,
    child TEXT NOT NULL,
    parent TEXT NOT NULL,
    PRIMARY KEY (user_id, child, parent)
);
-- x ∈ A
CREATE TABLE IF NOT EXISTS relation_instances (
    user_id TEXT NOT NULL,
    element TEXT NOT NULL,
    set_name TEXT NOT NULL,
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
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS conversations_user_updated_idx
    ON conversations (user_id, updated_at DESC);
