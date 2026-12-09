-- Données sensibles : force LLM local (Ollama) même si LLM_PROVIDER=openai_compat
ALTER TABLE code_projects
    ADD COLUMN IF NOT EXISTS sensitive_data BOOLEAN NOT NULL DEFAULT FALSE;

-- Projet Pro « Recherche contrat » : sensible par défaut
UPDATE code_projects
SET sensitive_data = TRUE
WHERE kind = 'pro'
  AND lower(name) = lower('Recherche contrat');
