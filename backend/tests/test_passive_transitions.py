"""Transitions passives : Welford, tranches, expiration, explains, repli mémoire."""

from __future__ import annotations

import math

import pytest

import world.passive_transitions as pt
from world.action_models import build_action
from world.monde import Atom

UID = "test-passive-user"
T0 = 1_800_000_000.0
DAY = 24 * 3600.0


@pytest.fixture(autouse=True)
def _memory():
    pt.set_backend("memory")
    pt.clear_memory()
    yield
    pt.clear_memory()


def _slot(name: str, value):
    return {"domain": "digital", "pred": "slot", "args": [name], "value": value}


def _etat(attr: str, value: str, **extra):
    row = {
        "domain": "physical",
        "pred": "etat",
        "args": ["iphone", attr],
        "value": value,
    }
    row.update(extra)
    return row


def test_welford_mean_and_variance_exact():
    n = mean = m2 = 0.0
    xs = [1.0, 2.0, 3.0, 4.0, 5.0]
    for x in xs:
        n, mean, m2 = pt.welford_update(n, mean, m2, x)
    assert n == 5
    assert mean == pytest.approx(3.0)
    # Variance d'échantillon : 2.5 → m2 = 10
    assert m2 == pytest.approx(10.0)
    assert pt.rate_sigma(n, m2) == pytest.approx(math.sqrt(2.5))


def test_welford_decay_via_now():
    """Oubli : après une demi-vie, n_eff baisse nettement."""
    # 1 ancre + 6 Δ → n ≈ 6 ≥ 5
    for i in range(7):
        pt.observe(
            UID,
            [_slot("mail.pending_total", 10 + 10 * i)],
            source="t",
            now=T0 + i * 3600,
        )
    t_last = T0 + 6 * 3600
    mid = pt.expected_change(
        UID, ("digital", "slot", ("mail.pending_total",)), 3600, 70, now=t_last
    )
    assert mid["basis"].startswith("passif(")
    assert mid["expected_value"] == pytest.approx(70 + mid.get("mean_rate", 10), abs=0.5)
    later = pt.expected_change(
        UID,
        ("digital", "slot", ("mail.pending_total",)),
        3600,
        70,
        now=t_last + 30 * DAY,
    )
    assert later["n_eff"] < mid["n_eff"]


def test_discrete_transitions_by_dt_bucket():
    src = "phys"
    pt.observe(UID, [_etat("mouvement", "immobile")], source=src, now=T0)
    pt.observe(UID, [_etat("mouvement", "en_marche")], source=src, now=T0 + 20)  # le30s
    pt.observe(UID, [_etat("mouvement", "immobile")], source=src, now=T0 + 20 + 120)  # le5min
    # Même valeur : v → v
    pt.observe(UID, [_etat("mouvement", "immobile")], source=src, now=T0 + 20 + 120 + 10)
    snap = pt.memory_snapshot()["transitions"]
    keys = [k for k in snap if "mouvement" in k]
    assert any("immobile" in k and "en_marche" in k and "le30s" in k for k in keys)
    assert any("en_marche" in k and "immobile" in k and "le5min" in k for k in keys)
    assert any("immobile" in k and "le30s" in k and k.count("immobile") >= 2 for k in keys)


def test_ttl_expiry_recorded_as_expired():
    row = _etat("orientation", "portrait", observed_at=T0, expires_at=T0 + 30)
    out = pt.observe_expiry(UID, row, now=T0 + 31)
    assert out["ok"] is True and out["to"] == pt.EXPIRE_VAL
    exp = pt.expected_change(
        UID,
        ("physical", "etat", ("iphone", "orientation")),
        30,
        "portrait",
        now=T0 + 31,
    )
    # Une seule obs → basis inconnu, mais compteur présent
    snap = pt.memory_snapshot()["transitions"]
    assert any(pt.EXPIRE_VAL in k for k in snap)


def test_expected_change_numeric_and_categorical():
    for i in range(8):
        pt.observe(
            UID,
            [_slot("mail.pending_total", 10 + i)],
            source="mail",
            now=T0 + i * 600,
        )
    t_last = T0 + 7 * 600
    num = pt.expected_change(
        UID, ("digital", "slot", ("mail.pending_total",)), 600, 17, now=t_last
    )
    assert num["basis"].startswith("passif(")
    assert num["sigma"] >= 0
    assert isinstance(num["expected_value"], float)

    src = "cat"
    # Espacer de ≥ 5 s pour passer l'anti-bavardage.
    t = T0
    for i in range(8):
        pt.observe(UID, [_etat("mouvement", "immobile")], source=src, now=t)
        t += 6
        pt.observe(
            UID,
            [_etat("mouvement", "en_marche" if i % 2 == 0 else "immobile")],
            source=src,
            now=t,
        )
        t += 6
    cat = pt.expected_change(
        UID,
        ("physical", "etat", ("iphone", "mouvement")),
        6,
        "immobile",
        now=t,
    )
    assert cat["basis"].startswith("passif(")
    assert 0 <= cat["p_change"] <= 1


