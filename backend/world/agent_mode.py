"""Mode agent borné — agit via world_plans sur des périmètres limités.

Kill-switch : ``AGENT_MODE=1``.
Scopes (``AGENT_SCOPES``) : codeur | mail | day_pack | relations.
Auto-exec uniquement si **toutes** les actions du plan ∈ ``AGENT_AUTO_ACTIONS``.

Interdit par défaut (écriture destructive / envoi) :
  mail_send, mail_triage_apply, agenda_create, create_structured_document.

Réutilise ``ensure_world_plan`` + ``decide_plan`` — pas de nouveau framework.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID

ACTIVE = os.getenv("AGENT_MODE", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

_DEFAULT_SCOPES = "codeur,mail,day_pack,relations"
SCOPES_RAW = (os.getenv("AGENT_SCOPES") or _DEFAULT_SCOPES).strip()

# Actions autorisées en auto (lecture / scan / UI hint) — pas d'envoi mail
_DEFAULT_AUTO_ACTIONS = (
    "mail_triage_run,"
    "codeur_suivi_list,"
    "relations_pending_count,"
    "agenda_list,"
    "mcp_prospect_list,"
    "open_panel,"
    "noop,"
    "explore_sujets"
)
AUTO_ACTIONS_RAW = (os.getenv("AGENT_AUTO_ACTIONS") or _DEFAULT_AUTO_ACTIONS).strip()

MAX_PER_HOUR = max(1, int(os.getenv("AGENT_MAX_PER_HOUR", "6") or "6"))
NOTIFY = os.getenv("AGENT_NOTIFY", "1").strip().lower() not in {
    "",
    "0",
    "false",
    "no",
    "off",
}
DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)

_STATE_PATH = Path(
    os.getenv("AGENT_MODE_STATE")
    or (Path(__file__).resolve().parent.parent / "data" / "agent_mode.json")
)

# kind DecideNext → scope
_KIND_SCOPE: dict[str, str] = {
    "codeur": "codeur",
    "mail_utile": "mail",
    "day_goal_seed": "day_pack",
    "day_goal_inbox": "day_pack",
}

_GOAL_SCOPE: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)codeur|slack\s*→\s*codeur|pitch"), "codeur"),
    (re.compile(r"(?i)triage|mails?\s+utiles|tri\s+mail"), "mail"),
    (re.compile(r"(?i)relation_candidates|consolidation|densifier\s+le\s+graphe"), "relations"),
    (re.compile(r"(?i)agenda|objectifs?\s+du\s+jour|pack\s+du\s+jour|mandat"), "day_pack"),
]

_FORBIDDEN = frozenset(
    {
        "mail_send",
        "mail_triage_apply",
        "agenda_create",
        "create_structured_document",
        "draft_mail",  # pas d'envoi différé auto non plus
        "tool",  # plans LLM (read_page / fill_relations…) → HITL humain
        "enrich_doc_urls",
        "fill_doc_relations",
        "fill_relations",
    }
)


def _parse_csv(raw: str) -> set[str]:
    return {p.strip().casefold() for p in (raw or "").split(",") if p.strip()}


def configured_scopes() -> set[str]:
    return _parse_csv(SCOPES_RAW)


def configured_auto_actions() -> set[str]:
    return _parse_csv(AUTO_ACTIONS_RAW) - {a.casefold() for a in _FORBIDDEN}


def _load() -> dict[str, Any]:
    try:
        raw = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save(state: dict[str, Any]) -> None:
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    _STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _user_bucket(state: dict[str, Any], user_id: str) -> dict[str, Any]:
    users = dict(state.get("users") or {})
    return dict(users.get(user_id) or {})


def is_active(user_id: str | None = None) -> bool:
    """ACTIF si env ON, ou override runtime user (enable sans restart)."""
    if ACTIVE:
        return True
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    bucket = _user_bucket(_load(), uid)
    return bool(bucket.get("enabled"))


def effective_scopes(user_id: str | None = None) -> set[str]:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    bucket = _user_bucket(_load(), uid)
    override = bucket.get("scopes")
    if isinstance(override, list) and override:
        return {str(s).casefold() for s in override if str(s).strip()}
    return configured_scopes()


def enable(
    user_id: str,
    *,
    scopes: list[str] | None = None,
    on: bool = True,
) -> dict[str, Any]:
    """Active / coupe le mode agent pour un user (runtime, sans .env)."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    st = _load()
    users = dict(st.get("users") or {})
    bucket = dict(users.get(uid) or {})
    bucket["enabled"] = bool(on)
    if scopes is not None:
        bucket["scopes"] = [str(s).strip() for s in scopes if str(s).strip()]
    bucket["updated_at"] = datetime.now(timezone.utc).isoformat()
    users[uid] = bucket
    st["users"] = users
    _save(st)
    return status(uid)


