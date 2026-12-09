"""Handler `POST /auth/logout`."""
from __future__ import annotations

import logging

from fastapi import Request, Response

from api._deps import *  # noqa: F403

log = logging.getLogger("sindia.auth.logout")


def auth_logout(request: Request, response: Response):
    from auth.config import COOKIE_NAME, COOKIE_SAMESITE, COOKIE_SECURE
    from auth.middleware import extract_token
    from auth.revoke import RevokeStoreError, revoke_jti
    from auth.tokens import verify_token

    persisted = False
    raw = extract_token(request)
    if raw:
        # Ne pas exiger active_user ici : on révoque même un jeton « zombie »
        # encore signé, pour qu'il ne revive pas après un bump partiel.
        payload = verify_token(raw, require_active_user=False)
        if payload and payload.get("jti") and payload.get("exp"):
            try:
                revoke_jti(str(payload["jti"]), float(payload["exp"]))
                persisted = True
            except RevokeStoreError as exc:
                # F14 : le cookie part quand même ; le jti est en cache local
                # (+ fichier de repli). Pas de 503 qui laisse la session active.
                log.warning("logout revoke partiel : %s", exc)
                persisted = False

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        httponly=True,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
    )
    return {"ok": True, "revoke_persisted": persisted}
