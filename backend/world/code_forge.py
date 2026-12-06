"""Plans de code + demandes d'outils (HITL, sans hot-reload).

S0 : plus d'écriture runtime sous ``tools/user/`` ni de mutation du
registry. Les demandes passent par ``world.tool_request`` — Sindia
formalise, Cursor fournit via PR.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID

_PLANS_DIR = Path(
    os.getenv("CODE_FORGE_PLANS_DIR")
    or (Path(__file__).resolve().parent.parent / "data" / "code_plans")
)

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


def _slug_tool_name(raw: str) -> str:
    s = (raw or "").strip().casefold()
    s = re.sub(r"[^a-z0-9_]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    if not s:
        s = "custom_tool"
    if s[0].isdigit():
        s = f"tool_{s}"
    return s[:40]


def extract_tool_intent(message: str) -> dict[str, str]:
    """Parse « crée un outil X qui fait Y » / « plan de code pour Z »."""
    msg = (message or "").strip()
    name = ""
    purpose = msg
    m = re.search(
        r"(?i)(?:cr[eé]e[rs]?|code[rs]?|g[eé]n[eè]re[rs]?|scaffolde[rs]?)\s+"
        r"(?:un\s+|une\s+|l['’])?outil(?:\s+(?:python|sindia))?\s+"
        r"(?:nomm[eé]\s+|appel[eé]\s+|:\s*)?([a-zA-Z_][\w]*)?",
        msg,
    )
    if m and m.group(1):
        name = _slug_tool_name(m.group(1))
    m2 = re.search(
        r"(?i)outil\s+([a-zA-Z_][\w]*)\s+(?:qui|pour)\s+(.+)$",
        msg,
    )
    if m2:
        name = name or _slug_tool_name(m2.group(1))
        purpose = m2.group(2).strip()
    if not name:
        m3 = re.search(
            r"(?i)plan\s+de\s+code\s+(?:pour|sur|:)\s*(.+)$",
            msg,
        )
        blob = (m3.group(1) if m3 else msg)[:60]
        name = _slug_tool_name(blob) or "code_task"
    return {"name": name, "purpose": purpose[:500], "goal": msg[:300]}


def write_code_plan(
    user_id: str,
    *,
    goal: str = "",
    name: str = "",
    purpose: str = "",
    **_extra,
) -> dict[str, Any]:
    """Écrit un plan markdown sous data/code_plans/ (sans hot-load)."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    intent = extract_tool_intent(goal or purpose or name)
    tool = _slug_tool_name(name or intent["name"])
    why = (purpose or intent["purpose"] or goal or "").strip()
    _PLANS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = _PLANS_DIR / f"{stamp}_{tool}.md"
    body = (
        f"# Plan de code — `{tool}`\n\n"
        f"- User : `{uid}`\n"
        f"- Créé : {datetime.now(timezone.utc).isoformat()}\n"
        f"- Objectif : {why or goal}\n\n"
        f"## Étapes\n\n"
        f"1. Spécifier l'API du tool (`{tool}(user_id, ... ) -> dict`)\n"
        f"2. Ouvrir une demande d'outil HITL (Suivi → Outils)\n"
        f"3. Cursor implémente via PR (pas de hot-reload runtime)\n"
        f"4. Après merge : redémarrage / déploiement pour charger l'outil\n"
        f"5. HITL si effet externe (mail, write hors sandbox)\n\n"
        f"## Contrat tool\n\n"
        f"```python\n"
        f"def {tool}(user_id: str, **kwargs) -> dict:\n"
        f"    \"\"\"{why[:120]}\"\"\"\n"
        f"    return {{'ok': True, 'data': None}}\n"
        f"```\n\n"
        f"## Notes\n\n"
        f"- Pas d'envoi mail / pas d'apply triage dans le scaffold.\n"
        f"- Hot-reload désactivé (S0) : utiliser `tool_request`.\n"
    )
    path.write_text(body, encoding="utf-8")
    return {
        "ok": True,
        "path": str(path),
        "tool": tool,
        "purpose": why,
        "reply": f"Plan de code écrit : {path.name} (outil visé : {tool}).",
    }


