"""Handler `GET /assist/digest/status`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def assist_digest_status(user_id: str = DEFAULT_USER_ID):
    """Dernière run digest matin/soir + config scheduler."""
    from world.digest import status as digest_status

    return digest_status(user_id)
