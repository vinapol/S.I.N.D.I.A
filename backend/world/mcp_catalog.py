"""Cartographie MCP → graphe d'outils + déclencheurs.

À l'ajout / probe d'un serveur : list_tools → instances graphe + triggers
lecture seule (`mcp.<server>.<tool>`). Pas d'intent hand-codé par outil.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID
from core.relations_store import add_tool_trigger, norm_symbol

CATALOG_PATH = Path(
    os.getenv("MCP_CATALOG_PATH")
    or (Path(__file__).resolve().parent.parent / "data" / "mcp_catalog.json")
)

# Outils auto-exécutables (lecture). Le reste est seulement indexé au graphe.
_READ_RE = re.compile(
    r"(?i)(^list_|^get_|^search_|^read_|^fetch_|^describe_|^analyze_|^stats_|"
    r"^workload|^summary|^probe|^status|^overview|_list$|_get$|_search$|"
    r"_stats$|_overview$)"
)
_WRITE_RE = re.compile(
    r"(?i)(^create_|^update_|^delete_|^send_|^publish_|^write_|^put_|^post_|"
    r"^remove_|^batch_|^assign_|^merge_|^finalize_|^run_|^orchestrate_|"
    r"^upload_|^deploy_|^close_|^start_|^stop_|^decide_|_create$|_update$|"
    r"_delete$|_send$|_publish$)"
)

_STOP = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "for",
        "to",
        "in",
        "on",
        "with",
        "from",
        "by",
        "is",
        "are",
        "le",
        "la",
        "les",
        "un",
        "une",
        "des",
        "de",
        "du",
        "et",
        "ou",
        "pour",
        "par",
        "avec",
        "sans",
        "sur",
        "dans",
        "outil",
        "tool",
        "mcp",
        "api",
        "id",
        "ids",
        "true",
        "false",
        "null",
    }
)

_MAX_TRIGGERS_PER_TOOL = 6
_MAX_TOOLS_INDEX = int(os.getenv("MCP_CATALOG_MAX_TOOLS", "200"))


def mcp_tool_id(server: str, tool: str) -> str:
    return f"mcp.{server}.{tool}"


def parse_mcp_tool_id(tool_id: str) -> tuple[str, str] | None:
    if not tool_id.startswith("mcp."):
        return None
    parts = tool_id.split(".", 2)
    if len(parts) != 3 or not parts[1] or not parts[2]:
        return None
    return parts[1], parts[2]


def is_read_safe(tool_name: str) -> bool:
    name = (tool_name or "").strip()
    if not name:
        return False
    if _WRITE_RE.search(name):
        return False
    return bool(_READ_RE.search(name))


def _load_catalog() -> dict[str, Any]:
    try:
        raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_catalog(data: dict[str, Any]) -> None:
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _keywords(name: str, description: str = "") -> list[str]:
    parts = re.split(r"[_\W]+", f"{name} {description}")
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        n = norm_symbol(p)
        if len(n) < 3 or n in _STOP or n in seen:
            continue
        seen.add(n)
        out.append(n)
        if len(out) >= _MAX_TRIGGERS_PER_TOOL:
            break
    # Alias FR fréquents
    aliases = {
        "task": ("ticket", "tache"),
        "tasks": ("ticket", "tache"),
        "opportunity": ("opportunite", "prospection"),
        "opportunities": ("opportunite", "prospection"),
        "mail": ("email", "courriel"),
        "project": ("projet",),
        "workload": ("charge",),
    }
    extra: list[str] = []
    for k in list(out):
        for a in aliases.get(k, ()):
            if a not in seen:
                seen.add(a)
                extra.append(a)
    return (out + extra)[:_MAX_TRIGGERS_PER_TOOL]


def _ensure_taxonomy(user_id: str) -> None:
    from tools.inference_tools import assert_relation, assert_subset

    assert_subset(user_id, "outil", "entite")
    assert_subset(user_id, "serveur_mcp", "entite")
    assert_subset(user_id, "outil_mcp", "outil")
    assert_relation(user_id, "expose", "serveur_mcp", "outil_mcp")
    assert_relation(user_id, "utilise", "humain", "outil")


def index_mcp_server(
    server: str,
    *,
    user_id: str | None = None,
    tools: list[dict[str, Any]] | None = None,
    probe: bool = True,
) -> dict[str, Any]:
    """Probe (si besoin) + graphe + triggers lecture seule + cache local."""
    name = (server or "").strip()
    if not name:
        return {"ok": False, "error": "serveur requis"}
    uid = (user_id or os.getenv("CONSOLIDATION_USER_ID") or DEFAULT_USER_ID).strip()

    tool_rows = tools
    probe_err = None
    if tool_rows is None and probe:
        from tools.mcp_client import mcp_probe

        probed = mcp_probe(name)
        if not probed.get("ok"):
            return {
                "ok": False,
                "error": probed.get("error") or "probe échoué",
                "server": name,
            }
        tool_rows = list(probed.get("tools") or [])
    tool_rows = list(tool_rows or [])
    if len(tool_rows) > _MAX_TOOLS_INDEX:
        # Priorité aux outils lecture (routeur auto), puis le reste
        reads = [t for t in tool_rows if is_read_safe(str(t.get("name") or ""))]
        writes = [t for t in tool_rows if t not in reads]
        tool_rows = (reads + writes)[:_MAX_TOOLS_INDEX]
        truncated = True
    else:
        truncated = False

    try:
        _ensure_taxonomy(uid)
    except Exception as exc:
        return {"ok": False, "error": f"taxonomie graphe : {exc}", "server": name}

    from tools.inference_tools import assert_instance, assert_pair

    assert_instance(uid, name, "serveur_mcp")

    catalog = _load_catalog()
    entry: dict[str, Any] = {
        "indexed_at": datetime.now(timezone.utc).isoformat(),
        "user_id": uid,
        "tools": {},
    }
    n_graph = 0
    n_triggers = 0
    n_read = 0

    for row in tool_rows:
        tname = str(row.get("name") or "").strip()
        if not tname:
            continue
        desc = str(row.get("description") or "").strip()
        safe = is_read_safe(tname)
        slug = norm_symbol(tname.replace("_", " "))
        # symbole graphe stable (sans points)
        graph_el = f"mcp_{name}_{tname}".replace(".", "_")
        try:
            assert_instance(uid, graph_el, "outil_mcp")
            assert_instance(uid, graph_el, "outil")
            assert_pair(uid, "expose", name, graph_el)
            n_graph += 1
        except Exception:
            pass

        tool_id = mcp_tool_id(name, tname)
        entry["tools"][tname] = {
            "id": tool_id,
            "description": desc[:400],
            "read_safe": safe,
            "graph_el": graph_el,
        }
        if not safe:
            continue
        n_read += 1
        for cond in _keywords(tname, desc):
            r = add_tool_trigger(uid, cond, tool_id)
            if r.get("ok"):
                n_triggers += 1

    catalog[name] = entry
    _save_catalog(catalog)

    return {
        "ok": True,
        "server": name,
        "user_id": uid,
        "n_tools": len(entry["tools"]),
        "n_graph": n_graph,
        "n_read_safe": n_read,
        "n_triggers": n_triggers,
        "truncated": truncated,
        "probe_error": probe_err,
    }


def catalog_entry(server: str, tool: str) -> dict[str, Any] | None:
    entry = (_load_catalog().get(server) or {}).get("tools") or {}
    row = entry.get(tool)
    return row if isinstance(row, dict) else None


def is_mcp_read_safe(tool_id: str, *, require_catalog: bool = False) -> bool:
    """True si MCP lecture sûre.

    Avec ``require_catalog=True`` (déclencheurs) : uniquement le drapeau
    explicite ``read_safe`` du catalogue — pas d'heuristique search_*/get_*.
    """
    parsed = parse_mcp_tool_id(tool_id)
    if not parsed:
        return False
    server, tool = parsed
    row = catalog_entry(server, tool)
    if row is not None:
        return bool(row.get("read_safe"))
    if require_catalog:
        return False
    return is_read_safe(tool)


def default_mcp_arguments(server: str, tool: str, message: str = "") -> dict[str, Any]:
    """Args minimaux pour auto-exécution lecture (env + heuristiques légères)."""
    args: dict[str, Any] = {}
    # Texer / tickets
    if tool == "list_tasks":
        uid = (os.getenv("TEXER_USER_ID") or "").strip()
        if uid:
            args["assignedUserId"] = uid
        args["statusIn"] = "TODO,IN_PROGRESS,REVIEW"
        args["fields"] = "summary"
        args["limit"] = 20
    elif tool in {"opportunity_list", "leads_list"}:
        args["limit"] = 15
    elif tool == "get_workload":
        pass
    # query libre si le message est court et l'outil semble chercher
    if tool.startswith("search_") or tool.endswith("_search"):
        q = " ".join((message or "").split())[:200]
        if q:
            args["query"] = q
            args["title"] = q
    return args
