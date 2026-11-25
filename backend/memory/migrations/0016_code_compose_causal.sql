-- Migration 0016 — Causalité d'assemblage : A ⊕ B ⇒ C (snippets prouvés).
-- Hypothèse LLM + preuve sandbox → recette acceptée (réutilisable).

CREATE TABLE IF NOT EXISTS code_compose_recipes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    snippet_a UUID NOT NULL,
    snippet_b UUID NOT NULL,
    langage TEXT NOT NULL DEFAULT 'python',
    hypothesis TEXT NOT NULL DEFAULT '',
    assertions TEXT NOT NULL DEFAULT '',
    glue_code TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT 'pending'
        CHECK (verdict IN ('pending', 'passed', 'failed', 'skipped')),
    tentatives INT NOT NULL DEFAULT 0 CHECK (tentatives >= 0),
    erreur TEXT,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected')),
    occurrences INT NOT NULL DEFAULT 1 CHECK (occurrences >= 1),
    source TEXT NOT NULL DEFAULT 'learn:compose',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS code_compose_recipes_user_statut_idx
    ON code_compose_recipes (user_id, statut, verdict);

CREATE INDEX IF NOT EXISTS code_compose_recipes_pair_idx
    ON code_compose_recipes (user_id, snippet_a, snippet_b);

CREATE UNIQUE INDEX IF NOT EXISTS code_compose_recipes_pair_hyp_idx
    ON code_compose_recipes (user_id, snippet_a, snippet_b, md5(hypothesis))
    WHERE statut <> 'rejected';
