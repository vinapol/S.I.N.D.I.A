"""Gate HITL des plans — fail-closed, liste blanche lecture seule.

Routage intent→outil reste déterministe (pas de poids ``route_vers``).
Ici on décide seulement si un plan déjà formé peut s'auto-exécuter.

Règle : auto **uniquement** si **toutes** les actions ∈ ``AUTO_SAFE_ACTIONS``
(lecture / listage / UI). Tout effet de bord, outil inconnu, ou contenu
non fiable → HITL. E[U] / p restent des signaux de doute additionnels,
jamais une autorisation d'écrire.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from world.eu import expected_utility

_log = logging.getLogger("sindia.plan_gate")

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
# Prior si aucune statistique humaine (informatif seulement — pas une autorisation)
DEFAULT_P = float(os.getenv("PLAN_GATE_DEFAULT_P") or "0.72")

# Auto-exec : lecture / listage / UI uniquement (pas d'écriture, mail, code, mémoire)
_DEFAULT_AUTO_SAFE = (
    "noop,"
    "open_panel,"
    "agenda_list,"
    "mail_list,"
    "mail_triage_run,"
    "mcp_prospect_list,"
    "relations_pending_count,"
    "codeur_suivi_list,"
    "explore_sujets,"
    "recall_memory,"
    "system_stats,"
    "read_page,"
    "read_site,"
    "web_search,"
    "read_local_file,"
    "read_document,"
    "list_files,"
    "list_agenda"
)


def _parse_csv(raw: str) -> frozenset[str]:
    return frozenset(
        p.strip().casefold() for p in (raw or "").split(",") if p.strip()
    )


AUTO_SAFE_ACTIONS = _parse_csv(
    os.getenv("WORLD_PLAN_AUTO_SAFE") or _DEFAULT_AUTO_SAFE
)

# Toujours HITL — suppression / envoi / écriture irréversible (filet redondant)
DESTRUCTIVE_ACTIONS = frozenset(
    {
        "mail_send",
        "confirm_mail",
        "mail_triage_apply",
        "cad_delete_mesh",
        "ide_workspace_delete",
        "delete_invoice_draft",
        "ide_fs_write",
        "ide_exec",
        "scaffold_tool",
        "code_plan_write",
        "create_file",
        "create_memory",
        "draft_mail",
        "agenda_create",
        "create_structured_document",
        "fill_doc_relations",
        "fill_relations",
        "enrich_doc_urls",
        "save_document",
    }
)

_DESTRUCTIVE_TOOL_RE = re.compile(
    r"(?i)(^delete_|_delete$|remove_|_remove$|^drop_|unlink|rm_tree|"
    r"send_mail|mail_send|confirm_mail|send_invoice|publish_|"
    r"scaffold_tool|code_plan_write|create_file|create_memory)"
)

# Effets de bord / contenu persistant — jamais auto (même hors regex)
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
        "save_document",
        "mail_send",
        "mail_triage_apply",
    }
)

_SIDE_EFFECT_TOOLS = frozenset(
    {
        "create_memory",
        "create_file",
        "fill_relations",
        "draft_mail",
        "confirm_mail",
        "scaffold_tool",
        "code_plan_write",
        "save_document",
        "write_file",
        "run_python",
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


def action_key(atype: str, tool_name: str = "") -> str:
    """Identifiant unique pour la liste blanche (outil → name, sinon type)."""
    if atype == "tool":
        return (tool_name or "").strip().casefold()
    return (atype or "").strip().casefold()


def is_auto_safe_action(atype: str, tool_name: str = "") -> bool:
    key = action_key(atype, tool_name)
    return bool(key) and key in AUTO_SAFE_ACTIONS


def is_side_effect_action(atype: str, tool_name: str = "") -> bool:
    if atype in _SIDE_EFFECT_ACTIONS or atype in DESTRUCTIVE_ACTIONS:
        return True
    if atype == "tool" and tool_name:
        name = tool_name.casefold()
        if name in _SIDE_EFFECT_TOOLS or name in DESTRUCTIVE_ACTIONS:
            return True
        if _DESTRUCTIVE_TOOL_RE.search(name):
            return True
    return False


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


def plan_unsafe_actions(steps: list[Any] | None) -> list[str]:
    """Actions hors liste blanche (fail-closed)."""
    bad: list[str] = []
    for atype, tool in iter_step_actions(steps):
        if not is_auto_safe_action(atype, tool):
            bad.append(tool or atype or "?")
    return bad


def estimate_plan_eu(
    user_id: str,
    steps: list[Any] | None,
    *,
    priority_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """E[U] déterministe du plan (signal de doute, pas une autorisation d'écrire).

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
        1 for atype, tool in actions if is_side_effect_action(atype, tool)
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
    """Décide auto vs HITL — fail-closed.

    Auto seulement si : AUTO activé + étapes OK + **toutes** les actions
    ∈ liste blanche lecture + pas destructif + pas de doute p/E[U].
    """
    _ = goal
    destructive, dest_hits = plan_is_destructive(steps)
    unsafe = plan_unsafe_actions(steps)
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

    def _hitl(
        reason: str,
        *,
        destructive_flag: bool = False,
        doubt_flag: bool = False,
        extra_doubt: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "auto": False,
            "hitl": True,
            "reason": reason,
            "destructive": destructive_flag or destructive,
            "doubt": doubt_flag or doubt,
            "destructive_actions": dest_hits,
            "unsafe_actions": unsafe,
            "doubt_reasons": list(extra_doubt or doubt_reasons),
            "eu_detail": eu_detail,
        }

    if not AUTO_ENABLED:
        return _hitl(
            "WORLD_PLAN_AUTO=0",
            doubt_flag=True,
            extra_doubt=["auto désactivé"],
        )

    if not actions_ok(steps):
        return _hitl("doute : étapes incomplètes ou vides", doubt_flag=True)

    if destructive or any(is_side_effect_action(a, t) for a, t in iter_step_actions(steps)):
        hits = dest_hits or [
            (t or a)
            for a, t in iter_step_actions(steps)
            if is_side_effect_action(a, t)
        ]
        return _hitl(
            "effet de bord : " + ", ".join(hits[:4]),
            destructive_flag=True,
        )

    if unsafe:
        return _hitl(
            "hors liste blanche : " + ", ".join(unsafe[:4]),
            doubt_flag=True,
            extra_doubt=["actions non autorisées en auto"] + unsafe[:4],
        )

    if doubt:
        return _hitl("doute : " + "; ".join(doubt_reasons[:3]), doubt_flag=True)

    return {
        "auto": True,
        "hitl": False,
        "reason": "auto (lecture seule)",
        "destructive": False,
        "doubt": False,
        "destructive_actions": [],
        "unsafe_actions": [],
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


def safe_apply_plan_funnel(
    intent: str,
    payload: dict[str, Any] | None,
    message: str,
) -> tuple[str, dict[str, Any]]:
    """Funnel avec fail-closed : en cas d'erreur, forcer PLANIFY si actionnable."""
    try:
        return apply_plan_funnel(intent, payload, message)
    except Exception as exc:
        _log.warning("plan funnel erreur (%s) — fail-closed", exc)
        out = dict(payload or {})
        if should_funnel_to_plan(intent):
            msg = (message or "").strip() or str(
                out.get("content") or out.get("goal") or ""
            )
            out["goal"] = msg
            out["content"] = msg
            out["text"] = msg
            out["query"] = None
            out["funneled_from"] = (intent or "").strip().upper()
            out["funnel_error"] = str(exc)[:200]
            return "PLANIFY", out
        out["funnel_error"] = str(exc)[:200]
        return intent, out
