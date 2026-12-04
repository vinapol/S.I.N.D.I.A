-- Ancrage obligatoire fait mémoire ↔ élément / arête du graphe.
-- Source de vérité = graphe ; facts = projection textuelle liée.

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
