"""Handler `POST /assist/digest/evening`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_digest_evening(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Résumé du soir (plans ouverts + faits récents)."""
    from world.digest import run_evening_digest

    return run_evening_digest(user_id, force=force)
