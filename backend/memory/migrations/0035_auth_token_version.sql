-- H4 : version de jeton + liste de révocation (logout / rotation)
ALTER TABLE auth_users
    ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS auth_token_revoke (
    jti TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS auth_token_revoke_expires_idx
    ON auth_token_revoke (expires_at);
