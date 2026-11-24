-- Phase 13 — HITL progressif : support + marqueur auto-accept
-- Les candidates redondantes (support ≥ N) avec source fiable et jamais
-- rejetées peuvent entrer dans le graphe sans clic humain (kill switch env).

ALTER TABLE relation_candidates
    ADD COLUMN IF NOT EXISTS support INT NOT NULL DEFAULT 1
        CHECK (support >= 1),
    ADD COLUMN IF NOT EXISTS auto_accepted BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE causal_candidates
    ADD COLUMN IF NOT EXISTS auto_accepted BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS relation_candidates_auto_idx
    ON relation_candidates (user_id, auto_accepted, statut)
    WHERE auto_accepted = TRUE;

CREATE INDEX IF NOT EXISTS causal_candidates_auto_idx
    ON causal_candidates (user_id, auto_accepted, statut)
    WHERE auto_accepted = TRUE;
