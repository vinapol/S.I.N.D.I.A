"""Cycles d'auto-amélioration en tâche de fond (défaut OFF).

Si ``SELF_IMPROVE_ENABLED`` + ``SELF_IMPROVE_SCHEDULER`` : un cycle par jour
(D7) → détecte faiblesses → research sous budget → persiste propositions HITL.
"""

from __future__ import annotations

import os
import threading
import uuid
from typing import Any

from self_improve.audit import append_audit, check_budget, consume_budget
from self_improve.config import (
    interval_s,
    is_enabled,
    refresh,
    scheduler_enabled,
)
from self_improve.proposals import persist_proposal
from self_improve.research import research_weakness
from self_improve.weaknesses import detect_all, list_faiblesses

_thread: threading.Thread | None = None
_stop = threading.Event()

DEFAULT_USER = (
    os.getenv("SELF_IMPROVE_USER_ID")
    or os.getenv("CONSOLIDATION_USER_ID")
    or "moise"
)


def run_background_cycle(
    user_id: str = "default",
    *,
    max_research: int = 1,
    persist_detect: bool = True,
    persist_proposals: bool = True,
) -> dict[str, Any]:
    """Cycle limité : detect → research (cap) → persiste propositions HITL.

    No-op si kill switch OFF ou budget cycles dépassé (1 / jour par défaut).
    """
    if not is_enabled():
        return {
            "ok": True,
            "ran": False,
            "why": "self_improve_disabled",
            "proposals": [],
            "needs_hitl": False,
        }

    gate = check_budget(cycles=1)
    if not gate.get("ok"):
        return {
            "ok": False,
            "ran": False,
            "error": gate.get("error"),
            "exceeded": gate.get("exceeded"),
            "proposals": [],
            "needs_hitl": False,
        }

    cycle_id = str(uuid.uuid4())
    append_audit(
        "hypothesis",
        user_id=user_id,
        cycle_id=cycle_id,
        payload={"kind": "background_cycle_start"},
    )

    detected = detect_all(user_id, persist=persist_detect)
    weaknesses = list_faiblesses(user_id, statut="ouverte", limit=20).get("items") or []
    if not weaknesses and detected.get("detected"):
        weaknesses = [
            {
                "id": None,
                "module": d.get("module"),
                "symptom": d.get("symptom"),
                "hypothesis": d.get("hypothesis"),
            }
            for d in (detected.get("detected") or [])[: max_research]
        ]

    proposals: list[dict[str, Any]] = []
    stored: list[dict[str, Any]] = []
    researched = 0
    for w in weaknesses:
        if researched >= max_research:
            break
        pre = check_budget(web_queries=1)
        if not pre.get("ok"):
            break
        res = research_weakness(user_id, w, use_live_web=False)
        if res.get("ok"):
            prop = res.get("hitl") or res.get("proposal") or res
            proposals.append(prop)
            if persist_proposals:
                saved = persist_proposal(
                    user_id,
                    prop if isinstance(prop, dict) else {"raw": prop},
                    cycle_id=cycle_id,
                    summary=str(
                        (prop or {}).get("summary")
                        or (prop or {}).get("title")
                        or ""
                    ),
                )
                if saved.get("ok") and saved.get("proposal"):
                    stored.append(saved["proposal"])
            researched += 1

    consume_budget(cycles=1)

    append_audit(
        "hitl_decision",
        user_id=user_id,
        cycle_id=cycle_id,
        payload={
            "kind": "background_cycle_end",
            "n_detected": detected.get("n"),
            "n_proposals": len(proposals),
            "n_stored": len(stored),
            "needs_hitl": bool(proposals),
        },
    )

    return {
        "ok": True,
        "ran": True,
        "cycle_id": cycle_id,
        "detected": detected,
        "proposals": proposals,
        "stored": stored,
        "needs_hitl": bool(proposals),
        "hitl_popup": {
            "needs_hitl": True,
            "kind": "self_improve_cycle",
            "title": "Cycle d'auto-amélioration — validation",
            "n_proposals": len(proposals),
            "proposals": proposals,
        },
    }


def _scheduler_loop() -> None:
    uid = (DEFAULT_USER or "moise").strip() or "moise"
    wait_s = interval_s()
    print(
        f"[self-improve] scheduler on interval={wait_s}s user={uid}"
    )
    while not _stop.is_set():
        try:
            refresh()
            if is_enabled() and scheduler_enabled():
                out = run_background_cycle(uid)
                if out.get("ran"):
                    print(
                        f"[self-improve] cycle ok "
                        f"proposals={len(out.get('proposals') or [])}"
                    )
                elif out.get("error"):
                    print(f"[self-improve] cycle skip: {out.get('error')}")
        except Exception as exc:
            print(f"[self-improve] tick failed: {exc}")
        _stop.wait(interval_s())


def start_scheduler() -> bool:
    """Démarre le thread si ENABLED=1 **et** SCHEDULER=1. Idempotent."""
    global _thread
    refresh()
    if not is_enabled() or not scheduler_enabled():
        return False
    if _thread is not None and _thread.is_alive():
        return True
    _stop.clear()
    _thread = threading.Thread(
        target=_scheduler_loop,
        name="sindia-self-improve-scheduler",
        daemon=True,
    )
    _thread.start()
    return True


def stop_scheduler() -> None:
    """Arrêt propre du thread démon."""
    global _thread
    _stop.set()
    t = _thread
    _thread = None
    if t is not None and t.is_alive():
        t.join(timeout=2)


def scheduler_running() -> bool:
    return _thread is not None and _thread.is_alive()
