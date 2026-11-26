-- Poids sur l'appartenance element ∈ set_name (apprentissage mail triage).
-- Clamp applicatif [0, 10] ; défaut 1.0 pour les arêtes existantes.

ALTER TABLE relation_instances
    ADD COLUMN IF NOT EXISTS poids REAL NOT NULL DEFAULT 1.0
        CHECK (poids >= 0.0 AND poids <= 10.0);
