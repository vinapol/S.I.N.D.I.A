"""Gate plan : destructif / doute E[U] / funnel → PLANIFY."""

from __future__ import annotations

from world import plan_gate as pg
from input.parse_guard import correct_intent


def test_destructive_mail_send_forces_hitl():
    steps = [
        {
            "kind": "mail_send",
            "label": "Envoyer",
            "action": {"type": "mail_send", "to": "a@b.c", "body": "x"},
        }
    ]
    gate = pg.evaluate_plan_gate("u", steps, goal="envoie le mail")
    assert gate["hitl"] is True
    assert gate["destructive"] is True
    assert gate["auto"] is False


def test_safe_read_steps_auto(monkeypatch):
    monkeypatch.setenv("WORLD_PLAN_AUTO", "1")
    monkeypatch.setattr(pg, "AUTO_ENABLED", True)
    monkeypatch.setattr(pg, "DOUBT_P_MIN", 0.45)
    monkeypatch.setattr(pg, "DOUBT_EU_MIN", -1000.0)
    steps = [
        {
            "kind": "tool",
            "label": "Lire",
            "action": {"type": "tool", "name": "read_page", "args": {"url": "https://ex.com"}},
        },
        {
            "kind": "tool",
            "label": "Mémoire",
            "action": {
                "type": "tool",
                "name": "create_memory",
                "args": {"content": "note"},
            },
        },
    ]
    gate = pg.evaluate_plan_gate(
        "u",
        steps,
        goal="résume le site",
        priority_meta={"has_data": False},
    )
    assert gate["destructive"] is False
    assert gate["auto"] is True
    assert gate["hitl"] is False
    assert float(gate["eu_detail"]["p"]) >= 0.45


def test_doubt_low_p_forces_hitl(monkeypatch):
    monkeypatch.setenv("WORLD_PLAN_AUTO", "1")
    monkeypatch.setattr(pg, "AUTO_ENABLED", True)
    monkeypatch.setattr(pg, "DOUBT_P_MIN", 0.45)
    monkeypatch.setattr(pg, "DOUBT_EU_MIN", -1000.0)
    steps = [
        {
            "kind": "mcp_prospect_list",
            "label": "Prospects",
            "action": {"type": "mcp_prospect_list"},
        }
    ]
    gate = pg.evaluate_plan_gate(
        "u",
        steps,
        goal="liste prospects",
        priority_meta={"has_data": True, "score": 0.2},
    )
    assert gate["doubt"] is True
    assert gate["auto"] is False
    assert gate["hitl"] is True


def test_funnel_prospect_to_planify(monkeypatch):
    monkeypatch.setenv("WORLD_PLAN_FUNNEL", "1")
    monkeypatch.setattr(pg, "FUNNEL_ENABLED", True)
    i, payload = correct_intent(
        "cherche des prospects freelance",
        "CHITCHAT",
        {},
    )
    assert i == "PLANIFY"
    assert payload.get("funneled_from") == "PROSPECT"
    assert "prospect" in (payload.get("goal") or "").casefold()


def test_sheet_query_not_funneled(monkeypatch):
    monkeypatch.setenv("WORLD_PLAN_FUNNEL", "1")
    monkeypatch.setattr(pg, "FUNNEL_ENABLED", True)
    msg = (
        "[joint: prospects_freelance.xlsx | id=abc]\n"
        "tri les prospect de ce tableau par priorité et note les plus "
        "prioritaire et leur info dans un fichier .md"
    )
    i, _ = correct_intent(msg, "PROSPECT", {"content": msg})
    assert i == "SHEET_QUERY"


def test_confirm_mail_not_funneled(monkeypatch):
    monkeypatch.setenv("WORLD_PLAN_FUNNEL", "1")
    monkeypatch.setattr(pg, "FUNNEL_ENABLED", True)
    i, out = pg.apply_plan_funnel("CONFIRM_MAIL", {"content": "envoie"}, "envoie")
    assert i == "CONFIRM_MAIL"
    assert "funneled_from" not in out
