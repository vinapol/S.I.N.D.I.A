"""Analyse + réponse Codeur.com (hors réseau MCP)."""

from __future__ import annotations

import world.codeur_offer as co


def test_slug_offer_text():
    body = co._slug_offer_text(
        "https://www.codeur.com/projects/493885-integration-de-landing-page-a-partir-d-une-maquette-lovable",
        "493885",
    )
    assert "landing" in body.casefold()
    assert "lovable" in body.casefold()


def test_wants_codeur_url_alone():
    msg = "https://www.codeur.com/projects/493561-developpement-site-next-js"
    assert co.wants_codeur_offer(msg) is True


def test_wants_codeur_with_analyse():
    msg = (
        "Analyse cette offre et propose une réponse : "
        "https://www.codeur.com/projects/493561-saas-react"
    )
    assert co.wants_codeur_offer(msg) is True


def test_rejects_without_codeur_url():
    assert co.wants_codeur_offer("écris une réponse pour ce projet React") is False


def test_rejects_url_buried_in_unrelated_long_text():
    msg = (
        "Au fait j'ai vu plein de trucs aujourd'hui, le café était bon, "
        "on a parlé du sprint et aussi de la facture client. "
        "Tiens un lien au passage https://www.codeur.com/projects/123-x "
        "mais ce n'est pas le sujet, parle-moi plutôt de la météo demain "
        "et de mes objectifs de la semaine prochaine s'il te plaît."
    )
    assert co.wants_codeur_offer(msg) is False


def test_analyze_and_reply_local_compose(monkeypatch):
    msg = (
        "Analyse et réponds : "
        "https://www.codeur.com/projects/493577-application-artisans-react"
    )

    monkeypatch.setattr(
        co,
        "_resolve_opportunity",
        lambda _m: {
            "ok": True,
            "opportunity_id": "cuid_test_1",
            "opportunity": {
                "id": "cuid_test_1",
                "title": "Application artisans React",
                "description": "App web React / Next pour artisans, devis en ligne",
                "url": "https://www.codeur.com/projects/493577-application-artisans-react",
            },
            "url": "https://www.codeur.com/projects/493577-application-artisans-react",
            "source_id": "493577",
            "title": "Application artisans React",
        },
    )
    monkeypatch.setattr(
        co,
        "_mcp",
        lambda tool, arguments=None: {"ok": True, "structured": {"verdict": "GO"}},
    )
    monkeypatch.setattr(
        co,
        "_refresh_opportunity",
        lambda _oid: {
            "id": "cuid_test_1",
            "title": "Application artisans React",
            "description": (
                "Création d'une application web React / Next.js pour artisans "
                "avec devis en ligne et tableau de bord."
            ),
            "url": "https://www.codeur.com/projects/493577-x",
            "technologies": ["React", "Next.js"],
        },
    )
    monkeypatch.setattr(
        co,
        "_analysis_brief",
        lambda _a: {
            "verdict": "GO",
            "commercialPath": "FORFAIT",
            "sdr_action": "À traiter",
            "sdr_summary": "Bon fit webapp React",
        },
    )

    def fake_compose(message, *, user_id="moise"):
        assert "génère une réponse" in message or "écris une réponse" in message
        assert "React" in message
        return {
            "ok": True,
            "reply": "Bonjour,\n\nJe suis Moïse. Projet React artisans.\nCordialement,\nMoïse",
            "graph_grounded": True,
            "source": "offer_reply",
            "classification": {"verdict": "go", "commercial_path": "forfait"},
            "estimate": {
                "model": "forfait",
                "tjm_eur": 450,
                "price_min_eur": 7000,
                "price_max_eur": 10000,
                "note": "kit mid",
            },
            "person": "moise",
            "matches": [],
        }

    monkeypatch.setattr("world.offer_reply.compose_offer_reply", fake_compose)

    out = co.analyze_and_reply_codeur(msg, user_id="moise")
    assert out and out["ok"]
    assert out["source"] == "codeur_offer"
    assert out["graph_grounded"] is True
    assert "Verdict" in out["reply"]
    assert "Brouillon réponse" in out["reply"]
    assert "Moïse" in out["reply"]
    assert out["opportunity_id"] == "cuid_test_1"
    assert out["draft"].startswith("Bonjour")


def test_local_fallback_when_texer_down(monkeypatch):
    msg = (
        "Application web React / Next.js pour artisans, devis en ligne.\n"
        "https://www.codeur.com/projects/493577-application-artisans\n"
        "Analyse et réponds"
    )
    monkeypatch.setattr(
        co,
        "_resolve_opportunity",
        lambda _m: {"ok": False, "error": "DNS down"},
    )

    def fake_compose(message, *, user_id="moise"):
        assert "React" in message
        return {
            "ok": True,
            "reply": "Bonjour, brouillon local.\nCordialement,\nMoïse",
            "graph_grounded": True,
            "source": "offer_reply",
            "classification": {"verdict": "go", "commercial_path": "forfait"},
            "estimate": {"model": "forfait", "tjm_eur": 450, "note": "ok"},
            "person": "moise",
            "matches": [],
        }

    monkeypatch.setattr("world.offer_reply.compose_offer_reply", fake_compose)
    out = co.analyze_and_reply_codeur(msg, user_id="moise")
    assert out and out["ok"]
    assert out.get("texer_unreachable") is True
    assert "brouillon local" in out["reply"].lower()
    assert "Texer injoignable" in out["reply"]


def test_analyze_fallback_pitch_when_compose_fails(monkeypatch):
    msg = "https://www.codeur.com/projects/111-site-next-js"

    monkeypatch.setattr(
        co,
        "_resolve_opportunity",
        lambda _m: {
            "ok": True,
            "opportunity_id": "cuid_fb",
            "opportunity": {"id": "cuid_fb", "title": "Site Next"},
            "url": msg,
            "source_id": "111",
            "title": "Site Next",
        },
    )
    monkeypatch.setattr(co, "_mcp", lambda *a, **k: {"ok": True, "structured": {}})
    monkeypatch.setattr(co, "_refresh_opportunity", lambda _oid: {"title": "Site Next"})
    monkeypatch.setattr(co, "_analysis_brief", lambda _a: {"verdict": "GO"})
    monkeypatch.setattr(
        "world.offer_reply.compose_offer_reply",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        co,
        "_generate_pitch",
        lambda _oid: {
            "ok": True,
            "via": "bulk_generate_pitch",
            "raw": {"message": "Pitch Texer de test pour Next.js."},
        },
    )

    out = co.analyze_and_reply_codeur(msg, user_id="moise")
    assert out and out["ok"]
    assert "Pitch Texer" in out["reply"]
    assert out.get("graph_grounded") is False
