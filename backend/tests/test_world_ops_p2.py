"""P2 — opérateurs d'état HITL (world/ops.py)."""

from __future__ import annotations

from datetime import datetime, timezone

import world.ops as ops
from world.digital_state import build_digital_state


FIXED_T = datetime(2026, 11, 29, 15, 0, 0, tzinfo=timezone.utc)

BASE_LEGACY = {
    "ok": True,
    "user_id": "moise",
    "machine": {
        "mesures": [
            {
                "metrique": "cpu_pct",
                "valeur": 80.0,
                "unite": "%",
                "anomalie": False,
                "mesure_at": FIXED_T.isoformat(),
                "source": "machine",
            }
        ],
        "causal": {"active_rules": 0},
    },
    "memoire": {"faits_recents": []},
    "code": {"exploration": {}},
    "mail": {"pending": 3, "promo": 1, "utile": 2},
    "graphe": {},
}


def setup_function():
    ops.clear_ops_store()


def test_apply_op_set_and_delta_pure():
    st = build_digital_state(
        "moise", legacy=BASE_LEGACY, now=FIXED_T, mail_brief=BASE_LEGACY["mail"]
    )
    op_set = ops.make_op(kind="set", slot_id="machine.cpu_pct", value=50.0)
    st2 = ops.apply_op(st, op_set)
    assert st["slots"]["machine.cpu_pct"]["value"] == 80.0  # original intact
    assert st2["slots"]["machine.cpu_pct"]["value"] == 50.0

    op_delta = ops.make_op(kind="delta", slot_id="mail.utile_pending", delta=-1.0)
    st3 = ops.apply_op(st2, op_delta)
    assert st3["slots"]["mail.utile_pending"]["value"] == 1.0


def test_propose_and_decide_hitl(monkeypatch):
    monkeypatch.setattr(ops, "WORLD_OPS_ACTIVE", True)
    st = build_digital_state(
        "moise", legacy=BASE_LEGACY, now=FIXED_T, mail_brief=BASE_LEGACY["mail"]
    )
    monkeypatch.setattr(ops, "build_digital_state", lambda *a, **k: st)

    prop = ops.propose_op(
        "moise",
        kind="clamp_max",
        slot_id="machine.cpu_pct",
        value=60.0,
        reason="baisser cpu",
    )
    assert prop["ok"] and prop["statut"] == "pending"
    op_id = prop["op"]["op_id"]
    assert ops.list_pending_ops("moise")["count"] == 1

    rejected = ops.decide_op("moise", op_id, accept=False)
    assert rejected["statut"] == "rejected"
    assert ops.list_pending_ops("moise")["count"] == 0

    prop2 = ops.propose_op(
        "moise", kind="set", slot_id="mail.utile_pending", value=0.0, reason="inbox"
    )
    import world.continuous as cont

    cont.clear_cache()
    cont._cache["moise"] = dict(st)
    acc = ops.decide_op("moise", prop2["op"]["op_id"], accept=True)
    assert acc["statut"] == "accepted"
    assert cont.get_cached_state("moise")["slots"]["mail.utile_pending"]["value"] == 0.0


def test_ops_from_plan_steps_explicit_and_heuristic():
    steps = [
        {
            "label": "Traiter mails utiles",
            "op": {"kind": "set", "slot_id": "mail.utile_pending", "value": 0},
        },
        {"label": "Baisser la charge CPU"},
    ]
    out = ops.ops_from_plan_steps(steps)
    assert len(out) == 2
    assert out[0]["slot_id"] == "mail.utile_pending"
    assert out[1]["slot_id"] == "machine.cpu_pct"
    assert out[1]["kind"] == "clamp_max"


def test_flag_off_blocks_propose(monkeypatch):
    monkeypatch.setattr(ops, "WORLD_OPS_ACTIVE", False)
    assert ops.propose_op("moise", kind="set", slot_id="machine.cpu_pct", value=1)[
        "ok"
    ] is False


def test_decision_lists_pending_ops(monkeypatch):
    monkeypatch.setattr(ops, "WORLD_OPS_ACTIVE", True)
    st = build_digital_state(
        "moise", legacy=BASE_LEGACY, now=FIXED_T, mail_brief=BASE_LEGACY["mail"]
    )
    monkeypatch.setattr(ops, "build_digital_state", lambda *a, **k: st)
    ops.propose_op("moise", kind="set", slot_id="mail.utile_pending", value=0.0)

    import world.decision as dec

    monkeypatch.setattr(
        dec,
        "collect_legal_moves",
        dec.collect_legal_moves,  # real
    )
    # Avoid network/DB side paths: stub other collectors via empty returns
    monkeypatch.setattr(
        "world.slack_codeur.list_codeur_suivi",
        lambda **k: {"data": []},
        raising=False,
    )

    moves = dec.collect_legal_moves("moise")
    kinds = {m.get("kind") for m in moves}
    assert "state_op" in kinds
