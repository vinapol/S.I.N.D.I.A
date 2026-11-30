"""P0 — DigitalState v1 : schéma slots + snapshots déterministes."""

from __future__ import annotations

from datetime import datetime, timezone

import world.digital_state as ds
from world import state as ws


FIXED_T = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)

FIXTURE_MESURES = [
    {
        "metrique": "cpu_pct",
        "valeur": 42.0,
        "unite": "%",
        "anomalie": False,
        "mesure_at": "2026-11-29T12:00:00+00:00",
        "source": "machine",
    },
    {
        "metrique": "ram_pct",
        "valeur": 71.5,
        "unite": "%",
        "anomalie": False,
        "mesure_at": "2026-11-29T12:00:00+00:00",
        "source": "machine",
    },
    {
        "metrique": "disk_pct",
        "valeur": 55.0,
        "unite": "%",
        "anomalie": False,
        "mesure_at": "2026-11-29T12:00:00+00:00",
        "source": "machine",
    },
    {
        "metrique": "latence_ms",
        "valeur": 18.0,
        "unite": "ms",
        "anomalie": False,
        "mesure_at": "2026-11-29T12:00:00+00:00",
        "source": "reseau",
    },
    {
        "metrique": "reachable",
        "valeur": 1.0,
        "unite": "bool",
        "anomalie": False,
        "mesure_at": "2026-11-29T12:00:00+00:00",
        "source": "reseau",
    },
    {
        "metrique": "heure_bureau",
        "valeur": 1.0,
        "unite": "bool",
        "anomalie": True,
        "mesure_at": "2026-11-29T12:00:00+00:00",
        "source": "horloge",
    },
    {
        "metrique": "mail_utile_pending",
        "valeur": 2.0,
        "unite": "",
        "anomalie": True,
        "mesure_at": "2026-11-29T12:00:00+00:00",
        "source": "sindia",
    },
]

FIXTURE_MAIL = {"pending": 5, "promo": 3, "utile": 2, "incertain": 0}

FIXTURE_LEGACY = {
    "ok": True,
    "user_id": "moise",
    "machine": {
        "user_id": "sindia-system",
        "mesures": FIXTURE_MESURES,
        "anomalies": [m for m in FIXTURE_MESURES if m.get("anomalie")],
        "causal": {"active_rules": 4, "sample": []},
    },
    "memoire": {
        "faits_recents": [{"content": "a"}, {"content": "b"}],
        "par_provenance": {"user": 2},
    },
    "code": {
        "snippets_passed": [{"sujet": "x"}],
        "exploration": {
            "active": True,
            "sujets": ["texte"],
            "files_remaining": 7,
        },
    },
    "mail": FIXTURE_MAIL,
    "graphe": {"backend": "neo4j", "subsets": 1, "instances": 2, "pairs": 9},
}


def test_schema_version_and_slot_order():
    assert ds.SCHEMA_VERSION >= 2
    assert len(ds.SLOT_ORDER) >= 20
    assert "mail.utile_pending" in ds.SLOT_ORDER
    assert "machine.cpu_pct" in ds.SLOT_ORDER
    assert "web.facts_recent_n" in ds.SLOT_ORDER
    assert "doc.facts_recent_n" in ds.SLOT_ORDER


