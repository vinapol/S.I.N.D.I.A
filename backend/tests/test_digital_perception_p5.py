"""P5 — perception web/docs/code structurée dans s_t."""

from __future__ import annotations

from datetime import datetime, timezone

from world.digital_state import build_digital_state


FIXED_T = datetime(2026, 11, 29, 18, 0, 0, tzinfo=timezone.utc)

LEGACY = {
    "ok": True,
    "user_id": "moise",
    "machine": {"mesures": [], "causal": {}},
    "memoire": {
        "faits_recents": [
            {"content": "a", "provenance": "web"},
            {"content": "b", "provenance": "doc"},
            {"content": "c", "provenance": "user"},
        ],
        "par_provenance": {"web": 4, "doc": 2, "user": 1},
    },
    "code": {
        "snippets_passed": [{"sujet": "x"}, {"sujet": "y"}],
        "exploration": {
            "active": True,
            "files_remaining": 3,
            "web": {"pending": 2, "active": True},
        },
    },
    "mail": {},
    "graphe": {"pairs": 1},
}


def test_p5_slots_projected():
    st = build_digital_state("moise", legacy=LEGACY, now=FIXED_T, mail_brief={})
    slots = st["slots"]
    assert slots["web.facts_recent_n"]["value"] == 4.0
    assert slots["doc.facts_recent_n"]["value"] == 2.0
    assert slots["code.snippets_passed_n"]["value"] == 2.0
    assert slots["web.wander_active"]["value"] == 1.0
    assert slots["code.exploration_active"]["value"] == 1.0
    assert slots["web.facts_recent_n"]["source"] == "memory:provenance:web"
    assert slots["doc.facts_recent_n"]["source"] == "memory:provenance:doc"
