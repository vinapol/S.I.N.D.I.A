"""Checklist facture pilotée par pairs mentionne."""

from __future__ import annotations

from pathlib import Path

import pytest

from world.invoice_graph_check import (
    InvoiceSnapshot,
    evaluate_invoice_mentions,
    required_mentions,
)


def _graph_with(*mentions: str) -> dict:
    pairs = {("mentionne", "facture_type_prestation", m) for m in mentions}
    return {"pairs": pairs}


def test_required_mentions_filters_pairs():
    g = {
        "pairs": {
            ("mentionne", "facture_type_prestation", "siren_acheteur"),
            ("mentionne", "autre_type", "siren_vendeur"),
            ("emet", "moi", "facture"),
        }
    }
    assert required_mentions("moise", graph=g) == ["siren_acheteur"]


def test_empty_graph_falls_back_legacy():
    snap = InvoiceSnapshot(
        issuer_name="EI",
        issuer_siren="",
        issuer_address="Paris",
        client_name="ACME",
        description="dev",
    )
    out = evaluate_invoice_mentions("moise", snap, graph={"pairs": set()})
    assert out["source"] == "legacy"
    assert out["required_count"] == 0
    assert out.get("hint")
    assert any("SIREN" in w for w in out["warnings"])


def test_graph_missing_client_siren_blocks():
    snap = InvoiceSnapshot(
        issuer_name="Test EI",
        issuer_siren="552100554",
        issuer_siren_ok=True,
        issuer_address="10 rue de Test, 75001 Paris",
        issuer_tva="FRANCHISE_293B",
        franchise=True,
        client_name="ACME",
        client_siren="",
        client_address="1 avenue Client, 69001 Lyon",
        description="Développement module facturation et tests associés",
        quantity=1,
        unit_price_ht=200,
        total_ht=200,
        total_tva=0,
        total_ttc=200,
        tva_rate=0,
        issue_date="2026-12-01",
        service_date="2026-12-01",
        due_date="2026-12-31",
        has_penalties=True,
        has_indemnite_40=True,
    )
    g = _graph_with(
        "siren_vendeur",
        "adresse_vendeur",
        "siren_acheteur",
        "adresse_acheteur",
        "designation_produit_ou_prestation",
        "identite_vendeur",
        "identite_acheteur",
    )
    out = evaluate_invoice_mentions("moise", snap, graph=g)
    assert out["source"] == "graph"
    assert "siren_acheteur" in out["missing"]
    assert out["ok"] is False
    assert out["blocking"]
    assert any("SIREN du client" in b for b in out["blocking"])


def test_graph_complete_ok():
    snap = InvoiceSnapshot(
        issuer_name="Test EI",
        issuer_siren="552100554",
        issuer_siren_ok=True,
        issuer_address="10 rue de Test, 75001 Paris",
        issuer_tva="FRANCHISE_293B",
        franchise=True,
        client_name="ACME SAS",
        client_siren="552100554",
        client_siren_ok=True,
        client_address="1 avenue Client, 69001 Lyon",
        description="Développement module facturation et tests associés",
        quantity=1,
        unit_price_ht=200,
        total_ht=200,
        total_tva=0,
        total_ttc=200,
        tva_rate=0,
        issue_date="2026-12-01",
        service_date="2026-12-01",
        due_date="2026-12-31",
        has_penalties=True,
        has_indemnite_40=True,
    )
    g = _graph_with(
        "siren_vendeur",
        "adresse_vendeur",
        "siren_acheteur",
        "adresse_acheteur",
        "designation_produit_ou_prestation",
    )
    out = evaluate_invoice_mentions("moise", snap, graph=g)
    assert out["source"] == "graph"
    assert out["missing"] == []
    assert out["ok"] is True


def test_unmapped_mention_not_blocking():
    snap = InvoiceSnapshot(
        issuer_name="Test EI",
        issuer_siren="552100554",
        issuer_siren_ok=True,
        issuer_address="10 rue de Test, 75001 Paris",
        client_name="ACME",
        client_siren="552100554",
        client_siren_ok=True,
        client_address="1 avenue Client, 69001 Lyon",
        description="Développement module facturation et tests associés",
        issuer_tva="FRANCHISE_293B",
        franchise=True,
    )
    g = _graph_with("siren_acheteur", "mention_futuriste_inconnue")
    out = evaluate_invoice_mentions("moise", snap, graph=g)
    assert "mention_futuriste_inconnue" in out["unmapped"]
    assert "siren_acheteur" not in out["missing"]


def test_generate_blocked_via_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import tools.generate_invoice as gi
    from tests.test_generate_invoice import _patch_issuer
    from tools.generate_invoice import generate_invoice_pdf

    monkeypatch.setattr(gi, "MEDIA_ROOT", tmp_path)
    _patch_issuer(gi, monkeypatch)
    g = _graph_with(
        "siren_vendeur",
        "adresse_vendeur",
        "siren_acheteur",
        "adresse_acheteur",
        "designation_produit_ou_prestation",
    )
    monkeypatch.setattr(
        "core.relations_store.get_graph",
        lambda _uid: g,
    )
    # SIREN client invalide → prédicat siren_acheteur faux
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
    assert out.get("blocked") is True
    assert out.get("graph_checklist", {}).get("source") == "graph"
    assert "siren_acheteur" in (out.get("graph_checklist") or {}).get("missing", [])
