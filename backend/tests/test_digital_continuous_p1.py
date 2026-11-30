"""P1 — Perception → s_t continue (projecteurs post-tick + snapshots TTL)."""

from __future__ import annotations

from datetime import datetime, timezone

import world.continuous as cont
import world.digital_state as ds


FIXED_T = datetime(2026, 11, 29, 14, 0, 0, tzinfo=timezone.utc)

FIXTURE_STATE_A = {
    "schema_version": 1,
    "user_id": "moise",
    "t": FIXED_T.isoformat(),
    "read_only": True,
    "slot_order": ["machine.cpu_pct", "mail.utile_pending"],
    "slots": {
        "machine.cpu_pct": {
            "id": "machine.cpu_pct",
            "value": 40.0,
            "unit": "%",
            "anomalie": False,
            "source": "capteur:machine",
            "confidence": 1.0,
            "observed_at": FIXED_T.isoformat(),
        },
        "mail.utile_pending": {
            "id": "mail.utile_pending",
            "value": 0.0,
            "unit": "count",
            "anomalie": False,
            "source": "mail_triage:brief",
            "confidence": 1.0,
            "observed_at": None,
        },
    },
    "summary": {"n_slots": 2, "n_observed": 2, "n_anomalies": 0},
}

FIXTURE_STATE_B = {
    **FIXTURE_STATE_A,
    "slots": {
        "machine.cpu_pct": {
            **FIXTURE_STATE_A["slots"]["machine.cpu_pct"],
            "value": 88.0,
            "anomalie": True,
        },
        "mail.utile_pending": {
            **FIXTURE_STATE_A["slots"]["mail.utile_pending"],
            "value": 2.0,
            "anomalie": True,
        },
    },
    "summary": {"n_slots": 2, "n_observed": 2, "n_anomalies": 2},
}


def test_delta_slots_detects_changes():
    d = cont.delta_slots(FIXTURE_STATE_A, FIXTURE_STATE_B)
    ids = {x["id"] for x in d}
    assert ids == {"machine.cpu_pct", "mail.utile_pending"}
    cpu = next(x for x in d if x["id"] == "machine.cpu_pct")
    assert cpu["from"] == 40.0 and cpu["to"] == 88.0


def test_users_from_tick_rapport_unique_ordered():
    rapport = [
        {"run": False, "user_id": "a"},
        {"run": True, "ok": True, "user_id": "moise"},
        {"run": True, "ok": True, "user_id": "moise"},
        {"run": True, "ok": False, "user_id": "other"},
        {"run": True, "ok": True, "user_id": "alice"},
    ]
    assert cont.users_from_tick_rapport(rapport) == ["moise", "alice"]


def test_refresh_user_updates_cache(monkeypatch):
    cont.clear_cache()
    monkeypatch.setattr(cont, "DIGITAL_STATE_CONTINUOUS", True)
    monkeypatch.setattr(cont, "DIGITAL_STATE_SNAPSHOTS", False)
    monkeypatch.setattr(ds, "DIGITAL_STATE_V1", True)

    calls = {"n": 0}

    def fake_build(uid, legacy=None, now=None, **_kw):
        calls["n"] += 1
        st = dict(FIXTURE_STATE_A if calls["n"] == 1 else FIXTURE_STATE_B)
        st["user_id"] = uid
        if now is not None:
            st["t"] = now.isoformat()
        return st

    r1 = cont.refresh_user("moise", now=FIXED_T, persist=False, builder=fake_build)
    assert r1["ok"] and not r1["skipped"]
    # Premier refresh : before=None → tous les slots observés « changés »
    assert r1["n_changed"] == 2
    cached = cont.get_cached_state("moise")
    assert cached is not None
    assert cached["slots"]["machine.cpu_pct"]["value"] == 40.0

    r2 = cont.refresh_user("moise", now=FIXED_T, persist=False, builder=fake_build)
    assert r2["n_changed"] == 2
    assert cont.get_cached_state("moise")["slots"]["machine.cpu_pct"]["value"] == 88.0


def test_refresh_skipped_when_flag_off(monkeypatch):
    cont.clear_cache()
    monkeypatch.setattr(cont, "DIGITAL_STATE_CONTINUOUS", False)
    out = cont.refresh_user("moise", persist=False)
    assert out["skipped"] is True
    assert cont.get_cached_state("moise") is None


def test_after_perception_tick_refreshes_users(monkeypatch):
    cont.clear_cache()
    monkeypatch.setattr(cont, "DIGITAL_STATE_CONTINUOUS", True)
    monkeypatch.setattr(cont, "DIGITAL_STATE_SNAPSHOTS", False)
    monkeypatch.setattr(ds, "DIGITAL_STATE_V1", True)

    def fake_build(uid, legacy=None, now=None, **_kw):
        st = dict(FIXTURE_STATE_A)
        st["user_id"] = uid
        return st

    rapport = [
        {"run": True, "ok": True, "user_id": "moise", "capteur": "machine"},
        {"run": False, "user_id": "moise"},
    ]
    out = cont.after_perception_tick(
        rapport, now=FIXED_T, persist=False, builder=fake_build
    )
    assert out["ok"] and out["n_users"] == 1
    assert cont.get_cached_state("moise") is not None


def test_after_tick_no_jobs_no_refresh(monkeypatch):
    cont.clear_cache()
    monkeypatch.setattr(cont, "DIGITAL_STATE_CONTINUOUS", True)
    monkeypatch.setattr(ds, "DIGITAL_STATE_V1", True)
    out = cont.after_perception_tick(
        [{"run": False, "user_id": "moise"}], persist=False
    )
    assert out["n_users"] == 0
    assert cont.get_cached_state("moise") is None


def test_persist_snapshot_best_effort_no_raise(monkeypatch):
    """Sans DB : persist_snapshot renvoie ok=False, jamais d'exception."""

    class Boom:
        def execute(self, *_a, **_k):
            raise RuntimeError("no table")

        def commit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(
        "db.get_connection", lambda: Boom(), raising=False
    )
    # Import path used inside persist_snapshot
    import db as dbmod

    monkeypatch.setattr(dbmod, "get_connection", lambda: Boom())
    res = cont.persist_snapshot(FIXTURE_STATE_A, source="test")
    assert res["ok"] is False
    assert res.get("persisted") is False
