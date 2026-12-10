"""Gate HITL des plans — destructif / doute (E[U]) / auto-accept.

Routage intent→outil reste déterministe (pas de poids ``route_vers``).
Ici on décide seulement si un plan déjà formé demande une validation humaine.
"""

from __future__ import annotations

import os
import re
from typing import Any

from world.eu import expected_utility

# Kill-switch : 0 = toujours pending (comportement historique)
AUTO_ENABLED = os.getenv("WORLD_PLAN_AUTO", "1").strip().lower() not in {
    "",
    "0",
    "false",
    "no",
    "off",
}

DOUBT_P_MIN = float(os.getenv("PLAN_DOUBT_P_MIN") or "0.45")
DOUBT_EU_MIN = float(os.getenv("PLAN_DOUBT_EU_MIN") or "0")
# Prior si aucune statistique humaine
DEFAULT_P = float(os.getenv("PLAN_GATE_DEFAULT_P") or "0.72")

# Toujours HITL — suppression / envoi / écriture irréversible
DESTRUCTIVE_ACTIONS = frozenset(
    {
        "mail_send",
        "mail_triage_apply",
        "cad_delete_mesh",
        "ide_workspace_delete",
        "delete_invoice_draft",
        "ide_fs_write",  # patch libre : risque
        "ide_exec",
    }
)

_DESTRUCTIVE_TOOL_RE = re.compile(
    r"(?i)(^delete_|_delete$|remove_|_remove$|^drop_|unlink|rm_tree|"
    r"send_mail|mail_send|send_invoice|publish_)"
)

# Coût proxy plus élevé si effet de bord (brouillon / graphe / fichier)
_SIDE_EFFECT_ACTIONS = frozenset(
    {
        "draft_mail",
        "confirm_mail",
        "create_file",
        "create_structured_document",
        "fill_doc_relations",
        "fill_relations",
        "enrich_doc_urls",
        "create_memory",
        "agenda_create",
        "scaffold_tool",
        "code_plan_write",
    }
)


def _action_type(step: dict[str, Any]) -> str:
    action = step.get("action") if isinstance(step, dict) else None
    if not isinstance(action, dict):
        return ""
    return str(action.get("type") or "").strip().casefold()


def _tool_name(step: dict[str, Any]) -> str:
    action = step.get("action") if isinstance(step, dict) else None
    if not isinstance(action, dict):
        return ""
    if str(action.get("type") or "").casefold() != "tool":
        return ""
    return str(action.get("name") or "").strip()


def iter_step_actions(steps: list[Any] | None) -> list[tuple[str, str]]:
    """Liste (atype, tool_name) pour chaque step."""
    out: list[tuple[str, str]] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        atype = _action_type(step)
        if not atype:
            continue
        out.append((atype, _tool_name(step)))
    return out


def is_destructive_step(atype: str, tool_name: str = "") -> bool:
    if atype in DESTRUCTIVE_ACTIONS:
        return True
    if atype == "tool" and tool_name and _DESTRUCTIVE_TOOL_RE.search(tool_name):
        return True
    return False


def plan_is_destructive(steps: list[Any] | None) -> tuple[bool, list[str]]:
    hits: list[str] = []
    for atype, tool in iter_step_actions(steps):
        if is_destructive_step(atype, tool):
            hits.append(tool or atype)
    return (len(hits) > 0), hits


