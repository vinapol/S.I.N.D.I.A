"""Handler `GET /causality/manual`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403


def causality_manual_catalog():
    """Catalogue Phase 5 — règles manuelles (RAM / mails / agenda)."""
    from causality.manual_rules import list_manual_catalog

    return list_manual_catalog()
