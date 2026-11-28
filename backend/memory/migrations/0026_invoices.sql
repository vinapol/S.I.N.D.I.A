-- Migration 0026 — Registre factures (n° unique, références, archive).

CREATE TABLE IF NOT EXISTS invoice_sequences (
    user_id TEXT NOT NULL,
    period TEXT NOT NULL,
    last_seq INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, period)
);

CREATE TABLE IF NOT EXISTS invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    invoice_number TEXT NOT NULL,
    client_name TEXT NOT NULL,
    client_siren TEXT,
    client_tva TEXT,
    client_address TEXT,
    issuer_name TEXT,
    issuer_siren TEXT,
    issuer_siret TEXT,
    issuer_address TEXT,
    issue_date DATE NOT NULL DEFAULT CURRENT_DATE,
    service_date DATE,
    due_date DATE,
    total_ht NUMERIC(12, 2) NOT NULL DEFAULT 0,
    total_tva NUMERIC(12, 2) NOT NULL DEFAULT 0,
    total_ttc NUMERIC(12, 2) NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'EUR',
    description TEXT,
    lines JSONB NOT NULL DEFAULT '[]'::jsonb,
    media_uri TEXT,
    document_id UUID,
    sha256 TEXT,
    status TEXT NOT NULL DEFAULT 'archived'
        CHECK (status IN ('draft', 'archived', 'cancelled', 'paid')),
    franchise_293b BOOLEAN NOT NULL DEFAULT FALSE,
    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, invoice_number)
);

CREATE INDEX IF NOT EXISTS invoices_user_created_idx
    ON invoices (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS invoices_user_client_idx
    ON invoices (user_id, client_name);

CREATE INDEX IF NOT EXISTS invoices_user_number_idx
    ON invoices (user_id, invoice_number);
