-- Plan en cours d'exécution (après accept, avant executed/accepted final)
ALTER TABLE world_plans
    DROP CONSTRAINT IF EXISTS world_plans_statut_check;

ALTER TABLE world_plans
    ADD CONSTRAINT world_plans_statut_check
    CHECK (statut IN ('pending', 'running', 'accepted', 'rejected', 'executed'));
