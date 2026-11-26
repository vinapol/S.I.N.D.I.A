"""Apprentissage plans — symboles d'objectif ∈ scenario × poids."""

from __future__ import annotations

import re
from typing import Any

from core.relations_store import bump_instance, get_instance_poids, norm_symbol

PLAN_SETS = frozenset(
    {"plan", "mail", "code", "prospection", "organisation", "scenario"}
)

DELTA_SUCCESS = 0.15
DELTA_ERROR = -0.2
MAX_SYMBOLS = 8

_STOP = frozenset(
    {
        "pour",
        "avec",
        "dans",
        "une",
        "des",
        "les",
        "sur",
        "par",
        "pas",
        "plan",
        "faire",
        "veux",
        "voudrais",
        "peux",
        "svp",
        "please",
        "the",
        "and",
        "for",
        "mes",
        "mon",
        "ton",
        "ses",
        "nos",
        "vos",
        "leur",
        "cette",
        "ce",
        "cet",
    }
)
_WORD = re.compile(r"[A-Za-zÀ-ÿ_][A-Za-zÀ-ÿ0-9_]{2,}")


def extract_goal_symbols(goal: str, scenario: str = "", *, limit: int = MAX_SYMBOLS) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def push(sym: str, ens: str) -> None:
        s = norm_symbol(sym or "")
        ens_n = norm_symbol(ens or "")
        if not s or ens_n not in PLAN_SETS or s in _STOP or len(s) < 2:
            return
        key = (s, ens_n)
        if key in seen:
            return
        seen.add(key)
        out.append({"symbol": s, "set_name": ens_n})

    sc = norm_symbol(scenario or "plan")
    if sc:
        push(sc, "scenario")
        push(sc, "plan")
    for m in _WORD.finditer(goal or ""):
        if len(out) >= limit:
            break
        push(m.group(0), sc if sc in PLAN_SETS else "plan")
    return out[:limit]


def learn_from_decide(
    user_id: str,
    *,
    ok: bool,
    goal: str = "",
    scenario: str = "",
) -> dict[str, Any]:
    items = extract_goal_symbols(goal, scenario)
    delta = DELTA_SUCCESS if ok else DELTA_ERROR
    bumps = []
    for it in items:
        bumps.append(
            bump_instance(user_id, it["symbol"], it["set_name"], delta)
        )
    return {"ok": True, "bumps": bumps, "items": items, "delta": delta}


def score_goal(user_id: str, goal: str, scenario: str = "") -> dict[str, Any]:
    items = extract_goal_symbols(goal, scenario)
    total = 0.0
    reasons = []
    for it in items:
        p = get_instance_poids(user_id, it["symbol"], it["set_name"])
        if p is None:
            continue
        total += float(p)
        reasons.append(f"{it['symbol']}∈{it['set_name']} ×{p:.2f}")
    return {"total": round(total, 3), "reasons": reasons, "items": items}


def train_from_history(user_id: str, *, limit: int = 80) -> dict[str, Any]:
    """Rejoue les plans acceptés / exécutés / rejetés → bump poids."""
    from db import get_connection

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT goal, scenario, statut
            FROM world_plans
            WHERE user_id = %s
              AND statut IN ('accepted', 'executed', 'rejected')
            ORDER BY COALESCE(decided_at, created_at) DESC
            LIMIT %s
            """,
            (user_id, max(1, min(limit, 200))),
        ).fetchall()
    except Exception as e:
        return {"ok": False, "error": str(e), "trained": 0}
    finally:
        conn.close()

    trained = 0
    for r in rows or []:
        statut = r["statut"] if isinstance(r, dict) else r[2]
        goal = r["goal"] if isinstance(r, dict) else r[0]
        scenario = r["scenario"] if isinstance(r, dict) else r[1]
        ok = statut in ("accepted", "executed")
        out = learn_from_decide(
            user_id, ok=ok, goal=str(goal or ""), scenario=str(scenario or "")
        )
        if out.get("bumps"):
            trained += 1
    return {"ok": True, "trained": trained, "scanned": len(rows or [])}
