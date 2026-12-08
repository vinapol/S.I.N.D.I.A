"""Cycles d'auto-amélioration en tâche de fond (défaut OFF).

Si ``SELF_IMPROVE_ENABLED`` + ``SELF_IMPROVE_SCHEDULER`` : un cycle par jour
(D7) → détecte faiblesses → research sous budget → persiste propositions HITL.
"""

from __future__ import annotations

import threading
import uuid
from typing import Any

from self_improve.audit import (
    append_audit,
    check_budget,
    finish_cycle,
    reserve_cycle,
)
from self_improve.config import (
    interval_s,
    is_enabled,
    is_owner_user,
    owner_user_id,
    refresh,
    scheduler_enabled,
)
from self_improve.proposals import persist_proposal
from self_improve.research import research_weakness
from self_improve.weaknesses import detect_all, list_faiblesses

_thread: threading.Thread | None = None
_stop = threading.Event()


def _default_user() -> str:
    return owner_user_id()


def run_background_cycle(
    user_id: str = "default",
    *,
    max_research: int = 1,
    persist_detect: bool = True,
    persist_proposals: bool = True,
    require_owner: bool = True,
) -> dict[str, Any]:
    """Cycle limité : detect → research (cap) → persiste propositions HITL.

    No-op si kill switch OFF, non-owner, ou budget cycles dépassé.
    Réserve le cycle atomiquement au démarrage (anti-course parallèle).
    """
    if not is_enabled():
        return {
            "ok": True,
            "ran": False,
            "why": "self_improve_disabled",
            "proposals": [],
            "needs_hitl": False,
        }

    if require_owner and not is_owner_user(user_id):
        return {
            "ok": False,
            "ran": False,
            "error": "owner_required",
            "owner": owner_user_id(),
            "proposals": [],
            "needs_hitl": False,
        }

    gate = reserve_cycle()
    if not gate.get("ok"):
        return {
            "ok": False,
            "ran": False,
            "error": gate.get("error"),
            "exceeded": gate.get("exceeded"),
            "retry_after_s": gate.get("retry_after_s"),
            "proposals": [],
            "needs_hitl": False,
        }

    cycle_id = str(uuid.uuid4())
    refund = False
    try:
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

        # L4 — boucle lexiques (drapeaux séparés, défaut OFF)
        lexicon_gaps_out: dict[str, Any] = {
            "ok": True,
            "ran": False,
            "why": "skipped",
        }
        try:
            from self_improve.config import lexicon_loop_enabled
            from self_improve.lexicon_gaps import run_lexicon_gap_cycle

            if lexicon_loop_enabled():
                lexicon_gaps_out = run_lexicon_gap_cycle(user_id)
            else:
                lexicon_gaps_out = {
                    "ok": True,
                    "ran": False,
                    "why": "lexicon_loop_disabled",
                }
        except Exception as exc:
            lexicon_gaps_out = {
                "ok": False,
                "ran": False,
                "error": type(exc).__name__,
            }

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
                "lexicon_gaps": {
                    "ran": lexicon_gaps_out.get("ran"),
                    "n_gaps": len(lexicon_gaps_out.get("gaps") or []),
                    "web_queries_used": lexicon_gaps_out.get("web_queries_used"),
                },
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
            "lexicon_gaps": lexicon_gaps_out,
            "hitl_popup": {
                "needs_hitl": True,
                "kind": "self_improve_cycle",
                "title": "Cycle d'auto-amélioration — validation",
                "n_proposals": len(proposals),
                "proposals": proposals,
            },
        }
    except Exception:
        refund = True
        raise
    finally:
        finish_cycle(refund=refund)


def _scheduler_loop() -> None:
    uid = _default_user()
    wait_s = interval_s()
    print(
        f"[self-improve] scheduler on interval={wait_s}s user={uid}"
    )
    # Attendre l'intervalle avant le premier cycle (pas de fire immédiat au boot).
    if wait_s > 0 and _stop.wait(wait_s):
        return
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
        if wait_s > 0:
            _stop.wait(interval_s())
        else:
            # Évite un busy-loop si interval=0
            _stop.wait(1)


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
