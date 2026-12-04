"""Handler `POST /assist/codeur/suivi/{item_id}/close`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def assist_codeur_suivi_close(
    item_id: str,
    body: CodeurSuiviCloseBody | None = None,
):
    from world.slack_codeur import close_codeur_suivi

    reason = (body.reason if body else None) or "done"
    return close_codeur_suivi(item_id, reason=reason)
