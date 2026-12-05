"""Jetons signés HMAC (sans dépendance JWT).

Payload : ``sub``, ``iat``, ``exp``, ``ver`` (token_version), ``jti``,
``orig_iat`` (premier login de la chaîne de refresh).

Les jetons legacy (sans ``jti`` / ``ver`` / ``orig_iat``) sont refusés.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from auth.config import TOKEN_ABSOLUTE_TTL_S, TOKEN_TTL_S, get_secret


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def issue_token(
    user_id: str,
    *,
    ttl_s: int | None = None,
    token_version: int | None = None,
    jti: str | None = None,
    orig_iat: int | None = None,
) -> str:
    uid = (user_id or "").strip()
    if not uid:
        raise ValueError("user_id requis")
    ver = token_version
    if ver is None:
        try:
            from auth.users import get_user

            user = get_user(uid)
            ver = int((user or {}).get("token_version") or 0)
        except Exception:
            ver = 0
    now = int(time.time())
    absolute = int(TOKEN_ABSOLUTE_TTL_S)
    root_iat = int(orig_iat) if orig_iat is not None else now
    # Ne jamais dépasser le plafond absolu depuis le premier login.
    hard_exp = root_iat + absolute
    soft_exp = now + int(ttl_s if ttl_s is not None else TOKEN_TTL_S)
    exp = min(soft_exp, hard_exp)
    if exp <= now:
        raise ValueError("session expirée (plafond absolu)")
    payload = {
        "sub": uid,
        "iat": now,
        "exp": exp,
        "ver": int(ver),
        "jti": (jti or secrets.token_urlsafe(18)).strip(),
        "orig_iat": root_iat,
    }
    body = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64url(
        hmac.new(get_secret().encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{body}.{sig}"


def verify_token(
    token: str,
    *,
    require_active_user: bool = True,
) -> dict[str, Any] | None:
    raw = (token or "").strip()
    if not raw or "." not in raw:
        return None
    body, sig = raw.rsplit(".", 1)
    expect = _b64url(
        hmac.new(get_secret().encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig, expect):
        return None
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    # Refuser les jetons pre-H4 (pas de jti / ver / orig_iat).
    if "jti" not in payload or "ver" not in payload or "orig_iat" not in payload:
        return None
    exp = int(payload.get("exp") or 0)
    now = int(time.time())
    if exp < now:
        return None
    sub = str(payload.get("sub") or "").strip()
    if not sub:
        return None
    jti = str(payload.get("jti") or "").strip()
    if not jti:
        return None
    try:
        ver = int(payload["ver"])
        orig_iat = int(payload["orig_iat"])
    except (TypeError, ValueError, KeyError):
        return None
    if orig_iat + int(TOKEN_ABSOLUTE_TTL_S) < now:
        return None

    try:
        from auth.revoke import is_revoked

        if is_revoked(jti):
            return None
    except Exception:
        # Fail-closed : impossible de vérifier la révocation → refuser.
        return None

    if require_active_user:
        try:
            from auth.users import get_user

            user = get_user(sub)
        except Exception:
            return None
        if not user or not user.get("active"):
            return None
        if int(user.get("token_version") or 0) != ver:
            return None

    return {
        "user_id": sub,
        "exp": exp,
        "iat": payload.get("iat"),
        "jti": jti,
        "ver": ver,
        "orig_iat": orig_iat,
    }
