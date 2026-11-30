"""Catalogue prestations + choix pour generate_invoice_pdf."""

from __future__ import annotations

from pathlib import Path

import pytest

from core import sets
from input.narrate import _template_reply
from input.parse_guard import fast_path
from tools import registry
from tools.prestations import list_prestations, resolve_prestation_for_invoice


def test_list_prestations_wired():
    assert "LIST_PRESTATIONS" in sets.INTENTS
    assert sets.ROUTE["LIST_PRESTATIONS"] == "list_prestations"
    assert "list_prestations" in registry.TOOL_FUNCS


def test_env_catalog_multiple(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(
        "INVOICE_PRESTATIONS",
        "dev_web|Développement web|200;gestion_projet|Gestion de projet|180",
    )
    # Recharger le module pour relire l'env dans les helpers (fonctions lisent os.getenv à l'appel)
    out = list_prestations("moise")
    assert out["ok"] is True
    assert out["count"] == 2
    assert out["source"] == "env"
    ids = {r["id"] for r in out["data"]}
    assert ids == {"dev_web", "gestion_projet"}


def test_resolve_needs_choice(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(
        "INVOICE_PRESTATIONS",
        "dev_web|Dev web;gestion_projet|Gestion projet",
    )
    out = resolve_prestation_for_invoice("moise")
    assert out.get("needs_choice") is True
    assert out["ok"] is False
    assert len(out.get("prestations") or []) == 2


def test_resolve_named(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(
        "INVOICE_PRESTATIONS",
        "dev_web|Développement web;gestion_projet|Gestion de projet",
    )
    out = resolve_prestation_for_invoice(
        "moise", prestation="dev_web", blob="facture ACME prestation: dev_web"
    )
    assert out["ok"] is True
    assert out["prestation"]["id"] == "dev_web"


def test_resolve_asks_when_unspecified(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INVOICE_PRESTATIONS", "dev_web|Développement web|210")
    out = resolve_prestation_for_invoice("moise")
    assert out["ok"] is False
    assert out.get("needs_choice") is True


def test_resolve_free_text_from_chat(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INVOICE_PRESTATIONS", "dev_web|Développement web|210")
    out = resolve_prestation_for_invoice(
        "moise",
        description="Développement React et API pour sprint mars",
    )
    assert out["ok"] is True
    assert out.get("free_text") is True
    assert "React" in out["description"]


def test_fast_path_list_and_prestation_arg():
    intent, payload = fast_path("quelles sont mes prestations ?")
    assert intent == "LIST_PRESTATIONS"
    intent2, payload2 = fast_path(
        "génère une facture pour ACME 3j prestation: gestion_projet"
    )
    assert intent2 == "GENERATE_INVOICE_PDF"
    assert payload2.get("prestation") == "gestion_projet"


def test_narrate_needs_choice():
    text = _template_reply(
        "generate_invoice_pdf",
        {
            "ok": False,
            "needs_choice": True,
            "prestations": [
                {"id": "dev_web", "label": "Dev web"},
                {"id": "gestion_projet", "label": "Gestion"},
            ],
            "hint": "Dis prestation: …",
        },
    )
    assert text is not None
    assert "Plusieurs prestations" in text
    assert "dev_web" in text


def test_generate_asks_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import memory.invoices as inv
    import tools.generate_invoice as gi
    from tools.generate_invoice import generate_invoice_pdf

    monkeypatch.setenv(
        "INVOICE_PRESTATIONS",
        "dev_web|Dev web;gestion_projet|Gestion",
    )
    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)

    def _issuer():
        return {
            "name": "Test EI",
            "address": "10 rue de Test, 75001 Paris",
            "siren": "552100554",
            "siret": "55210055400013",
            "tva": "FRANCHISE_293B",
            "email": "a@b.c",
            "forme": "EI",
        }

    monkeypatch.setattr(gi, "_issuer_defaults", _issuer)
    monkeypatch.setattr(gi, "_lookup_entreprise", lambda _s: None)
    monkeypatch.setattr(inv, "number_exists", lambda *_a, **_k: False)
    monkeypatch.setattr(
        inv,
        "allocate_invoice_number",
        lambda user_id, when=None: "FAC-TEST-PREST-0001",
    )
    monkeypatch.setattr(
        inv,
        "register_invoice",
        lambda user_id, payload: {
            "ok": True,
            "invoice_id": "00000000-0000-0000-0000-000000000099",
            "invoice_number": payload.get("invoice_number"),
            "data": {},
        },
    )

    out = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        client_siren="552100554",
        client_address="1 rue A, 75001 Paris",
        days=2,
        force=True,
    )
    assert out.get("needs_choice") is True
    assert out["ok"] is False

    out2 = generate_invoice_pdf(
        "moise",
        client_name="ACME",
        client_siren="552100554",
        client_address="1 rue A, 75001 Paris",
        days=2,
        prestation="dev_web",
        force=True,
        invoice_number="FAC-TEST-PREST-0001",
    )
    assert out2["ok"] is True
    assert (out2.get("prestation") or {}).get("id") == "dev_web"