def scope_for_move(move: dict[str, Any]) -> str | None:
    kind = str(move.get("kind") or "").casefold()
    if kind in _KIND_SCOPE:
        return _KIND_SCOPE[kind]
    goal = str(move.get("goal") or move.get("title") or "")
    for rx, scope in _GOAL_SCOPE:
        if rx.search(goal):
            return scope
    return None


def scope_for_goal(goal: str) -> str | None:
    return scope_for_move({"goal": goal})


def move_allowed(move: dict[str, Any], user_id: str | None = None) -> bool:
    if not is_active(user_id):
        return False
    scope = scope_for_move(move)
    if not scope:
        return False
    return scope in effective_scopes(user_id)


def plan_steps_auto_ok(steps: list | None) -> tuple[bool, list[str]]:
    """True si toutes les actions sont dans l'allowlist (et aucune interdite)."""
    allowed = configured_auto_actions()
    types: list[str] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        action = step.get("action") or {}
        if not isinstance(action, dict):
            continue
        atype = str(action.get("type") or "").casefold()
        if not atype:
            continue
        types.append(atype)
        if atype in _FORBIDDEN or atype not in allowed:
            return False, types
    return (len(types) > 0), types


def _hour_bucket() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")


def rate_ok(user_id: str) -> bool:
    st = _load()
    bucket = _user_bucket(st, user_id)
    hour = _hour_bucket()
    ticks = bucket.get("ticks") or {}
    if not isinstance(ticks, dict):
        ticks = {}
    return int(ticks.get(hour) or 0) < MAX_PER_HOUR


def _record_tick(user_id: str, meta: dict[str, Any]) -> None:
    st = _load()
    users = dict(st.get("users") or {})
    bucket = dict(users.get(user_id) or {})
    hour = _hour_bucket()
    ticks = dict(bucket.get("ticks") or {})
    ticks[hour] = int(ticks.get(hour) or 0) + 1
    # garde 6h
    for k in list(ticks.keys()):
        if k < hour and len(ticks) > 6:
            ticks.pop(k, None)
    bucket["ticks"] = ticks
    hist = list(bucket.get("history") or [])
    hist.append({**meta, "at": datetime.now(timezone.utc).isoformat()})
    bucket["history"] = hist[-40:]
    bucket["last"] = hist[-1]
    users[user_id] = bucket
    st["users"] = users
    _save(st)


def _extract_plan_id(plan_out: dict[str, Any] | None) -> str | None:
    if not plan_out or not isinstance(plan_out, dict):
        return None
    data = plan_out.get("data")
    if isinstance(data, dict) and data.get("id"):
        return str(data["id"])
    if plan_out.get("id"):
        return str(plan_out["id"])
    return None


def _load_plan_steps(user_id: str, plan_id: str) -> list | None:
    try:
        from db import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                """
                SELECT steps, statut, goal FROM world_plans
                WHERE user_id = %s AND id = %s
                """,
                (user_id, plan_id),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return None
        row = dict(row) if not isinstance(row, dict) else row
        if str(row.get("statut") or "") != "pending":
            return None
        steps = row.get("steps")
        if isinstance(steps, str):
            steps = json.loads(steps)
        return list(steps or [])
    except Exception:
        return None


