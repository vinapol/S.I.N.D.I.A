"""Handler `DELETE /causality/{regle_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_rule_delete(regle_id: str, user_id: str = DEFAULT_USER_ID):
    return causality_engine.supprimer_regle(user_id=user_id, regle_id=regle_id)
