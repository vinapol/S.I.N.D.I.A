"""Handler `GET /documents/structured/templates`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def documents_structured_templates():
    from documents.structured import list_structured_templates

    return list_structured_templates()
