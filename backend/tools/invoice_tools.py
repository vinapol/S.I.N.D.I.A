"""Tools factures — liste / lecture registre."""

from __future__ import annotations

from memory.invoices import get_invoice, list_invoices
from core.identity import DEFAULT_USER_ID


def list_invoices_tool(
    user_id: str = DEFAULT_USER_ID,
    client: str | None = None,
    limit: int = 50,
) -> dict:
    return list_invoices(user_id, client=client, limit=limit)


def get_invoice_tool(
    user_id: str = DEFAULT_USER_ID,
    invoice_number: str | None = None,
    invoice_id: str | None = None,
    query: str | None = None,
) -> dict:
    num = invoice_number or (query.strip() if query else None)
    return get_invoice(user_id, invoice_number=num, invoice_id=invoice_id)