def scaffold_user_tool(
    user_id: str,
    *,
    name: str = "",
    purpose: str = "",
    code: str = "",
    goal: str = "",
    **_extra,
) -> dict[str, Any]:
    """Crée une ``tool_request`` HITL — n'écrit plus sous tools/user/."""
    del _extra
    del code  # ancien scaffold source ; ignoré volontairement
    intent = extract_tool_intent(goal or purpose or name)
    tool = _slug_tool_name(name or intent["name"])
    if not _NAME_RE.match(tool):
        return {"ok": False, "error": f"nom d'outil invalide: {tool}"}
    why = (purpose or intent["purpose"] or goal or f"outil {tool}").strip()[:500]
    from world.tool_request import propose_request

    context: dict[str, Any] = {
        "goal": (goal or "")[:300],
        "former_path": "scaffold_user_tool",
    }
    # Hint IDE optionnel — tool_request reste la voie primaire (S0).
    try:
        from ide import config as ide_config

        if ide_config.IDE_ENABLED:
            context["ide_workspace"] = f"tool-{tool}"[:64]
    except Exception:
        pass

    out = propose_request(
        user_id or DEFAULT_USER_ID,
        intent=f"Implémenter l'outil `{tool}` : {why}",
        why=why,
        name_hint=tool,
        source="code_forge",
        context=context,
        priority=6,
        args_schema={
            "type": "object",
            "properties": {
                "user_id": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": ["user_id"],
        },
    )
    ok = bool(out.get("ok"))
    data = out.get("data") or {}
    return {
        "ok": ok,
        "tool": tool,
        "purpose": why,
        "tool_request": data,
        "deduped": bool(out.get("deduped")),
        "error": out.get("error"),
        "reply": out.get("reply")
        or (
            f"Demande d'outil `{tool}` déposée (Suivi → Outils). "
            "Pas de hot-reload : Cursor implémente via PR."
        ),
    }


def reload_user_tools(**_extra) -> dict[str, Any]:
    """Désactivé (S0) : plus de mutation runtime du registry."""
    del _extra
    return {
        "ok": False,
        "disabled": True,
        "names": [],
        "errors": ["hot-reload désactivé — utiliser tool_request + PR"],
        "n": 0,
        "reply": (
            "Le rechargement à chaud des outils utilisateur est désactivé. "
            "Ouvre une demande d'outil (Suivi → Outils) ; Cursor fournit le code via PR."
        ),
    }


def propose_code_forge_plan(
    user_id: str,
    *,
    goal: str = "",
    with_scaffold: bool = True,
    **_extra,
) -> dict[str, Any]:
    """Plan markdown + demande d'outil HITL (plus de scaffold runtime)."""
    del _extra
    intent = extract_tool_intent(goal)
    tool = intent["name"]
    purpose = intent["purpose"]
    g = goal.strip() or f"Plan de code + outil {tool} : {purpose}"

    plan_out = write_code_plan(
        user_id or DEFAULT_USER_ID,
        goal=g,
        name=tool,
        purpose=purpose,
    )
    req_out: dict[str, Any] = {"ok": True, "skipped": True}
    if with_scaffold:
        req_out = scaffold_user_tool(
            user_id or DEFAULT_USER_ID,
            name=tool,
            purpose=purpose,
            goal=g,
        )

    ok = bool(plan_out.get("ok")) and (
        bool(req_out.get("ok")) or bool(req_out.get("skipped"))
    )
    return {
        "ok": ok,
        "plan": plan_out,
        "tool_request": req_out,
        "tool": tool,
        "purpose": purpose,
        "with_scaffold": with_scaffold,
        "reply": (
            f"Plan écrit pour `{tool}`"
            + (
                " et demande d'outil déposée (Suivi → Outils)."
                if with_scaffold and req_out.get("ok")
                else "."
            )
            + " Pas de hot-reload runtime."
        ),
    }
