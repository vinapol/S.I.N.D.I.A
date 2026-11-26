-- Migration 0021 — Règles de composition A ∪ B ⇒ C (poids).
-- Miroir SQL de ComposeUnion-[:IMPLIES]->Symbole (Neo4j).

CREATE TABLE IF NOT EXISTS relation_composes (
    user_id TEXT NOT NULL,
    left_el TEXT NOT NULL,
    right_el TEXT NOT NULL,
    result TEXT NOT NULL,
    poids DOUBLE PRECISION NOT NULL DEFAULT 1.0
        CHECK (poids >= 0 AND poids <= 10),
    recipe_id TEXT,
    source TEXT NOT NULL DEFAULT 'compose',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, left_el, right_el, result)
);

CREATE INDEX IF NOT EXISTS relation_composes_user_poids_idx
    ON relation_composes (user_id, poids DESC);

CREATE INDEX IF NOT EXISTS relation_composes_recipe_idx
    ON relation_composes (user_id, recipe_id)
    WHERE recipe_id IS NOT NULL;
