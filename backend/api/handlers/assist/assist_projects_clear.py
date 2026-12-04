"""Handler `POST /assist/projects/deactivate`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_projects_clear(user_id: str = DEFAULT_USER_ID):
    """Désélectionne le projet actif → historique de base.

    Deux chemins (deactivate + clear) : évite le 405 quand
    `/assist/projects/{project_id}` capture `clear` avant reload.
    """
    from session.projects import clear_active_project

    return clear_active_project(user_id)