def estimate_plan_eu(
    user_id: str,
    steps: list[Any] | None,
    *,
    priority_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """E[U] déterministe du plan (pas de tirage aléatoire).

    ``p`` : préférence humaine (planning_priority) si dispo, sinon prior fixe.
    ``utility`` / ``cost`` : proxies selon le nombre d'étapes et effets de bord.
    """
    actions = iter_step_actions(steps)
    n = max(1, len(actions))
    p = DEFAULT_P
    p_source = "prior"
    if isinstance(priority_meta, dict) and priority_meta.get("has_data"):
        try:
            p = float(priority_meta.get("score") or DEFAULT_P)
            p_source = "planning_priority"
        except (TypeError, ValueError):
            p = DEFAULT_P
    else:
        # Essai stats sur la 1ʳᵉ action native connue
        try:
            from world.action_stats import planning_priority

            for atype, _tool in actions:
                if atype and atype != "tool" and atype != "noop":
                    pri = planning_priority(user_id, atype)
                    if pri.get("has_data"):
                        p = float(pri.get("score") or DEFAULT_P)
                        p_source = f"planning_priority:{atype}"
                        priority_meta = pri
                    break
        except Exception:
            pass

    side = sum(
        1
        for atype, tool in actions
        if atype in _SIDE_EFFECT_ACTIONS
        or (atype == "tool" and tool in {"create_memory", "create_file", "fill_relations"})
    )
    utility = 40.0 + 25.0 * n
    cost = 12.0 + 18.0 * side
    detail = expected_utility(p=p, utility=utility, cost=cost)
    return {
        **detail,
        "p_source": p_source,
        "n_steps": n,
        "side_effects": side,
        "priority": priority_meta,
    }


def evaluate_plan_gate(
    user_id: str,
    steps: list[Any] | None,
    *,
    goal: str = "",
    priority_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Décide auto vs HITL.

    Retour : auto, hitl, reason, destructive, doubt, eu_detail.
    """
    _ = goal
    destructive, dest_hits = plan_is_destructive(steps)
    eu_detail = estimate_plan_eu(user_id, steps, priority_meta=priority_meta)
    p = float(eu_detail.get("p") or 0.0)
    eu = float(eu_detail.get("eu") or 0.0)

    doubt = False
    doubt_reasons: list[str] = []
    if not actions_ok(steps):
        doubt = True
        doubt_reasons.append("étapes incomplètes ou vides")
    if p < DOUBT_P_MIN:
        doubt = True
        doubt_reasons.append(f"p={p:.2f} < {DOUBT_P_MIN}")
    if eu < DOUBT_EU_MIN:
        doubt = True
        doubt_reasons.append(f"E[U]={eu:.1f} < {DOUBT_EU_MIN}")

    if not AUTO_ENABLED:
        return {
            "auto": False,
            "hitl": True,
            "reason": "WORLD_PLAN_AUTO=0",
            "destructive": destructive,
            "doubt": True,
            "destructive_actions": dest_hits,
            "doubt_reasons": ["auto désactivé"],
            "eu_detail": eu_detail,
        }

    if destructive:
        return {
            "auto": False,
            "hitl": True,
            "reason": "destructif : " + ", ".join(dest_hits[:4]),
            "destructive": True,
            "doubt": False,
            "destructive_actions": dest_hits,
            "doubt_reasons": [],
            "eu_detail": eu_detail,
        }

    if doubt:
        return {
            "auto": False,
            "hitl": True,
            "reason": "doute : " + "; ".join(doubt_reasons[:3]),
            "destructive": False,
            "doubt": True,
            "destructive_actions": [],
            "doubt_reasons": doubt_reasons,
            "eu_detail": eu_detail,
        }

    return {
        "auto": True,
        "hitl": False,
        "reason": "auto",
        "destructive": False,
        "doubt": False,
        "destructive_actions": [],
        "doubt_reasons": [],
        "eu_detail": eu_detail,
    }


def actions_ok(steps: list[Any] | None) -> bool:
    actions = iter_step_actions(steps)
    if not actions:
        return False
    for atype, tool in actions:
        if not atype:
            return False
        if atype == "tool" and not tool:
            return False
    return True


# Intents chat renvoyés vers PLANIFY (hors conversation / auth explicite)
PLAN_FUNNEL_INTENTS = frozenset(
    {
        "SEARCH_WEB",
        "READ_PAGE",
        "PROSPECT",
        "DRAFT_MAIL",
        "MAIL_TRIAGE",
        "MAIL_FOLLOW",
        "EXPLORE_WEB",
        "EXPLORE_SUJETS",
        "CREATE_FILE",
        "READ_LOCAL_FILE",
        "LIST_FILES",
        "ASSIST_CODE",
        "CREATE_STRUCTURED_DOCUMENT",
        "RESEARCH_AND_DOCUMENT",
        "AGENDA_CREATE",
        "LIST_AGENDA",
        "FILL_RELATIONS",
        "SAVE_DOCUMENT",
        "CODE_PLAN",
        "WRITE_CODE_PLAN",
    }
)

FUNNEL_ENABLED = os.getenv("WORLD_PLAN_FUNNEL", "1").strip().lower() not in {
    "",
    "0",
    "false",
    "no",
    "off",
}


def should_funnel_to_plan(intent: str) -> bool:
    if not FUNNEL_ENABLED:
        return False
    return (intent or "").strip().upper() in PLAN_FUNNEL_INTENTS


def apply_plan_funnel(
    intent: str,
    payload: dict[str, Any] | None,
    message: str,
) -> tuple[str, dict[str, Any]]:
    """Si intent actionnable → PLANIFY avec goal = message."""
    out = dict(payload or {})
    if not should_funnel_to_plan(intent):
        return intent, out
    msg = (message or "").strip() or str(out.get("content") or out.get("goal") or "")
    out["goal"] = msg
    out["content"] = msg
    out["text"] = msg
    out["query"] = None
    out["funneled_from"] = (intent or "").strip().upper()
    return "PLANIFY", out