def try_auto_execute_plan(
    user_id: str,
    plan_out: dict[str, Any] | None,
    move: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Si mode agent + scope + actions OK → ``decide_plan(accept=True)``."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    move = move or {}
    if not is_active(uid):
        return {"ok": False, "skipped": True, "reason": "agent_inactive"}
    if not move_allowed(move, uid):
        return {
            "ok": False,
            "skipped": True,
            "reason": "out_of_scope",
            "scope": scope_for_move(move),
        }
    if not rate_ok(uid):
        return {"ok": False, "skipped": True, "reason": "rate_limited", "max": MAX_PER_HOUR}

    pid = _extract_plan_id(plan_out)
    if not pid:
        return {"ok": False, "skipped": True, "reason": "no_plan_id"}

    steps = _load_plan_steps(uid, pid)
    if steps is None:
        # Plan dédupliqué / déjà tranché
        return {"ok": False, "skipped": True, "reason": "plan_not_pending"}

    ok_actions, types = plan_steps_auto_ok(steps)
    if not ok_actions:
        return {
            "ok": False,
            "skipped": True,
            "reason": "actions_not_auto",
            "actions": types,
        }

    from world.plan import decide_plan

    decided = decide_plan(uid, pid, accept=True)
    scope = scope_for_move(move) or scope_for_goal(str(move.get("goal") or ""))
    meta = {
        "plan_id": pid,
        "scope": scope,
        "actions": types,
        "decide_ok": bool(decided.get("ok")),
        "goal": str(move.get("goal") or "")[:120],
    }
    _record_tick(uid, meta)

    if NOTIFY and decided.get("ok"):
        try:
            from world.decision import notify_owner

            notify_owner(
                uid,
                title=f"Mode agent · {scope or '?'}",
                body="",
                eu=float(move.get("eu") or 0.0),
                kind=str(move.get("kind") or "plan"),
                goal=str(move.get("goal") or ""),
                extra=(
                    f"J'ai exécuté le plan (actions : {', '.join(types)}). "
                    "Périmètre limité — pas d'envoi mail / pas d'apply triage."
                ),
            )
        except Exception:
            pass

    return {
        "ok": bool(decided.get("ok")),
        "auto_accepted": bool(decided.get("ok")),
        "plan_id": pid,
        "scope": scope,
        "actions": types,
        "decide": decided,
    }


def drain_pending(
    user_id: str,
    *,
    limit: int = 3,
) -> dict[str, Any]:
    """Accepte auto les plans pending déjà auto-safe dans les scopes actifs."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    if not is_active(uid):
        return {"ok": True, "skipped": True, "reason": "agent_inactive", "drained": []}
    if not rate_ok(uid):
        return {"ok": True, "skipped": True, "reason": "rate_limited", "drained": []}

    from world.plan import list_plans

    listed = list_plans(uid, statut="pending", limit=20) or {}
    rows = listed.get("data") or []
    drained: list[dict[str, Any]] = []
    scopes = effective_scopes(uid)

    for row in rows:
        if len(drained) >= limit:
            break
        if not isinstance(row, dict):
            continue
        goal = str(row.get("goal") or "")
        scope = scope_for_goal(goal)
        if not scope or scope not in scopes:
            continue
        steps = row.get("steps")
        if isinstance(steps, str):
            try:
                steps = json.loads(steps)
            except Exception:
                continue
        ok_actions, types = plan_steps_auto_ok(list(steps or []))
        if not ok_actions:
            continue
        move = {"kind": scope if scope != "relations" else "plan", "goal": goal}
        fake_plan = {"data": {"id": row.get("id")}}
        out = try_auto_execute_plan(uid, fake_plan, move)
        if out.get("auto_accepted"):
            drained.append(out)
        if not rate_ok(uid):
            break

    return {"ok": True, "drained": drained, "n": len(drained)}


def agent_tick(
    user_id: str | None = None,
    *,
    force: bool = False,
    execute: bool = True,
    drain: bool = True,
) -> dict[str, Any]:
    """Un tour agent : DecideNext (forcé si besoin) + drain plans auto-safe."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    if not is_active(uid) and not force:
        return {
            "ok": True,
            "skipped": True,
            "reason": "agent_inactive",
            "reply": (
                "Mode agent inactif. Dis « active le mode agent » "
                "ou mets AGENT_MODE=1."
            ),
            "status": status(uid),
        }

    # force enable for this tick only when force=True and env/runtime off
    if force and not is_active(uid):
        enable(uid, on=True)

    from world.decision import decide_next, ensure_daily_pack, rank_moves

    # Seed pack du jour si pas encore ensured (idempotent) avant collect/rank
    pack_ensure = ensure_daily_pack(uid)

    # Filtre preview : coups dans le scope
    ranked = rank_moves(uid, limit=8)
    top = ranked.get("top") or []
    in_scope = [m for m in top if move_allowed(m, uid)]
    # DecideNext : force=True pour ignorer DECIDE_ACTIVE=0 quand agent ON
    decided = decide_next(uid, execute=execute, force=True)

    drain_out = None
    if drain and execute:
        drain_out = drain_pending(uid, limit=2)

    chosen = decided.get("chosen")
    scope = scope_for_move(chosen) if isinstance(chosen, dict) else None
    reply_bits = [
        decided.get("reply") or "Tour agent terminé.",
    ]
    if (decided.get("executed") or {}).get("mode") == "agent_plan":
        reply_bits.append(
            f"Plan exécuté automatiquement (scope {scope or '?'})."
        )
    if drain_out and drain_out.get("n"):
        reply_bits.append(f"{drain_out['n']} plan(s) pending drainé(s).")

    return {
        "ok": True,
        "agent": True,
        "scopes": sorted(effective_scopes(uid)),
        "in_scope_preview": [
            {"kind": m.get("kind"), "title": m.get("title"), "scope": scope_for_move(m)}
            for m in in_scope[:5]
        ],
        "pack_ensure": pack_ensure,
        "decide": decided,
        "drain": drain_out,
        "reply": " ".join(str(b) for b in reply_bits if b),
        "status": status(uid),
    }


def status(user_id: str | None = None) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    bucket = _user_bucket(_load(), uid)
    hour = _hour_bucket()
    ticks = bucket.get("ticks") or {}
    used = int(ticks.get(hour) or 0) if isinstance(ticks, dict) else 0
    return {
        "ok": True,
        "env_active": ACTIVE,
        "active": is_active(uid),
        "runtime_enabled": bool(bucket.get("enabled")),
        "scopes": sorted(effective_scopes(uid)),
        "auto_actions": sorted(configured_auto_actions()),
        "forbidden": sorted(_FORBIDDEN),
        "max_per_hour": MAX_PER_HOUR,
        "used_this_hour": used,
        "rate_ok": used < MAX_PER_HOUR,
        "notify": NOTIFY,
        "last": bucket.get("last"),
        "user_id": uid,
    }


# —— Tools registry (signatures stables) ——


def agent_status(user_id: str = "", **_extra) -> dict[str, Any]:
    del _extra
    return status(user_id or DEFAULT_USER)


def agent_enable(
    user_id: str = "",
    *,
    on: bool = True,
    scopes: str | list[str] | None = None,
    **_extra,
) -> dict[str, Any]:
    """Active/coupe le mode agent. ``scopes`` = CSV ou liste."""
    del _extra
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    scope_list: list[str] | None = None
    if isinstance(scopes, str) and scopes.strip():
        scope_list = [s.strip() for s in scopes.split(",") if s.strip()]
    elif isinstance(scopes, list):
        scope_list = [str(s).strip() for s in scopes if str(s).strip()]
    out = enable(uid, scopes=scope_list, on=bool(on))
    out["reply"] = (
        f"Mode agent {'activé' if on else 'coupé'}"
        f" — scopes : {', '.join(out.get('scopes') or [])}."
        if on
        else "Mode agent coupé."
    )
    return out


def agent_tick_tool(
    user_id: str = "",
    *,
    force: bool = False,
    execute: bool = True,
    drain: bool = True,
    **_extra,
) -> dict[str, Any]:
    del _extra
    return agent_tick(
        user_id or DEFAULT_USER,
        force=bool(force),
        execute=bool(execute),
        drain=bool(drain),
    )
