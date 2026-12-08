"""``GET /ide/preview/{slug}/{path}`` — dist/ en lecture seule, auth + CSP."""
from __future__ import annotations

import mimetypes
import os

from fastapi import HTTPException
from fastapi.responses import Response

from ide.paths import PathError, reset_active_user_id, set_active_user_id, validate_slug
from ide.preview_ops import PREVIEW_ISOLATION_HEADERS, open_dist_file_fd


def _ide_user_from_token() -> str:
    """Identité uniquement depuis le jeton — jamais un query ``user_id``."""
    from fastapi import HTTPException as _HTTP

    try:
        import auth.bind_user as bu
        from auth.config import AUTH_ENABLED

        bound = bu.peek_bound_user()
        if bound and str(bound).strip():
            return str(bound).strip()
        if AUTH_ENABLED:
            raise _HTTP(status_code=401, detail="non authentifié")
    except _HTTP:
        raise
    except Exception as exc:
        from auth.config import AUTH_ENABLED

        if AUTH_ENABLED:
            raise _HTTP(status_code=401, detail="erreur d'authentification") from exc
        # Auth off : pas de query client — identité serveur seulement.
        from core.identity import DEFAULT_USER_ID

        return DEFAULT_USER_ID
    from core.identity import DEFAULT_USER_ID

    return DEFAULT_USER_ID


def ide_preview(slug: str, path: str = ""):
    from ide import config

    if not config.IDE_ENABLED:
        raise HTTPException(status_code=503, detail="IDE désactivé (IDE_ENABLED=0)")

    try:
        safe_slug = validate_slug(slug)
    except PathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    uid = _ide_user_from_token()
    token = set_active_user_id(uid)
    fd = -1
    try:
        try:
            fd, rel = open_dist_file_fd(safe_slug, path or "index.html")
            data = os.read(fd, 8 * 1024 * 1024)
        except PathError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
                fd = -1
    finally:
        reset_active_user_id(token)

    media, _ = mimetypes.guess_type(rel)
    return Response(
        content=data,
        media_type=media or "application/octet-stream",
        headers=dict(PREVIEW_ISOLATION_HEADERS),
    )