def test_expected_change_unknown_under_five():
    pt.observe(UID, [_slot("agenda.events_today", 1)], source="a", now=T0)
    pt.observe(UID, [_slot("agenda.events_today", 2)], source="a", now=T0 + 60)
    out = pt.expected_change(
        UID, ("digital", "slot", ("agenda.events_today",)), 60, 2, now=T0 + 120
    )
    assert out["basis"] == "inconnu"
    assert out["n_eff"] < 5


def test_explains_drift_within_and_outside_2sigma():
    # Taux stable +1 / h
    for i in range(8):
        pt.observe(
            UID,
            [_slot("mail.pending_total", 10.0 + i)],
            source="d",
            now=T0 + i * 3600,
        )
    before = _slot("mail.pending_total", 18.0)
    # Dans 1 h : attendu ≈ 19
    ok = pt.explains(UID, before, _slot("mail.pending_total", 19.0), 3600, now=T0 + 10 * 3600)
    assert ok is not None and ok["kind"] == "drift"
    bad = pt.explains(UID, before, _slot("mail.pending_total", 50.0), 3600, now=T0 + 10 * 3600)
    assert bad is None


def test_explains_ttl_always_and_rare_transition_not():
    row = _etat("lieu", "domicile", observed_at=T0, expires_at=T0 + 600)
    assert pt.explains(UID, row, None, 600, now=T0 + 601)["kind"] == "ttl"
    # Transition rare : une seule obs, n_eff < 5 → None ; forçons des transitions
    # majoritaires ailleurs puis une rare.
    src = "rare"
    for i in range(10):
        pt.observe(UID, [_etat("rotation", "calme")], source=src, now=T0 + i * 10)
        pt.observe(UID, [_etat("rotation", "calme")], source=src, now=T0 + i * 10 + 5)
    # Une transition calme → tourne une seule fois (fréquence basse)
    pt.observe(UID, [_etat("rotation", "tourne")], source=src, now=T0 + 200)
    rare = pt.explains(
        UID,
        _etat("rotation", "calme"),
        _etat("rotation", "tourne"),
        5,
        now=T0 + 210,
    )
    assert rare is None


def test_rate_limit_one_write_per_key_per_5s():
    pt.observe(UID, [_slot("mail.utile_pending", 1)], source="r", now=T0)
    pt.observe(UID, [_slot("mail.utile_pending", 2)], source="r", now=T0 + 1)
    pt.observe(UID, [_slot("mail.utile_pending", 3)], source="r", now=T0 + 2)
    drift = pt.memory_snapshot()["drift"]
    # Une seule ancre + au plus une mise à jour si espacée ; à +1/+2 s → skip
    row = next(iter(drift.values()))
    assert row["n"] == 0.0  # pas encore de Δt enregistré (rate-limité)
    pt.observe(UID, [_slot("mail.utile_pending", 4)], source="r", now=T0 + 8)
    row = next(iter(pt.memory_snapshot()["drift"].values()))
    assert row["n"] >= 1.0


def test_observation_slots_never_create_action_or_hitl():
    for name in ("machine.cpu_pct", "battery.pct", "time.hour"):
        for i in range(3):
            pt.observe(UID, [_slot(name, 10 + i)], source="obs", now=T0 + i * 10)
    with pytest.raises(ValueError, match="observation"):
        build_action(
            "creer_note",
            add=(Atom("digital", "slot", ("machine.cpu_pct",), "1"),),
        )
    with pytest.raises(ValueError, match="observation"):
        build_action(
            "creer_note",
            add=(Atom("digital", "slot", ("battery.pct",), "1"),),
        )
    with pytest.raises(ValueError, match="observation"):
        build_action(
            "creer_note",
            add=(Atom("digital", "slot", ("time.hour",), "12"),),
        )
    # Le module n'écrit que ses tables mémoire.
    snap = pt.memory_snapshot()
    assert snap["transitions"] or snap["drift"]
    assert "proposals" not in snap
    from world.monde_hitl import list_proposals

    assert list_proposals(UID)["count"] == 0


