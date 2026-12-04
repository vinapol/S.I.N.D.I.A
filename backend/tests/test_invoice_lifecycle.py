"""Cycle de vie facture : brouillon, immuabilité, avoir (pas de delete FAC)."""

from __future__ import annotations

from pathlib import Path

import pytest

from input.parse_guard import _invoice_generate_payload, fast_path
from tools.generate_invoice import generate_invoice_pdf
from tools.invoice_lifecycle import refuse_invoice_delete


def _patch_issuer(gi, monkeypatch: pytest.MonkeyPatch, **over):
    base = {
        "name": "Test Issuer",
        "address": "10 rue du Test, 75001 Paris",
        "siren": "552100554",  # luhn ok (example-ish — patch luhn)
        "siret": "55210055400013",
        "tva": "FRANCHISE_293B",
        "email": "t@example.com",
        "forme": "EI",
    }
    base.update(over)
    monkeypatch.setattr(gi, "_issuer_defaults", lambda: dict(base))
    monkeypatch.setattr(gi, "_siren_luhn_ok", lambda s: bool(s and len(s) >= 9))
    monkeypatch.setattr(gi, "_lookup_entreprise", lambda s: {
        "name": "CLIENT TEST",
        "address": "200 RUE DE LA CROIX NIVERT 75015 PARIS",
        "siret": f"{s}00025",
        "siren": s,
    })
    monkeypatch.setattr(gi, "_lookup_client_siren", lambda *a, **k: None)


def test_generate_always_draft():
    p = _invoice_generate_payload(
        "génère une facture pour ACME 1j prestation: audit sécurité applicative"
    )
    assert p.get("draft") is True
    p2 = _invoice_generate_payload(
        "facture brouillon client ACME 1j prestation: audit sécurité applicative"
    )
    assert p2.get("draft") is True
    assert p2.get("force") is not True


def test_parse_refuse_delete_fac():
    hit = fast_path("supprime la facture FAC-202611-0001")
    assert hit is not None
    intent, payload = hit
    assert intent == "REFUSE_INVOICE_DELETE"
    assert (payload.get("invoice_number") or "").startswith("FAC-")


def test_parse_avoir():
    hit = fast_path("avoir pour FAC-202611-0002")
    assert hit is not None
    intent, payload = hit
    assert intent == "GENERATE_AVOIR"
    assert payload.get("invoice_number") == "FAC-202611-0002"


def test_draft_writable_and_fac_immutable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import tools.generate_invoice as gi

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(gi, "INVOICE_ROOT", tmp_path / "invoices")
    monkeypatch.setenv("INVOICE_PRESTATIONS", "")
    _patch_issuer(gi, monkeypatch)
    monkeypatch.setattr(
        "memory.invoices.number_exists", lambda *a, **k: False
    )
    monkeypatch.setattr(
        "memory.invoices.register_invoice",
        lambda *a, **k: {"ok": True, "invoice_id": "test"},
    )
    monkeypatch.setattr(
        "memory.documents.save_document",
        lambda *a, **k: {"ok": True, "data": {"id": "doc"}},
    )
    monkeypatch.setattr(
        "memory.create_memory.create_memory", lambda *a, **k: {"ok": True}
    )

    # Évite DB sequences : n° explicites
    draft = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        client_siren="902445915",
        client_address="200 RUE DE LA CROIX NIVERT 75015 PARIS",
        description="Prestation audit sécurité applicative sprint mars",
        days=1,
        draft=True,
        invoice_number="BR-202611-TEST1",
        unit_price_ht=200,
    )
    assert draft["ok"] is True
    assert draft["draft"] is True
    assert draft["immutable"] is False
    assert draft["status"] == "draft"
    assert "drafts" in draft["path"]
    p = Path(draft["path"])
    assert p.is_file()
    # réécriture brouillon OK
    draft2 = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        client_siren="902445915",
        client_address="200 RUE DE LA CROIX NIVERT 75015 PARIS",
        description="Prestation audit sécurité applicative sprint mars v2",
        days=2,
        draft=True,
        invoice_number="BR-202611-TEST1",
        unit_price_ht=220,
    )
    assert draft2["ok"] is True
    assert Path(draft2["path"]).is_file()

    fac = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        client_siren="902445915",
        client_address="200 RUE DE LA CROIX NIVERT 75015 PARIS",
        description="Prestation audit sécurité applicative sprint mars",
        days=1,
        draft=False,
        invoice_number="FAC-202611-TEST9",
        unit_price_ht=200,
    )
    assert fac["ok"] is True
    assert fac["immutable"] is True
    # 2e écriture même n° → bloquée
    again = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        client_siren="902445915",
        client_address="200 RUE DE LA CROIX NIVERT 75015 PARIS",
        description="Prestation audit sécurité applicative sprint mars",
        days=1,
        draft=False,
        invoice_number="FAC-202611-TEST9",
        unit_price_ht=200,
    )
    assert again["ok"] is False
    assert again.get("blocked") is True


def test_refuse_delete_message():
    out = refuse_invoice_delete("moise", invoice_number="FAC-202611-0001")
    assert out["ok"] is False
    assert out.get("immutable") is True
    assert "avoir" in (out.get("hint") or "").lower()
