"""Lire une facture PDF — extrait texte + champs heuristiques (montant, date, n°).

Réutilise pypdf (déjà en deps via documents). Pas d'OCR : PDF texte uniquement.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from tools.file_ops import _guard, _resolve

_MAX_CHARS = int(os.getenv("PDF_INVOICE_MAX_CHARS", "12000"))

_AMOUNT_RE = re.compile(
    r"(?i)(?:total(?:\s+ttc)?|montant|amount|net\s+[àa]\s+payer|"
    r"à\s+payer|balance\s+due)\s*[:\s]?\s*"
    r"([€$]?\s*\d{1,3}(?:[ \u00a0.]?\d{3})*(?:[.,]\d{2})?\s*[€$]?)"
)
_AMOUNT_FALLBACK_RE = re.compile(
    r"([€$]\s*\d{1,3}(?:[ \u00a0.]?\d{3})*(?:[.,]\d{2})?)"
    r"|"
    r"(\d{1,3}(?:[ \u00a0.]?\d{3})*[.,]\d{2}\s*€)"
)
_DATE_RE = re.compile(
    r"(?i)(?:date|émis|emise|invoice\s+date|factur[ée]e?\s+le)\s*[:\s]?\s*"
    r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2})"
)
_DATE_FALLBACK_RE = re.compile(
    r"\b(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2})\b"
)
_INVOICE_NO_RE = re.compile(
    r"(?i)(?:facture|invoice|n[°o]|number|réf(?:érence)?)\s*[#:]?\s*"
    r"([A-Z0-9][A-Z0-9/_-]{2,})"
)
_VENDOR_RE = re.compile(
    r"(?i)(?:émetteur|vendeur|vendor|fournisseur|from|de)\s*[:\s]\s*"
    r"([A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9 &.'-]{2,60})"
)


def _extract_pdf_text(path: Path) -> tuple[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        parts.append(page.extract_text() or "")
    text = "\n".join(parts).strip()
    return text, len(reader.pages)


def _pick(re_primary: re.Pattern, re_fallback: re.Pattern | None, text: str) -> str | None:
    m = re_primary.search(text)
    if m:
        return (m.group(1) or "").strip() or None
    if re_fallback:
        m2 = re_fallback.search(text)
        if m2:
            for g in m2.groups():
                if g:
                    return g.strip()
    return None


def parse_invoice_fields(text: str) -> dict[str, Any]:
    """Heuristiques légères — best-effort, pas une compta complète."""
    amount = _pick(_AMOUNT_RE, _AMOUNT_FALLBACK_RE, text)
    date = _pick(_DATE_RE, _DATE_FALLBACK_RE, text)
    number = None
    m = _INVOICE_NO_RE.search(text)
    if m:
        number = m.group(1).strip()
    vendor = None
    mv = _VENDOR_RE.search(text)
    if mv:
        vendor = mv.group(1).strip()
    # première ligne non vide comme titre / vendeur fallback
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if not vendor and first_line and len(first_line) < 80:
        vendor = first_line
    return {
        "amount": amount,
        "date": date,
        "invoice_number": number,
        "vendor": vendor,
    }


def read_pdf_invoice(
    user_id: str,
    path: str | None = None,
    query: str | None = None,
    max_chars: int | None = None,
) -> dict[str, Any]:
    """Lit un PDF facture local → texte + champs extraits.

    ``path`` prioritaire ; sinon ``query`` traité comme chemin.
    """
    raw = (path or query or "").strip()
    if not raw:
        return {
            "ok": False,
            "error": "path (ou query) requis — chemin vers un .pdf",
        }
    p = _resolve(raw, user_id=user_id)
    err = _guard(p)
    if err:
        return {"ok": False, "error": err, "path": str(p)}
    if not p.exists():
        return {"ok": False, "error": "fichier introuvable", "path": str(p)}
    if not p.is_file():
        return {"ok": False, "error": "pas un fichier", "path": str(p)}
    if p.suffix.casefold() != ".pdf":
        return {"ok": False, "error": "extension .pdf requise", "path": str(p)}

    try:
        text, n_pages = _extract_pdf_text(p)
    except Exception as e:
        return {"ok": False, "error": f"PDF illisible : {e}", "path": str(p)}

    if not text.strip():
        return {
            "ok": False,
            "error": "PDF sans texte extractible (scan/image — OCR non inclus)",
            "path": str(p),
            "pages": n_pages,
        }

    fields = parse_invoice_fields(text)
    cap = max(500, min(int(max_chars or _MAX_CHARS), 50000))
    preview = text if len(text) <= cap else text[:cap] + "\n…"

    summary_bits = []
    if fields.get("vendor"):
        summary_bits.append(f"vendeur={fields['vendor']}")
    if fields.get("amount"):
        summary_bits.append(f"montant={fields['amount']}")
    if fields.get("date"):
        summary_bits.append(f"date={fields['date']}")
    if fields.get("invoice_number"):
        summary_bits.append(f"n°={fields['invoice_number']}")

    return {
        "ok": True,
        "tool": "read_pdf_invoice",
        "path": str(p),
        "pages": n_pages,
        "chars": len(text),
        "fields": fields,
        "summary": ", ".join(summary_bits) if summary_bits else "texte extrait, champs partiels",
        "data": [
            {
                "title": p.name,
                "path": str(p),
                "text": preview,
                **{k: v for k, v in fields.items() if v},
            }
        ],
    }
