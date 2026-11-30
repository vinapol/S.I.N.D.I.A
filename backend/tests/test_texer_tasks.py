"""MY_TICKETS — tickets Texer assignés via MCP."""

from __future__ import annotations

from input.parse_guard import correct_intent, fast_path
from world import texer_tasks as tt


def test_fast_path_mes_tickets():
    hit = fast_path("liste mes tickets attribués")
    assert hit is not None
    assert hit[0] == "MY_TICKETS"


def test_fast_path_taches_assignees():
    hit = fast_path("quelles sont les tâches qui me sont attribuées ?")
    assert hit is not None
    assert hit[0] == "MY_TICKETS"


def test_correct_intent_rescues_chitchat():
    intent, _ = correct_intent("montre mes tickets texer", "CHITCHAT", {})
    assert intent == "MY_TICKETS"


def test_parse_tasks_payload():
    raw = 'Tâches (2 / 2):\n[{"id":"a","title":"X","status":"TODO","priority":"HIGH"}]'
    tasks = tt._parse_tasks_payload(raw)
    assert len(tasks) == 1
    assert tasks[0]["title"] == "X"


def test_format_requires_user_id(monkeypatch):
    monkeypatch.setattr(tt, "TEXER_USER_ID", "")
    text = tt.format_my_texer_tasks("moise")
    assert "TEXER_USER_ID" in text


def test_format_lists_tasks(monkeypatch):
    monkeypatch.setattr(tt, "TEXER_USER_ID", "cuid-moise")

    def fake_fetch(**kw):
        return {
            "ok": True,
            "tasks": [
                {
                    "title": "Fix login",
                    "status": "IN_PROGRESS",
                    "priority": "HIGH",
                    "dueDate": "2026-12-01T00:00:00.000Z",
                }
            ],
            "count": 1,
        }

    monkeypatch.setattr(tt, "fetch_my_tasks", fake_fetch)
    text = tt.format_my_texer_tasks("moise")
    assert "Fix login" in text
    assert "IN_PROGRESS" in text
