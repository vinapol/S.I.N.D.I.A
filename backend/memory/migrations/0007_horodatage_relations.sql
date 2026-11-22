-- Migration 0007 — horodatage des relations du graphe
-- Les tables relation_* n'avaient aucune trace de temps : impossible de
-- savoir depuis quand une relation est vraie. On pose created_at (heure
-- d'insertion) ; les lignes antérieures prennent l'heure de la migration.
-- La mémoire des faits (facts) garde ses propres valid_from/valid_until :
-- les relations du graphe restent intemporelles logiquement, on trace
-- seulement l'acquisition.

ALTER TABLE relation_subsets      ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
ALTER TABLE relation_instances    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
ALTER TABLE relation_set_ops      ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
ALTER TABLE relation_decls        ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
ALTER TABLE relation_pairs        ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
ALTER TABLE relation_negatives    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
ALTER TABLE relation_rules        ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
ALTER TABLE relation_tool_triggers ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT now();
