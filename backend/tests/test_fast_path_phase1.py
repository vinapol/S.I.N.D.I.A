"""Phase 1 — élargissement fast_path (sans LLM)."""

from __future__ import annotations

import pytest

from input.parse_guard import fast_path


@pytest.mark.parametrize(
    "msg,intent",
    [
        ("ouvre mon agenda", "LIST_AGENDA"),
        ("mes prochains rdv", "LIST_AGENDA"),
        ("agenda de la semaine", "LIST_AGENDA"),
        ("montre mes mails", "LIST_MAIL"),
        ("mes derniers mails", "LIST_MAIL"),
        ("météo à Lyon", "WEATHER_FREE"),
        ("weather Paris", "WEATHER_FREE"),
        ("quelle est la charge de ma machine ?", "SYSTEM_STATS"),
        ("cherche Ollama news", "SEARCH_WEB"),
        ("Tu peux me chercher des sites de prospection freelance", "SEARCH_WEB"),
        ("Trouve-moi des plateformes freelance dev", "SEARCH_WEB"),
        ("Recherche sur internet des sites de prospection", "SEARCH_WEB"),
        ("liste les fichiers", "LIST_FILES"),
        ("lis le fichier notes.txt", "READ_LOCAL_FILE"),
        ("lis la facture pdf", "READ_PDF_INVOICE"),
        ("remplis les relations depuis ce texte", "FILL_RELATIONS"),
        ("rappelle-moi mes compétences React", "RECALL"),
        ("note que je bosse sur Sindia", "REMEMBER"),
    ],
)
def test_fast_path_phase1_hits(msg: str, intent: str):
    hit = fast_path(msg)
    assert hit is not None, msg
    assert hit[0] == intent, (msg, hit[0])


def test_fast_path_search_query():
    hit = fast_path("cherche embeddings nomic")
    assert hit and hit[0] == "SEARCH_WEB"
    assert "embeddings" in (hit[1].get("query") or "")


def test_fast_path_search_polite_query():
    hit = fast_path(
        "Tu peux me chercher des sites de prospections pour freelance "
        "en développement informatique?"
    )
    assert hit and hit[0] == "SEARCH_WEB"
    q = hit[1].get("query") or ""
    assert "prospection" in q.lower() or "freelance" in q.lower()
    assert not q.lower().startswith("tu peux")


def test_fast_path_greeting_and_day_plan():
    hit = fast_path("bonjour ça va ?")
    assert hit and hit[0] == "CHITCHAT"
    hit2 = fast_path(
        "Bonjour Sindia, qu'as tu prévu de faire aujourd'hui?"
    )
    assert hit2 and hit2[0] == "CHITCHAT"
    hit3 = fast_path("Liste moi nos objectifs et les plans HITL")
    assert hit3 and hit3[0] == "DAY_STATUS"
    # Ambigu / long hors salutation → toujours LLM
    assert fast_path("explique-moi ton architecture en détail") is None


def test_mail_triage_not_swallowed_by_list():
    hit = fast_path("trie mes mails pub")
    assert hit and hit[0] == "MAIL_TRIAGE"
