"""Catalogue d'intents de planification semi-dynamiques."""

from __future__ import annotations

from world import plan_intents as pi
from world import plan as wp


def test_classify_mail_vs_web_doc():
    assert (
        pi.classify_plan_intent(
            "extrait les adresses mail et ajoute au graphe",
            has_doc=True,
            peek={"has_emails": True, "email_col": True},
        )
        == pi.DOC_EXTRACT_EMAILS
    )
    assert (
        pi.classify_plan_intent(
            "récupère les adresses web du fichier et crée des relations",
            has_doc=True,
            peek={"has_emails": False, "url_count": 3},
        )
        == pi.DOC_ENRICH_URLS
    )


def test_classify_metier_intents():
    assert pi.classify_plan_intent("trier la boite mail") == pi.MAIL_TRIAGE
    assert pi.classify_plan_intent("rédige un mail de relance") == pi.MAIL_DRAFT
    assert pi.classify_plan_intent("montre mon agenda de la semaine") == pi.AGENDA_OVERVIEW
    assert pi.classify_plan_intent("crée un rdv demain 10h") == pi.AGENDA_CREATE
    assert pi.classify_plan_intent("liste des prospects") == pi.PROSPECT_LIST
    assert pi.classify_plan_intent("suivi codeur") == pi.CODE_SUIVI
    assert pi.classify_plan_intent("explore des sujets IA") == pi.EXPLORE_SUJETS
    assert (
        pi.classify_plan_intent("valider les relations en attente")
        == pi.RELATIONS_REVIEW
    )
    assert (
        pi.classify_plan_intent("mémorise les résumés produits des startups")
        == pi.STARTUP_PRODUCT_RESEARCH
    )
    assert (
        pi.classify_plan_intent("fais une recherche web sur les LLM agents")
        == pi.WEB_RESEARCH
    )


def test_classify_doc_memory_structured_read():
    assert (
        pi.classify_plan_intent(
            "souviens-toi de ce document", has_doc=True
        )
        == pi.DOC_TO_MEMORY
    )
    assert (
        pi.classify_plan_intent(
            "extrais les startups top priorité dans un .md", has_doc=True
        )
        == pi.DOC_TO_STRUCTURED
    )
    assert (
        pi.classify_plan_intent("lis ce document", has_doc=True) == pi.DOC_READ_ONLY
    )
    assert (
        pi.classify_plan_intent(
            "crée des relations depuis ce document", has_doc=True
        )
        == pi.GRAPH_FILL_FROM_TEXT
    )


def test_steps_for_each_intent_non_empty():
    hints = {"document_id": "d1", "filename": "x.md"}
    for intent in sorted(pi.ALL_INTENTS):
        steps = pi.steps_for_intent(intent, hints, goal="test goal")
        assert steps, f"pas de steps pour {intent}"
        assert all("action" in s for s in steps)


def test_build_steps_mail_triage_fast():
    steps, sim = wp.build_steps("moise", "trier la boite mail")
    assert sim and sim.get("source") == "fast_plan:v2"
    assert sim.get("plan_intent") == pi.MAIL_TRIAGE
    assert steps[0]["action"]["type"] == "mail_triage_run"


def test_build_steps_relations_review():
    steps, sim = wp.build_steps("moise", "voir les relations en attente")
    assert sim.get("plan_intent") == pi.RELATIONS_REVIEW
    types = [s["action"]["type"] for s in steps]
    assert "relations_pending_count" in types
    assert "open_panel" in types


def test_build_steps_startup_product_uses_read_site():
    steps, sim = wp.build_steps(
        "moise", "mémorise les résumés produits des startups"
    )
    assert sim.get("plan_intent") == pi.STARTUP_PRODUCT_RESEARCH
    tools = [
        (s.get("action") or {}).get("name")
        for s in steps
        if (s.get("action") or {}).get("type") == "tool"
    ]
    assert "read_site" in tools
    assert "create_memory" in tools


def test_peek_document_detects_emails():
    text = (
        "| Entreprise | Email public |\n| --- | --- |\n"
        "| Bio | contact@bio.test |\n"
    )
    # peek via fake resolve
    import world.plan_intents as mod

    def fake_resolve(user_id, document_id=None, filename=None):
        del user_id, document_id, filename
        return {
            "ok": True,
            "data": {"id": "d1", "filename": "t.md", "text": text},
        }

    import world.plan_generate as pg

    old = pg.resolve_document_text
    pg.resolve_document_text = fake_resolve
    try:
        peek = mod.peek_document("moise", {"document_id": "d1"})
    finally:
        pg.resolve_document_text = old
    assert peek["ok"] is True
    assert peek["has_emails"] is True
    assert peek["email_col"] is True
    assert peek["email_count"] >= 1
