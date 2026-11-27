"""Couche E[U] — classement coups légaux sans LLM."""

from __future__ import annotations

from world.decision import _score_codeur_row, propose_top_action, rank_moves


def test_score_codeur_ready_beats_error():
    ready = _score_codeur_row(
        {
            "status": "ready",
            "updated_at": "2099-01-01T00:00:00+00:00",
            "title": "React fullstack API",
            "days": 5,
        }
    )
    err = _score_codeur_row({"status": "error", "title": "x"})
    assert ready > err


def test_rank_moves_ok():
    out = rank_moves("moise", limit=3)
    assert out["ok"] is True
    assert "top" in out
    assert isinstance(out["top"], list)


def test_propose_top_action_no_crash(monkeypatch):
    monkeypatch.setattr(
        "world.decision.collect_legal_moves",
        lambda _uid: [
            {
                "kind": "codeur",
                "id": "1",
                "title": "Mission React",
                "score": 0.9,
                "eu": 180.0,
                "action": "ensure_world_plan",
                "goal": "Traiter offre Codeur : Mission React",
            }
        ],
    )

    def _fake_plan(uid, goal=None, **_):
        return {"ok": True, "deduplique": True, "data": {"id": "p1", "goal": goal}}

    monkeypatch.setattr("tools.notify.ensure_world_plan", _fake_plan)
    out = propose_top_action("moise", create_plan=True)
    assert out["ok"] is True
    assert out["chosen"]["title"] == "Mission React"
    assert "Priorité" in (out.get("summary") or "")
