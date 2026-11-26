"""Tests read_pdf_invoice — extraction + câblage registre."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import sets
from core.route_task import route_task
from tools import registry
from tools.pdf_invoice import parse_invoice_fields, read_pdf_invoice


def _write_text_pdf(path: Path, lines: list[str]) -> None:
    """PDF 1.1 minimal avec texte extractible (Helvetica)."""
    body = " / ".join(lines)
    safe = body.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 50 720 Td ({safe}) Tj ET"
    objects = [
        "1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj",
        "2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj",
        (
            "3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj"
        ),
        f"4 0 obj<< /Length {len(stream)} >>stream\n{stream}\nendstream\nendobj",
        "5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj",
    ]
    out = bytearray(b"%PDF-1.1\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj.encode("latin-1") + b"\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        (
            f"trailer<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode()
    )
    path.write_bytes(bytes(out))


def test_parse_invoice_fields_heuristics():
    text = (
        "ACME SARL\n"
        "Facture n° FAC-2024-042\n"
        "Date : 15/03/2024\n"
        "Total TTC : 1 234,56 €\n"
    )
    fields = parse_invoice_fields(text)
    assert fields["amount"] and "234" in fields["amount"].replace(" ", "")
    assert fields["date"] == "15/03/2024"
    assert fields["invoice_number"]
    assert fields["vendor"]


def test_read_pdf_invoice_ok(tmp_path: Path):
    pdf = tmp_path / "facture-acme.pdf"
    _write_text_pdf(
        pdf,
        [
            "ACME SARL",
            "Facture n FAC-99",
            "Date : 01/02/2024",
            "Total TTC : 42,00 EUR",
        ],
    )
    out = read_pdf_invoice("moise", path=str(pdf))
    assert out["ok"] is True
    assert out["pages"] >= 1
    assert out["chars"] > 0
    assert out["data"]


def test_read_pdf_invoice_via_query(tmp_path: Path):
    pdf = tmp_path / "inv.pdf"
    _write_text_pdf(pdf, ["Invoice", "Amount: $99.00"])
    out = read_pdf_invoice("moise", query=str(pdf))
    assert out["ok"] is True


def test_read_pdf_invoice_rejects_non_pdf(tmp_path: Path):
    p = tmp_path / "note.txt"
    p.write_text("hello")
    out = read_pdf_invoice("moise", path=str(p))
    assert out["ok"] is False


def test_cablage_sets_registry():
    assert "READ_PDF_INVOICE" in sets.INTENTS
    assert sets.ROUTE["READ_PDF_INVOICE"] == "read_pdf_invoice"
    assert "user_id" in sets.REQUEST_TYPES["read_pdf_invoice"]
    assert registry.TOOL_FUNCS["read_pdf_invoice"].__name__ == "read_pdf_invoice"
    assert registry.TOOL_META["read_pdf_invoice"]
    names = {t["name"] for t in registry.tool_catalog()}
    assert "read_pdf_invoice" in names


def test_route_read_pdf_invoice():
    ok = route_task("READ_PDF_INVOICE", {"user_id": "moise", "path": "/tmp/x.pdf"})
    assert ok["ok"] and ok["task"] == "read_pdf_invoice"
    ok2 = route_task("READ_PDF_INVOICE", {"user_id": "moise", "query": "/tmp/x.pdf"})
    assert ok2["ok"] and ok2["task"] == "read_pdf_invoice"
