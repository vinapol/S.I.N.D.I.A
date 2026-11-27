"""Tests generate_invoice_pdf — PDF + câblage registre / fast-path."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import sets
from core.replies import prepare_args
from core.route_task import route_task
from input.parse_guard import fast_path
from tools import registry
from tools.generate_invoice import generate_invoice_pdf


def test_generate_invoice_pdf_writes_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MEDIA_PATH", str(tmp_path))
    # Rebind module-level MEDIA_ROOT
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(gi, "_DEFAULT_TJM", 200.0)

    out = generate_invoice_pdf(
        "moise",
        client_name="ACME SAS",
        client_siren="123456789",
        days=3,
        description="Dev web",
        invoice_number="FAC-TEST-001",
        force=True,  # SIREN émetteur souvent absent en CI
    )
    assert out["ok"] is True
    assert out["invoice_number"] == "FAC-TEST-001"
    assert out["total_ht"] == pytest.approx(600.0)
    assert out["total_ttc"] == pytest.approx(720.0)
    path = Path(out["path"])
    assert path.is_file()
    assert path.stat().st_size > 500
    assert out["media_uri"].startswith("/media/invoices/moise/")
    assert path.read_bytes()[:4] == b"%PDF"


def test_generate_invoice_pdf_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    out = generate_invoice_pdf(
        "moise",
        client_name="Client X",
        client_siren="987654321",
        lines=[
            {
                "description": "Audit",
                "quantity": 2,
                "unit_price_ht": 150,
                "tva_rate": 20,
            }
        ],
        force=True,
    )
    assert out["ok"] is True
    assert out["total_ht"] == pytest.approx(300.0)
    assert out["total_ttc"] == pytest.approx(360.0)


def test_cablage_sets_registry():
    assert "GENERATE_INVOICE_PDF" in sets.INTENTS
    assert sets.ROUTE["GENERATE_INVOICE_PDF"] == "generate_invoice_pdf"
    assert "user_id" in sets.REQUEST_TYPES["generate_invoice_pdf"]
    assert registry.TOOL_FUNCS["generate_invoice_pdf"].__name__ == "generate_invoice_pdf"
    assert registry.TOOL_META["generate_invoice_pdf"]


def test_route_task_prepare():
    routed = route_task(
        "GENERATE_INVOICE_PDF",
        {"user_id": "moise", "client_name": "ACME", "days": 2},
    )
    assert routed["ok"] and routed["task"] == "generate_invoice_pdf"
    args = prepare_args(
        "generate_invoice_pdf",
        {"user_id": "moise", "client_name": "ACME", "days": 2},
    )
    assert args["user_id"] == "moise"
    assert args["client_name"] == "ACME"
    assert args["days"] == 2
    assert args["due_days"] == 30


def test_fast_path_generate_invoice():
    intent, payload = fast_path("génère une facture pour ACME 3j")
    assert intent == "GENERATE_INVOICE_PDF"
    assert payload.get("client_name", "").startswith("ACME")
    assert payload.get("days") == 3.0


def test_fast_path_read_not_generate():
    hit = fast_path("lis la facture ~/docs/fac.pdf")
    assert hit is not None
    intent, payload = hit
    assert intent == "READ_PDF_INVOICE"
    assert "fac.pdf" in (payload.get("path") or payload.get("query") or "")


def test_generate_blocked_without_siren(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(gi, "_issuer_defaults", lambda: {
        "name": "Test",
        "address": "Paris",
        "siren": "",
        "siret": "",
        "tva": "",
        "email": "a@b.c",
        "forme": "EI",
    })
    out = generate_invoice_pdf("moise", client_name="ACME", days=1, force=False)
    assert out["ok"] is False
    assert out.get("blocked") is True


def test_generate_force_bypasses_checklist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(gi, "_issuer_defaults", lambda: {
        "name": "Test",
        "address": "Paris",
        "siren": "",
        "siret": "",
        "tva": "",
        "email": "a@b.c",
        "forme": "EI",
    })
    out = generate_invoice_pdf("moise", client_name="ACME", days=1, force=True)
    assert out["ok"] is True
