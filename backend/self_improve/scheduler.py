"""Cycles d'auto-amélioration en tâche de fond (défaut OFF).

Si ``SELF_IMPROVE_ENABLED`` : détecte faiblesses → éventuellement research,
sous budget ; validation via popup HITL en fin (liste de propositions).
"""

from __future__ import annotations

import uuid
from typing import Any

from self_improve.audit import append_audit, check_budget, consume_budget
from self_improve.config import is_enabled
from self_improve.research import research_weakness
from self_improve.weaknesses import detect_all, list_faiblesses


def run_background_cycle(
    user_id: str = "default",
    *,
    max_research: int = 1,
    persist_detect: bool = True,
) -> dict[str, Any]:
    """Cycle limité : detect → research (cap) → retourne propositions HITL.

    No-op si kill switch OFF ou budget cycles dépassé.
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
    # Prefer freshly detected structure if list empty but detect returned items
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
    researched = 0
    for w in weaknesses:
        if researched >= max_research:
            break
        # Budget web avant chaque research
        pre = check_budget(web_queries=1)
        if not pre.get("ok"):
            break
        res = research_weakness(user_id, w, use_live_web=False)
        if res.get("ok"):
            proposals.append(res.get("hitl") or res.get("proposal") or res)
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
            "needs_hitl": bool(proposals),
        },
    )

    return {
        "ok": True,
        "ran": True,
        "cycle_id": cycle_id,
        "detected": detected,
        "proposals": proposals,
        "needs_hitl": bool(proposals),
        "hitl_popup": {
            "needs_hitl": True,
            "kind": "self_improve_cycle",
            "title": "Cycle d'auto-amélioration — validation",
            "n_proposals": len(proposals),
            "proposals": proposals,
        },
    }
