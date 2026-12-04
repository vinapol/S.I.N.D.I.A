"""Tests generate_invoice_pdf — PDF archivé + câblage registre / fast-path."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import sets
from core.replies import prepare_args
from core.route_task import route_task
from input.parse_guard import fast_path
from tools import registry
from tools.generate_invoice import (
    _siren_luhn_ok,
    _tva_intracom_fr,
    generate_invoice_pdf,
)


def _patch_issuer(gi, monkeypatch, **over):
    base = {
        "name": "Test EI",
        "address": "10 rue de Test, 75001 Paris",
        "siren": "552100554",
        "siret": "55210055400013",
        "tva": "FRANCHISE_293B",
        "email": "a@b.c",
        "forme": "EI",
    }
    base.update(over)
    monkeypatch.setattr(gi, "_issuer_defaults", lambda: dict(base))
    monkeypatch.setattr(gi, "_lookup_entreprise", lambda _s: None)
    # Isoler les PDF du disque réel (INVOICE_ROOT ≠ MEDIA_ROOT)
    inv_root = Path(gi.MEDIA_ROOT) / "invoices"
    inv_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(gi, "INVOICE_ROOT", inv_root)

    # Isoler du registre Postgres (CI / machine locale)
    import memory.invoices as inv

    monkeypatch.setattr(inv, "number_exists", lambda *_a, **_k: False)
    monkeypatch.setattr(
        inv,
        "allocate_invoice_number",
        lambda user_id, when=None: f"FAC-TEST-{user_id[:4].upper()}-0001",
    )
    monkeypatch.setattr(
        inv,
        "register_invoice",
        lambda user_id, payload: {
            "ok": True,
            "invoice_id": "00000000-0000-0000-0000-000000000001",
            "invoice_number": payload.get("invoice_number"),
            "data": {},
        },
    )
    # Checklist legacy isolée du Neo4j local (sauf tests graphe dédiés)
    monkeypatch.setattr(
        "core.relations_store.get_graph",
        lambda _uid: {"pairs": set()},
    )


def test_siren_luhn_and_tva():
    assert _siren_luhn_ok("133023820")
    assert _siren_luhn_ok("902445915")
    assert not _siren_luhn_ok("123456789")
    assert _tva_intracom_fr("902445915") == "FR51902445915"


def test_generate_invoice_pdf_writes_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MEDIA_PATH", str(tmp_path))
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(gi, "_DEFAULT_TJM", 200.0)
    _patch_issuer(gi, monkeypatch)

    # Par défaut → brouillon BR (pas d'émission FAC directe)
    out = generate_invoice_pdf(
        "moise",
        client_name="ACME SAS",
        client_siren="552100554",
        client_address="1 avenue Client, 69001 Lyon",
        days=3,
        description="Développement application web React et API REST",
        invoice_number="BR-TEST-001",
    )
    assert out["ok"] is True
    assert out["invoice_number"] == "BR-TEST-001"
    assert out["draft"] is True
    assert out["archived"] is False
    assert out["immutable"] is False
    assert out["sha256"]
    assert out["total_ht"] == pytest.approx(600.0)
    assert out["total_ttc"] == pytest.approx(600.0)  # franchise 293B
    path = Path(out["path"])
    assert path.is_file()
    assert "drafts" in path.parts
    assert path.stat().st_size > 500
    assert out["media_uri"].startswith("/media/invoices/moise/drafts/")
    assert path.read_bytes()[:4] == b"%PDF"
    assert path.with_suffix(".pdf.sha256.json").is_file()

    # Finalisation explicite → FAC immuable
    fac = generate_invoice_pdf(
        "moise",
        client_name="ACME SAS",
        client_siren="552100554",
        client_address="1 avenue Client, 69001 Lyon",
        days=3,
        description="Développement application web React et API REST",
        invoice_number="FAC-TEST-001",
        draft=False,
    )
    assert fac["ok"] is True
    assert fac["immutable"] is True
    assert "archive" in Path(fac["path"]).parts


def test_archive_is_immutable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    _patch_issuer(gi, monkeypatch)
    kwargs = dict(
        client_name="ACME",
        client_siren="552100554",
        client_address="1 rue A, 75001 Paris",
        description="Audit technique infrastructure cloud et CI/CD",
        days=1,
        invoice_number="FAC-IMMUT-1",
        draft=False,
    )
    first = generate_invoice_pdf("moise", **kwargs)
    assert first["ok"] is True
    second = generate_invoice_pdf("moise", **kwargs)
    assert second["ok"] is False
    assert second.get("blocked") is True


def test_generate_invoice_pdf_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    _patch_issuer(gi, monkeypatch, tva="")  # assujetti → TVA 20 % sur lignes
    out = generate_invoice_pdf(
        "moise",
        client_name="Client X",
        client_siren="552100554",
        client_address="2 rue B, 33000 Bordeaux",
        lines=[
            {
                "description": "Audit sécurité applicative et plan de remédiation",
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
    monkeypatch.setenv("INVOICE_PRESTATIONS", "")
    _patch_issuer(gi, monkeypatch, siren="", siret="", address="Paris")
    out = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        days=1,
        description="Prestation de services informatiques et intégration continue",
        force=False,
        draft=False,
    )
    assert out["ok"] is False
    assert out.get("blocked") is True


def test_generate_blocked_invalid_client_siren(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    _patch_issuer(gi, monkeypatch)
    out = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        client_siren="123456789",
        client_address="1 rue A, 75001 Paris",
        description="Développement module facturation et tests associés",
        days=1,
        force=False,
        draft=False,
    )
    assert out["ok"] is False
    assert any("SIREN client invalide" in w for w in (out.get("blocking") or []))


def test_generate_force_bypasses_checklist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setenv("INVOICE_PRESTATIONS", "")
    _patch_issuer(gi, monkeypatch, siren="", siret="", address="Paris", tva="")
    out = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        days=1,
        description="Prestation de services informatiques et intégration continue",
        force=True,
    )
    assert out["ok"] is True