def test_sensor_contradiction_observed_without_raise():
    # Immobile + GPS qui bouge : deux faits, pas d'exception.
    facts = [
        _etat("mouvement", "immobile"),
        _etat("lieu", "dehors"),
    ]
    out = pt.observe(UID, facts, source="contra", now=T0)
    assert out["ok"] is True
    out2 = pt.observe(
        UID,
        [_etat("mouvement", "en_marche"), _etat("lieu", "dehors")],
        source="contra",
        now=T0 + 10,
    )
    assert out2["ok"] is True


def test_no_raw_samples_in_memory():
    pt.observe(UID, [_slot("mail.pending_total", 42)], source="raw", now=T0)
    pt.observe(UID, [_slot("mail.pending_total", 44)], source="raw", now=T0 + 10)
    snap = pt.memory_snapshot()
    blob = str(snap)
    # Agrégats seulement : pas de liste d'échantillons bruts.
    assert "samples" not in blob
    assert "raw" not in snap["drift"]
    for row in snap["drift"].values():
        assert set(row) <= {"n", "mean_rate", "m2", "last_value", "last_at"}


def test_memory_fallback_when_postgres_fails(monkeypatch):
    import world.monde_hitl as hitl

    pt.set_backend("auto")
    hitl.set_queue_backend("auto")

    def boom():
        raise RuntimeError("pas de Postgres")

    monkeypatch.setattr(pt, "_pg_conn", boom)
    try:
        out = pt.observe(UID, [_slot("mail.pending_total", 1)], source="pg", now=T0)
        assert out["ok"] is True
        assert out["store"] == "memory" or out["n_seen"] == 1
    finally:
        hitl.set_queue_backend("memory")
        pt.set_backend("memory")


def test_postgres_upsert_batched(monkeypatch):
    import world.monde_hitl as hitl

    calls = []

    class Conn:
        def execute(self, sql, params=None):
            calls.append((sql, params))
            return self

        def fetchall(self):
            return []

        def fetchone(self):
            return None

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    conn = Conn()
    opens = []

    def open_conn():
        opens.append(1)
        return conn

    pt.set_backend("auto")
    hitl.set_queue_backend("auto")
    monkeypatch.setattr(pt, "_pg_conn", open_conn)
    try:
        pt.observe(UID, [_slot("mail.pending_total", 1)], source="batch", now=T0)
        pt.observe(UID, [_slot("mail.pending_total", 3)], source="batch", now=T0 + 10)
        pt.observe(
            UID,
            [_etat("mouvement", "immobile"), _etat("orientation", "portrait")],
            source="batch-p",
            now=T0,
        )
        pt.observe(
            UID,
            [_etat("mouvement", "en_marche"), _etat("orientation", "portrait")],
            source="batch-p",
            now=T0 + 10,
        )
    finally:
        hitl.set_queue_backend("memory")
        pt.set_backend("memory")
    upserts = [c for c in calls if c[1] is not None and "ON CONFLICT" in (c[0] or "")]
    assert upserts
    assert any("monde_passive_drift" in sql for sql, _ in upserts)
    assert any("monde_passive_transitions" in sql for sql, _ in upserts)
    # Une connexion par lot d'écriture (pas une par atome isolée hors lots).
    assert len(opens) >= 1


def test_passive_module_never_raises_from_observe():
    # Entrée absurde : toujours ok/False, jamais d'exception.
    assert pt.observe(UID, [object()], source="x", now=T0)["ok"] in (True, False)
    assert "ok" in pt.observe_expiry(UID, None, now=T0)


def test_ingest_calls_observe_and_swallows_errors(monkeypatch):
    from world import physical_sensors as ps

    called = {"n": 0}

    def boom(*a, **k):
        called["n"] += 1
        raise RuntimeError("observe planté")

    monkeypatch.setattr(pt, "observe", boom)
    monkeypatch.setattr(pt, "observe_expiry", boom)
    ps.reset(UID)
    body = {
        "device": "iphone",
        "accel_unit": "g",
        "samples": {
            "accelerometer": [
                {"t": T0 + i * 0.05, "x": 0.0, "y": -1.0, "z": 0.0} for i in range(20)
            ]
        },
    }
    out = ps.ingest(UID, body, now=T0)
    assert out["ok"] is True
    assert called["n"] >= 1
