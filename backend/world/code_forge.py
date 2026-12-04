"""Plans de code + scaffolding d'outils utilisateur.

HITL via world_plans : écrire un plan markdown, puis (optionnel) générer
un outil Python sous ``tools/user/`` et le hot-loader dans le registry.
"""

from __future__ import annotations

import ast
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID

_USER_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools" / "user"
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
        # plan de code → nom dérivé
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
    """Écrit un plan markdown sous data/code_plans/."""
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
        f"2. Écrire `tools/user/{tool}.py` (scaffold)\n"
        f"3. Enregistrer dans le registry (hot-load)\n"
        f"4. Tester via chat / `agent_tick`\n"
        f"5. HITL si effet externe (mail, write hors sandbox)\n\n"
        f"## Contrat tool\n\n"
        f"```python\n"
        f"def {tool}(user_id: str, **kwargs) -> dict:\n"
        f"    \"\"\"{why[:120]}\"\"\"\n"
        f"    return {{'ok': True, 'data': None}}\n"
        f"```\n\n"
        f"## Notes\n\n"
        f"- Pas d'envoi mail / pas d'apply triage dans le scaffold.\n"
        f"- Reload : `reload_user_tools()`.\n"
    )
    path.write_text(body, encoding="utf-8")
    return {
        "ok": True,
        "path": str(path),
        "tool": tool,
        "purpose": why,
        "reply": f"Plan de code écrit : {path.name} (outil visé : {tool}).",
    }


_TOOL_TEMPLATE = '''"""Outil utilisateur généré par SINDIA — {purpose}.

Hot-load via world.code_forge.reload_user_tools.
"""

from __future__ import annotations

from typing import Any


def {name}(user_id: str, query: str = "", **kwargs) -> dict[str, Any]:
    """{purpose}

    Args:
        user_id: identifiant SINDIA
        query: entrée libre
    """
    del kwargs
    uid = (user_id or "").strip()
    q = (query or "").strip()
    return {{
        "ok": True,
        "tool": "{name}",
        "user_id": uid,
        "query": q,
        "message": "Scaffold {name} OK — à enrichir.",
        "data": {{"echo": q}},
    }}


TOOL_NAME = "{name}"
TOOL_DOC = "{purpose}"
'''


def scaffold_user_tool(
    user_id: str,
    *,
    name: str = "",
    purpose: str = "",
    code: str = "",
    goal: str = "",
    **_extra,
) -> dict[str, Any]:
    """Écrit ``tools/user/<name>.py`` puis hot-load."""
    del _extra
    intent = extract_tool_intent(goal or purpose or name)
    tool = _slug_tool_name(name or intent["name"])
    if not _NAME_RE.match(tool):
        return {"ok": False, "error": f"nom d'outil invalide: {tool}"}
    why = (purpose or intent["purpose"] or goal or f"outil {tool}").strip()[:200]
    # Échapper pour le template
    why_safe = why.replace('"', "'")
    source = (code or "").strip() or _TOOL_TEMPLATE.format(name=tool, purpose=why_safe)
    # Sécurité : AST parse + un seul module
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"ok": False, "error": f"syntaxe Python invalide: {exc}"}
    # Interdit imports dangereux grossiers
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mod = ""
            if isinstance(node, ast.Import):
                mod = ",".join(a.name for a in node.names)
            else:
                mod = node.module or ""
            if any(
                bad in mod
                for bad in ("subprocess", "socket", "ctypes", "multiprocessing")
            ):
                return {
                    "ok": False,
                    "error": f"import interdit dans scaffold: {mod}",
                }

    _USER_TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    init = _USER_TOOLS_DIR / "__init__.py"
    if not init.exists():
        init.write_text('"""Outils utilisateur hot-loadés par SINDIA."""\n', encoding="utf-8")
    path = _USER_TOOLS_DIR / f"{tool}.py"
    if path.exists() and not os.getenv("CODE_FORGE_OVERWRITE", "").strip() in {
        "1",
        "true",
        "yes",
    }:
        return {
            "ok": False,
            "error": f"outil déjà présent: {path.name} (CODE_FORGE_OVERWRITE=1 pour écraser)",
            "path": str(path),
        }
    path.write_text(source, encoding="utf-8")
    loaded = reload_user_tools()
    return {
        "ok": True,
        "path": str(path),
        "tool": tool,
        "loaded": loaded,
        "user_id": user_id,
        "reply": (
            f"Outil `{tool}` scaffoldé dans tools/user/ "
            f"({'enregistré' if tool in (loaded.get('names') or []) else 'à recharger'})."
        ),
    }


def reload_user_tools(**_extra) -> dict[str, Any]:
    """Charge / recharge tous les modules ``tools.user.*`` dans TOOL_FUNCS."""
    del _extra
    from tools import registry as reg

    _USER_TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    errors: list[str] = []
    import importlib
    import sys

    pkg = "tools.user"
    if str(_USER_TOOLS_DIR.parent) not in sys.path:
        # backend/ already on path normally
        pass
    for py in sorted(_USER_TOOLS_DIR.glob("*.py")):
        if py.name.startswith("_"):
            continue
        mod_name = f"{pkg}.{py.stem}"
        try:
            if mod_name in sys.modules:
                mod = importlib.reload(sys.modules[mod_name])
            else:
                mod = importlib.import_module(mod_name)
            fn = getattr(mod, py.stem, None)
            if not callable(fn):
                # fallback TOOL_NAME
                tname = getattr(mod, "TOOL_NAME", None)
                fn = getattr(mod, tname, None) if tname else None
            if not callable(fn):
                errors.append(f"{py.name}: pas de fonction callable")
                continue
            tname = getattr(mod, "TOOL_NAME", None) or py.stem
            reg.TOOL_FUNCS[tname] = fn  # type: ignore[index]
            doc = getattr(mod, "TOOL_DOC", None) or (fn.__doc__ or "").split("\n")[0]
            meta = getattr(reg, "TOOL_META", None)
            if isinstance(meta, dict):
                meta[tname] = str(doc)[:160]
            names.append(tname)
        except Exception as exc:
            errors.append(f"{py.name}: {exc}")
    return {"ok": True, "names": names, "errors": errors, "n": len(names)}


def propose_code_forge_plan(
    user_id: str,
    *,
    goal: str = "",
    with_scaffold: bool = True,
    **_extra,
) -> dict[str, Any]:
    """Crée un world_plan HITL : plan md (+ scaffold outil)."""
    del _extra
    from tools.notify import ensure_world_plan

    intent = extract_tool_intent(goal)
    tool = intent["name"]
    purpose = intent["purpose"]
    g = (
        goal.strip()
        or f"Plan de code + outil {tool} : {purpose}"
    )
    # ensure_world_plan utilisera build_steps ; on force via goal keywords
    if "outil" not in g.casefold() and "plan de code" not in g.casefold():
        g = f"Plan de code et créer l'outil {tool} — {g}"
    plan = ensure_world_plan(user_id, goal=g[:200])
    return {
        "ok": bool(plan.get("ok")),
        "plan": plan,
        "tool": tool,
        "purpose": purpose,
        "with_scaffold": with_scaffold,
        "reply": (
            f"Plan HITL proposé pour forger `{tool}`. "
            "Accepte-le dans Suivi → Plans pour écrire le plan et scaffolder l'outil."
        ),
    }
