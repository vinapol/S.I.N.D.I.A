-- MVP-2.3-lite : ancrage observation caméra ↔ instance graphe.
-- media_uri / obs_id sur instances assertées + candidates HITL.

ALTER TABLE relation_instances
    ADD COLUMN IF NOT EXISTS media_uri TEXT,
    ADD COLUMN IF NOT EXISTS obs_id TEXT;

ALTER TABLE relation_candidates
    ADD COLUMN IF NOT EXISTS media_uri TEXT,
    ADD COLUMN IF NOT EXISTS obs_id TEXT;

CREATE INDEX IF NOT EXISTS relation_instances_obs_idx
    ON relation_instances (user_id, obs_id)
    WHERE obs_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS relation_instances_media_idx
    ON relation_instances (user_id, media_uri)
    WHERE media_uri IS NOT NULL;
