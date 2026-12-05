"""Tools factures — liste / lecture registre + cycle de vie."""

from __future__ import annotations

from memory.invoices import get_invoice, list_invoices
from core.identity import DEFAULT_USER_ID
from tools.invoice_lifecycle import (
    delete_invoice_draft,
    finalize_invoice_draft,
    generate_avoir,
    refuse_invoice_delete,
    send_invoice,
)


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


def finalize_invoice_draft_tool(
    user_id: str = DEFAULT_USER_ID,
    invoice_number: str | None = None,
    query: str | None = None,
    **extra,
) -> dict:
    return finalize_invoice_draft(
        user_id, invoice_number=invoice_number, query=query, **extra
    )


def generate_avoir_tool(
    user_id: str = DEFAULT_USER_ID,
    invoice_number: str | None = None,
    query: str | None = None,
    reason: str | None = None,
    content: str | None = None,
    **extra,
) -> dict:
    return generate_avoir(
        user_id,
        invoice_number=invoice_number,
        query=query,
        reason=reason,
        content=content,
        **extra,
    )


def send_invoice_tool(
    user_id: str = DEFAULT_USER_ID,
    invoice_number: str | None = None,
    to: str | None = None,
    subject: str | None = None,
    body: str | None = None,
    query: str | None = None,
    content: str | None = None,
    **extra,
) -> dict:
    # Ne jamais propager hitl_bypass depuis un payload outil / LLM (H2).
    extra.pop("hitl_bypass", None)
    return send_invoice(
        user_id,
        invoice_number=invoice_number,
        to=to,
        subject=subject,
        body=body,
        query=query,
        content=content,
        hitl_bypass=False,
        **extra,
    )


def delete_invoice_draft_tool(
    user_id: str = DEFAULT_USER_ID,
    invoice_number: str | None = None,
    query: str | None = None,
    content: str | None = None,
    **extra,
) -> dict:
    return delete_invoice_draft(
        user_id,
        invoice_number=invoice_number,
        query=query,
        content=content,
        **extra,
    )


def refuse_invoice_delete_tool(
    user_id: str = DEFAULT_USER_ID,
    invoice_number: str | None = None,
    query: str | None = None,
    content: str | None = None,
    **extra,
) -> dict:
    return refuse_invoice_delete(
        user_id,
        invoice_number=invoice_number,
        query=query,
        content=content,
        **extra,
    )
