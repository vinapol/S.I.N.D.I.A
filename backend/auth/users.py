"""Utilisateurs auth (Postgres)."""

from __future__ import annotations

from typing import Any

from auth.config import BOOTSTRAP_PASSWORD, BOOTSTRAP_USER
from auth.passwords import hash_password, verify_password
from db import get_connection

# Hash scrypt fixe : égalise le timing quand le compte est inconnu.
_DUMMY_PASSWORD_HASH = (
    "scrypt$"
    "00112233445566778899aabbccddeeff$"
    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
)


def ensure_schema(conn: Any | None = None) -> None:
    own = conn is None
    if own:
        conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_users (
                user_id TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                active BOOLEAN NOT NULL DEFAULT TRUE,
                token_version INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_login_at TIMESTAMPTZ
            )
            """
        )
        conn.execute(
            """
            ALTER TABLE auth_users
            ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1
            """
        )
        conn.execute(
            """
            UPDATE auth_users
            SET token_version = 1
            WHERE COALESCE(token_version, 0) < 1
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_token_revoke (
                jti TEXT PRIMARY KEY,
                expires_at TIMESTAMPTZ NOT NULL
            )
            """
        )
        if own:
            conn.commit()
    finally:
        if own:
            conn.close()


def get_user(user_id: str) -> dict | None:
    conn = get_connection()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT user_id, password_hash, display_name, active,
                   COALESCE(token_version, 0) AS token_version,
                   created_at, last_login_at
            FROM auth_users WHERE user_id = %s
            """,
            (user_id,),
        ).fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        conn.close()


def bump_token_version(user_id: str) -> int | None:
    """Invalide tous les jetons du compte (logout global / change password)."""
    uid = (user_id or "").strip()
    if not uid:
        return None
    conn = get_connection()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE auth_users
            SET token_version = COALESCE(token_version, 0) + 1
            WHERE user_id = %s
            RETURNING token_version
            """,
            (uid,),
        ).fetchone()
        conn.commit()
        if not row:
            return None
        return int(row["token_version"] if isinstance(row, dict) else row[0])
    except Exception:
        conn.rollback()
        return None
    finally:
        conn.close()


def count_users() -> int:
    conn = get_connection()
    try:
        ensure_schema(conn)
        row = conn.execute("SELECT COUNT(*) AS n FROM auth_users").fetchone()
        return int(row["n"] if isinstance(row, dict) else (row[0] if row else 0))
    except Exception:
        return 0
    finally:
        conn.close()


def create_user(
    user_id: str,
    password: str,
    *,
    display_name: str = "",
) -> dict:
    from core.identity import is_valid_user_id

    uid = (user_id or "").strip()
    if not is_valid_user_id(uid):
        return {
            "ok": False,
            "error": "user_id invalide (1–64: lettres, chiffres, . _ @ + -)",
        }
    if len(password or "") < 8:
        return {"ok": False, "error": "user_id ou mot de passe trop court (min 8)"}
    conn = get_connection()
    try:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO auth_users (user_id, password_hash, display_name)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id) DO NOTHING
            """,
            (uid, hash_password(password), display_name or uid),
        )
        conn.commit()
        row = conn.execute(
            "SELECT user_id FROM auth_users WHERE user_id = %s", (uid,)
        ).fetchone()
        if not row:
            return {"ok": False, "error": "utilisateur déjà existant"}
        return {"ok": True, "user_id": uid}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def authenticate(user_id: str, password: str) -> dict | None:
    uid = (user_id or "").strip()
    user = get_user(uid) if uid else None
    if not user or not user.get("active"):
        # Même coût scrypt qu'un compte réel (anti-énumération par timing).
        verify_password(password or "", _DUMMY_PASSWORD_HASH)
        return None
    if not verify_password(password or "", user.get("password_hash") or ""):
        return None
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE auth_users SET last_login_at = CURRENT_TIMESTAMP
            WHERE user_id = %s
            """,
            (uid,),
        )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()
    return {
        "user_id": user["user_id"],
        "display_name": user.get("display_name") or user["user_id"],
    }


def change_password(user_id: str, old_password: str, new_password: str) -> dict:
    if len(new_password or "") < 8:
        return {"ok": False, "error": "nouveau mot de passe trop court (min 8)"}
    user = get_user(user_id)
    if not user or not verify_password(old_password or "", user.get("password_hash") or ""):
        return {"ok": False, "error": "mot de passe actuel incorrect"}
    conn = get_connection()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE auth_users
            SET password_hash = %s,
                token_version = COALESCE(token_version, 0) + 1
            WHERE user_id = %s
            RETURNING token_version
            """,
            (hash_password(new_password), user_id),
        ).fetchone()
        conn.commit()
        ver = int(row["token_version"] if isinstance(row, dict) else row[0]) if row else None
        return {"ok": True, "token_version": ver}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def bootstrap_users() -> dict:
    """Crée le compte bootstrap si table vide + AUTH_BOOTSTRAP_PASSWORD défini."""
    ensure_schema()
    n = count_users()
    if n > 0:
        return {"ok": True, "users": n, "created": False}
    if not BOOTSTRAP_PASSWORD:
        return {
            "ok": False,
            "users": 0,
            "created": False,
            "error": (
                "Aucun utilisateur — définir AUTH_BOOTSTRAP_PASSWORD "
                "(min 8 car.) dans backend/.env puis redémarrer."
            ),
        }
    if len(BOOTSTRAP_PASSWORD) < 8:
        return {
            "ok": False,
            "users": 0,
            "created": False,
            "error": "AUTH_BOOTSTRAP_PASSWORD trop court (min 8)",
        }
    res = create_user(BOOTSTRAP_USER, BOOTSTRAP_PASSWORD, display_name=BOOTSTRAP_USER)
    return {
        "ok": bool(res.get("ok")),
        "users": 1 if res.get("ok") else 0,
        "created": bool(res.get("ok")),
        "user_id": BOOTSTRAP_USER if res.get("ok") else None,
        "error": res.get("error"),
    }
