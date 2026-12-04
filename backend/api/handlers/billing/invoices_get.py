"""Handler `GET /invoices/{invoice_number}`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def invoices_get(invoice_number: str, user_id: str = DEFAULT_USER_ID):
    from memory.invoices import get_invoice

    return get_invoice(user_id=user_id, invoice_number=invoice_number)
