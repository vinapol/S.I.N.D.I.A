"""``GET /ide/preview/{slug}/{path}`` — dist/ en lecture seule, auth + CSP."""
from __future__ import annotations

from fastapi import HTTPException, Query
from fastapi.responses import FileResponse

from api.handlers.ide.ide_approvals import resolve_user_id
from ide.paths import PathError, set_active_user_id, reset_active_user_id
from ide.preview_ops import PREVIEW_CSP, resolve_dist_file


def ide_preview(
    slug: str,
    path: str = "",
    user_id: str | None = Query(default=None),
):
    uid = resolve_user_id(user_id)
    token = set_active_user_id(uid)
    try:
        try:
            target = resolve_dist_file(slug, path or "index.html")
        except PathError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        reset_active_user_id(token)
    return FileResponse(
        target,
        headers={
            "Content-Security-Policy": PREVIEW_CSP,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
