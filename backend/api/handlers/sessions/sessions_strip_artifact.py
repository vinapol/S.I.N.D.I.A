"""Handler `POST /sessions/{session_id}/strip-artifact`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def sessions_strip_artifact(session_id: str, body: SessionStripArtifact):
    """Supprime un fence (mail/code/doc) de l'historique de conversation."""
    from session.history import strip_artifact_from_session

    return strip_artifact_from_session(
        session_id,
        lang=body.lang,
        body=body.body,
        user_id=body.user_id,
        clear_mail_draft=body.clear_mail_draft,
    )
