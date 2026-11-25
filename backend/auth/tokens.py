"""Jetons signés HMAC (sans dépendance JWT)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from auth.config import TOKEN_TTL_S, get_secret


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def issue_token(user_id: str, *, ttl_s: int | None = None) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + int(ttl_s if ttl_s is not None else TOKEN_TTL_S),
    }
    body = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64url(
        hmac.new(get_secret().encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{body}.{sig}"


def verify_token(token: str) -> dict[str, Any] | None:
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
    exp = int(payload.get("exp") or 0)
    if exp < int(time.time()):
        return None
    sub = str(payload.get("sub") or "").strip()
    if not sub:
        return None
    return {"user_id": sub, "exp": exp, "iat": payload.get("iat")}
