"""Handler `GET /media/{path:path}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def media_file(path: str):
    """Sert MEDIA_PATH ; factures sous INVOICE_PATH (URI /media/invoices/…)."""
    from perception.vision import MEDIA_ROOT

    rel = (path or "").lstrip("/")
    if rel.startswith("invoices/"):
        from tools.generate_invoice import INVOICE_ROOT

        # invoices/{user}/… → INVOICE_ROOT/{user}/…
        sub = rel[len("invoices/") :]
        root = INVOICE_ROOT.resolve()
        target = (root / sub).resolve()
    else:
        root = MEDIA_ROOT.resolve()
        target = (root / rel).resolve()
    if not str(target).startswith(str(root)) or not target.is_file():
        raise HTTPException(status_code=404, detail="media introuvable")
    media_type = None
    if target.suffix.lower() == ".pdf":
        media_type = "application/pdf"
    return FileResponse(target, media_type=media_type)
