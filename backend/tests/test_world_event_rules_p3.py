"""P3 — dynamique événementielle (event_rules)."""

from __future__ import annotations

from datetime import datetime, timezone

import world.event_rules as er
from world.digital_state import build_digital_state


FIXED_T = datetime(2026, 11, 29, 16, 0, 0, tzinfo=timezone.utc)

LEGACY = {
    "ok": True,
    "user_id": "moise",
    "machine": {
        "mesures": [
            {
                "metrique": "cpu_pct",
                "valeur": 95.0,
                "unite": "%",
                "anomalie": True,
                "mesure_at": FIXED_T.isoformat(),
                "source": "machine",
            },
            {
                "metrique": "reachable",
                "valeur": 0.0,
                "unite": "bool",
                "anomalie": True,
                "mesure_at": FIXED_T.isoformat(),
                "source": "reseau",
            },
            {
                "metrique": "latence_ms",
                "valeur": 250.0,
                "unite": "ms",
                "anomalie": True,
                "mesure_at": FIXED_T.isoformat(),
                "source": "reseau",
            },
        ],
        "causal": {},
    },
    "memoire": {"faits_recents": []},
    "code": {"exploration": {}},
    "mail": {"pending": 2, "promo": 0, "utile": 2},
    "graphe": {},
}


def setup_function():
    er.clear_antispam()


def test_match_and_evaluate_fires(monkeypatch):
    monkeypatch.setattr(er, "WORLD_EVENT_RULES_ACTIVE", True)
    st = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    events = []

    def fake_event(**kw):
        events.append(kw)
        return {"ok": True}

    out = er.evaluate_state(
        st,
        user_id="moise",
        propose_ops=False,
        emit_events=True,
        event_writer=fake_event,
    )
    assert out["ok"] and out["n_fired"] >= 2
    ids = {f.get("rule_id") for f in out["fired"] if not f.get("skipped")}
    assert "mail_utile_alert" in ids
    assert "network_down" in ids or "cpu_hot" in ids
    assert len(events) >= 1


def test_antispam_skips_second_fire(monkeypatch):
    monkeypatch.setattr(er, "WORLD_EVENT_RULES_ACTIVE", True)
    st = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    er.evaluate_state(st, propose_ops=False, emit_events=False)
    out2 = er.evaluate_state(st, propose_ops=False, emit_events=False)
    skipped = [f for f in out2["fired"] if f.get("skipped") == "anti_spam"]
    assert len(skipped) >= 1


def test_learn_slot_transitions():
    a = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    b_legacy = dict(LEGACY)
    b_legacy["mail"] = {"pending": 0, "promo": 0, "utile": 0}
    b = build_digital_state(
        "moise", legacy=b_legacy, now=FIXED_T, mail_brief=b_legacy["mail"]
    )
    tr = er.learn_slot_transitions(a, b, user_id="moise")
    assert tr["ok"] and tr["n"] >= 1
    assert any(t["slot_id"] == "mail.utile_pending" for t in tr["transitions"])


def test_flag_off(monkeypatch):
    monkeypatch.setattr(er, "WORLD_EVENT_RULES_ACTIVE", False)
    assert er.evaluate_state({"slots": {}})["skipped"] is True


def test_notify_and_plan_on_fire(monkeypatch):
    monkeypatch.setattr(er, "WORLD_EVENT_RULES_ACTIVE", True)
    st = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    notes = []
    plans = []

    def fake_notify(uid, title="", body="", **kw):
        notes.append({"uid": uid, "title": title, "body": body})
        return {"ok": True}

    def fake_plan(uid, goal="", **kw):
        plans.append({"uid": uid, "goal": goal})
        return {"ok": True, "data": {"id": "p1"}}

    monkeypatch.setattr("tools.notify.desktop_notify", fake_notify)
    monkeypatch.setattr("tools.notify.ensure_world_plan", fake_plan)

    out = er.evaluate_state(
        st,
        user_id="moise",
        propose_ops=False,
        emit_events=False,
        emit_notify=True,
        create_plans=True,
    )
    assert out["ok"] and out["n_fired"] >= 1
    assert len(notes) >= 1
    assert any("mails utiles" in (p.get("goal") or "").lower() for p in plans)


def test_simulate_skips_notify_plan(monkeypatch):
    """Contrefactuel : evaluate_state sans side-effects toast/plan."""
    monkeypatch.setattr(er, "WORLD_EVENT_RULES_ACTIVE", True)
    st = build_digital_state(
        "moise", legacy=LEGACY, now=FIXED_T, mail_brief=LEGACY["mail"]
    )
    called = {"n": 0, "p": 0}
    monkeypatch.setattr(
        "tools.notify.desktop_notify",
        lambda *a, **k: called.__setitem__("n", called["n"] + 1) or {"ok": True},
    )
    monkeypatch.setattr(
        "tools.notify.ensure_world_plan",
        lambda *a, **k: called.__setitem__("p", called["p"] + 1) or {"ok": True},
    )
    out = er.evaluate_state(
        st,
        propose_ops=False,
        emit_events=False,
        emit_notify=False,
        create_plans=False,
    )
    assert out["n_fired"] >= 1
    assert called["n"] == 0 and called["p"] == 0
