"""Handler `DELETE /documents/{document_id}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def documents_delete(document_id: str, user_id: str = DEFAULT_USER_ID):
    return delete_document(user_id=user_id, document_id=document_id)
