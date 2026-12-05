-- H4 : version de jeton + liste de révocation (logout / rotation)
-- token_version démarre à 1 pour invalider les jetons legacy (sans jti/ver).
ALTER TABLE auth_users
    ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1;

UPDATE auth_users
SET token_version = 1
WHERE COALESCE(token_version, 0) < 1;

CREATE TABLE IF NOT EXISTS auth_token_revoke (
    jti TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS auth_token_revoke_expires_idx
    ON auth_token_revoke (expires_at);
