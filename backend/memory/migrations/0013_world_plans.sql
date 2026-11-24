-- Phase 15 — plans courts (HITL) issus du simulateur / errance
CREATE TABLE IF NOT EXISTS world_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    goal TEXT NOT NULL,
    scenario TEXT NOT NULL DEFAULT 'organisation'
        CHECK (scenario IN ('machine', 'code', 'mixte', 'organisation', 'mail', 'prospection')),
    steps JSONB NOT NULL DEFAULT '[]'::jsonb,
    simulation JSONB,
    statut TEXT NOT NULL DEFAULT 'pending'
        CHECK (statut IN ('pending', 'accepted', 'rejected', 'executed')),
    source TEXT NOT NULL DEFAULT 'plan:v1',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS world_plans_user_statut_idx
    ON world_plans (user_id, statut, created_at DESC);
