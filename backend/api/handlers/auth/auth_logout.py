"""Handler `POST /auth/logout`."""
from __future__ import annotations

from fastapi import HTTPException, Request, Response

from api._deps import *  # noqa: F403


def auth_logout(request: Request, response: Response):
    from auth.config import COOKIE_NAME, COOKIE_SAMESITE, COOKIE_SECURE
    from auth.middleware import extract_token
    from auth.revoke import RevokeStoreError, revoke_jti
    from auth.tokens import verify_token

    raw = extract_token(request)
    if raw:
        # Ne pas exiger active_user ici : on révoque même un jeton « zombie »
        # encore signé, pour qu'il ne revive pas après un bump partiel.
        payload = verify_token(raw, require_active_user=False)
        if payload and payload.get("jti") and payload.get("exp"):
            try:
                revoke_jti(str(payload["jti"]), float(payload["exp"]))
            except RevokeStoreError as exc:
                raise HTTPException(
                    status_code=503,
                    detail=str(exc) or "révocation indisponible",
                ) from exc

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        httponly=True,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
    )
    return {"ok": True}
