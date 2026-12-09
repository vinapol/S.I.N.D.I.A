-- sensitive_data redevient opt-in : ne plus forcer Ollama sur « Recherche contrat »
UPDATE code_projects
SET sensitive_data = FALSE
WHERE kind = 'pro'
  AND lower(name) = lower('Recherche contrat')
  AND sensitive_data = TRUE;
