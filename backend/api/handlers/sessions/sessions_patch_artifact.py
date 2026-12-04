"""Handler `POST /sessions/{session_id}/patch-artifact`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def sessions_patch_artifact(session_id: str, body: SessionPatchArtifact):
    """Remplace le corps d'un fence dans l'historique (édition Workspace)."""
    from session.history import patch_artifact_from_session

    return patch_artifact_from_session(
        session_id,
        lang=body.lang,
        old_body=body.old_body,
        new_body=body.new_body,
        user_id=body.user_id,
    )