def test_build_digital_state_deterministic_snapshot():
    a = ds.build_digital_state(
        "moise",
        legacy=FIXTURE_LEGACY,
        now=FIXED_T,
        mesures=FIXTURE_MESURES,
        mail_brief=FIXTURE_MAIL,
    )
    b = ds.build_digital_state(
        "moise",
        legacy=FIXTURE_LEGACY,
        now=FIXED_T,
        mesures=FIXTURE_MESURES,
        mail_brief=FIXTURE_MAIL,
    )
    assert a == b
    assert a["schema_version"] >= 2
    assert a["read_only"] is True
    assert a["t"] == FIXED_T.isoformat()
    assert a["user_id"] == "moise"
    assert a["slot_order"] == list(ds.SLOT_ORDER)

    slots = a["slots"]
    assert slots["machine.cpu_pct"]["value"] == 42.0
    assert slots["machine.ram_pct"]["value"] == 71.5
    assert slots["network.latence_ms"]["value"] == 18.0
    assert slots["network.reachable"]["value"] == 1.0
    assert slots["mail.utile_pending"]["value"] == 2.0
    assert slots["mail.promo_pending"]["value"] == 3.0
    assert slots["mail.pending_total"]["value"] == 5.0
    assert slots["sindia.causal_rules_active"]["value"] == 4.0
    assert slots["code.exploration_active"]["value"] == 1.0
    assert slots["code.files_remaining"]["value"] == 7.0
    assert slots["graph.pairs"]["value"] == 9.0
    assert slots["memoire.faits_sample_n"]["value"] == 2.0
    assert slots["time.heure_bureau"]["anomalie"] is True
    assert a["summary"]["n_slots"] == len(ds.SLOT_ORDER)
    assert a["summary"]["n_observed"] >= 10
    assert a["summary"]["n_anomalies"] >= 1


def test_slots_as_list_stable_order():
    state = ds.build_digital_state(
        "moise",
        legacy=FIXTURE_LEGACY,
        now=FIXED_T,
        mesures=FIXTURE_MESURES,
        mail_brief=FIXTURE_MAIL,
    )
    rows = ds.slots_as_list(state)
    assert [r["id"] for r in rows] == list(ds.SLOT_ORDER)
    vec = ds.slot_vector(state)
    assert len(vec) == len(ds.SLOT_ORDER)
    assert vec[ds.SLOT_ORDER.index("machine.cpu_pct")] == 42.0


def test_get_world_state_includes_legacy_and_state(monkeypatch):
    monkeypatch.setattr(ds, "DIGITAL_STATE_V1", True)
    monkeypatch.setattr(ws, "build_legacy_world_state", lambda _uid=None: dict(FIXTURE_LEGACY))

    st = ws.get_world_state("moise")
    assert st["ok"] is True
    assert st["digital_state_v1"] is True
    assert "machine" in st and "memoire" in st and "code" in st and "graphe" in st
    assert "legacy" in st
    assert st["legacy"]["machine"] is st["machine"]
    assert st["legacy"]["mail"] == FIXTURE_MAIL
    assert st["state"] is not None
    assert st["state"]["schema_version"] >= 2
    assert "mail.utile_pending" in st["state"]["slots"]
    # recall / chat consomment encore les clés top-level
    assert st["machine"]["mesures"][0]["metrique"] == "cpu_pct"


def test_get_world_state_flag_off_fallback_legacy(monkeypatch):
    monkeypatch.setattr(ds, "DIGITAL_STATE_V1", False)
    monkeypatch.setattr(ws, "build_legacy_world_state", lambda _uid=None: dict(FIXTURE_LEGACY))

    st = ws.get_world_state("moise")
    assert st["digital_state_v1"] is False
    assert st["state"] is None
    assert st["ok"] is True
    assert "machine" in st
    assert "legacy" in st


def test_empty_sources_yield_null_or_zero_counts():
    state = ds.build_digital_state(
        "moise",
        legacy={
            "ok": True,
            "user_id": "moise",
            "machine": {"mesures": [], "causal": {}},
            "memoire": {"faits_recents": []},
            "code": {"exploration": {}},
            "mail": {},
            "graphe": {},
        },
        now=FIXED_T,
        mesures=[],
        mail_brief={},
    )
    # Sample mémoire / provenances vides = observation 0 ; capteurs restent null.
    zero_ids = {
        "memoire.faits_sample_n",
        "web.facts_recent_n",
        "doc.facts_recent_n",
        "code.snippets_passed_n",
        "web.wander_active",
    }
    for sid in zero_ids:
        assert state["slots"][sid]["value"] == 0.0
    others = [s for sid, s in state["slots"].items() if sid not in zero_ids]
    assert all(s["value"] is None for s in others)
    assert state["summary"]["n_observed"] == len(zero_ids)
