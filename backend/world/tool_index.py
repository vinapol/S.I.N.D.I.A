"""Index unifié des outils (natifs + MCP) — hors workflow.

Chaque entrée est callable seule (standalone) : registry ``TOOL_FUNCS``
ou ``mcp_call`` via id ``mcp.<server>.<tool>``. Le graphe matérialise
les instances ``outil`` / ``outil_mcp`` ; les intents restent optionnels
(``route_vers``).
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID
from core.relations_store import norm_symbol
from core.tool_triggers import is_auto_safe_tool
from world.mcp_catalog import (
    CATALOG_PATH,
    is_read_safe,
    mcp_tool_id,
    parse_mcp_tool_id,
)

# Verrou commun rebuild index JSON ↔ boot (I5) — RLock : boot → build → write.
_INDEX_LOCK = threading.RLock()

INDEX_PATH = Path(
    os.getenv("TOOL_INDEX_PATH")
    or (Path(__file__).resolve().parent.parent / "data" / "tool_index.json")
)

TOOL_INDEX_BOOT = os.getenv("TOOL_INDEX_BOOT", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
MCP_INDEX_BOOT = os.getenv("MCP_INDEX_BOOT", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
# Probe réseau au boot (peut être lent) — défaut OFF : utilise le cache catalogue
MCP_INDEX_PROBE = os.getenv("MCP_INDEX_PROBE", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

# État du boot d'index (lecture seule côté API) — building | ready | error
_BOOT_STATE = "ready"


def get_boot_state() -> str:
    """État du boot d'index outils : building | ready | error."""
    return _BOOT_STATE


def set_boot_state(state: str) -> None:
    """Met à jour l'état du boot (appelé depuis le lifespan)."""
    global _BOOT_STATE
    _BOOT_STATE = state if state in ("building", "ready", "error") else "error"


def _uid(user_id: str | None = None) -> str:
    return (user_id or os.getenv("DEFAULT_USER_ID") or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID


def _load_mcp_catalog() -> dict[str, Any]:
    try:
        raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _native_entries() -> list[dict[str, Any]]:
    from core.sets import ROUTE
    from tools.registry import tool_catalog

    # intent(s) → tool (inverse de ROUTE)
    intents_by_tool: dict[str, list[str]] = {}
    for intent, tool in ROUTE.items():
        if not tool:
            continue
        intents_by_tool.setdefault(tool, []).append(intent)

    out: list[dict[str, Any]] = []
    for row in tool_catalog():
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        out.append(
            {
                "id": name,
                "kind": "native",
                "name": name,
                "description": str(row.get("description") or ""),
                "enabled": bool(row.get("enabled", True)),
                "callable": True,
                "standalone": True,
                "read_safe": is_auto_safe_tool(name),
                "route_intents": intents_by_tool.get(name, []),
                "server": None,
                "graph_el": norm_symbol(name),
            }
        )
    return out


def _mcp_entries_from_catalog() -> list[dict[str, Any]]:
    catalog = _load_mcp_catalog()
    out: list[dict[str, Any]] = []
    for server, entry in catalog.items():
        if not isinstance(entry, dict):
            continue
        tools = entry.get("tools") or {}
        if not isinstance(tools, dict):
            continue
        for tname, row in tools.items():
            if not isinstance(row, dict):
                continue
            tid = str(row.get("id") or mcp_tool_id(server, tname))
            out.append(
                {
                    "id": tid,
                    "kind": "mcp",
                    "name": tname,
                    "description": str(row.get("description") or "")[:400],
                    "enabled": True,
                    "callable": True,
                    "standalone": True,
                    "read_safe": bool(row.get("read_safe", is_read_safe(tname))),
                    "route_intents": [],
                    "server": server,
                    "graph_el": str(row.get("graph_el") or f"mcp_{server}_{tname}"),
                }
            )
    return out


def build_tool_index(user_id: str | None = None) -> dict[str, Any]:
    """Fusion natifs + MCP (cache catalogue). Pas de probe réseau."""
    uid = _uid(user_id)
    natives = _native_entries()
    mcps = _mcp_entries_from_catalog()
    by_id = {e["id"]: e for e in natives}
    for e in mcps:
        by_id[e["id"]] = e  # MCP ne collisionne pas avec natifs (préfixe mcp.)
    tools = sorted(by_id.values(), key=lambda x: (x["kind"], x["id"]))
    payload = {
        "ok": True,
        "user_id": uid,
        "indexed_at": datetime.now(timezone.utc).isoformat(),
        "n_native": len(natives),
        "n_mcp": len(mcps),
        "n_total": len(tools),
        "n_standalone": sum(1 for t in tools if t.get("standalone")),
        "n_read_safe": sum(1 for t in tools if t.get("read_safe")),
        "tools": tools,
    }
    try:
        _atomic_write_index(
            {
                k: v
                for k, v in payload.items()
                if k != "tools"
            }
            | {
                "tools": [
                    {
                        "id": t["id"],
                        "kind": t["kind"],
                        "read_safe": t["read_safe"],
                        "server": t.get("server"),
                    }
                    for t in tools
                ]
            }
        )
    except Exception:
        pass
    return payload


def _atomic_write_index(data: dict[str, Any]) -> None:
    """Écriture temporaire puis ``os.replace`` (I5 — pas de JSON tronqué)."""
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with _INDEX_LOCK:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".tool_index.",
            suffix=".json.tmp",
            dir=str(INDEX_PATH.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(blob)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, INDEX_PATH)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise


def get_indexed_tool(tool_id: str, user_id: str | None = None) -> dict[str, Any] | None:
    tid = (tool_id or "").strip()
    if not tid:
        return None
    idx = build_tool_index(user_id)
    for t in idx.get("tools") or []:
        if t.get("id") == tid:
            return t
    return None


def list_standalone_tools(
    user_id: str | None = None,
    *,
    kind: str | None = None,
    read_safe_only: bool = False,
) -> list[dict[str, Any]]:
    idx = build_tool_index(user_id)
    out = []
    for t in idx.get("tools") or []:
        if not t.get("standalone"):
            continue
        if kind and t.get("kind") != kind:
            continue
        if read_safe_only and not t.get("read_safe"):
            continue
        out.append(t)
    return out


def resolve_callable(tool_id: str) -> dict[str, Any]:
    """Décrit comment exécuter un id d'outil (natif ou MCP)."""
    tid = (tool_id or "").strip()
    parsed = parse_mcp_tool_id(tid)
    if parsed:
        server, tool = parsed
        return {
            "ok": True,
            "kind": "mcp",
            "id": tid,
            "server": server,
            "tool": tool,
            "action": {
                "type": "mcp_call",
                "server": server,
                "tool": tool,
                "arguments": {},
            },
        }
    from tools.registry import TOOL_FUNCS

    if tid in TOOL_FUNCS:
        return {
            "ok": True,
            "kind": "native",
            "id": tid,
            "action": {"type": "tool", "name": tid, "args": {}},
        }
    return {"ok": False, "error": f"outil inconnu: {tid}"}


def index_configured_mcp_servers(
    user_id: str | None = None,
    *,
    probe: bool | None = None,
) -> dict[str, Any]:
    """Indexe chaque serveur de ``mcp_servers.json`` (idempotent).

    Sans probe : ré-écrit le graphe depuis le cache catalogue s'il existe ;
    sinon skip le serveur (pas d'erreur fatale au boot).
    """
    from tools.mcp_client import mcp_servers
    from world.mcp_catalog import index_mcp_server

    uid = _uid(user_id)
    do_probe = MCP_INDEX_PROBE if probe is None else bool(probe)
    results: list[dict[str, Any]] = []
    catalog = _load_mcp_catalog()

    for srv in mcp_servers():
        name = str(srv.get("name") or "").strip()
        if not name:
            continue
        if do_probe:
            r = index_mcp_server(name, user_id=uid, probe=True)
            results.append(r)
            continue
        # Cache → tools list pour index sans réseau
        cached = catalog.get(name) or {}
        tools_map = cached.get("tools") if isinstance(cached, dict) else None
        if isinstance(tools_map, dict) and tools_map:
            tool_rows = [
                {
                    "name": tname,
                    "description": (row or {}).get("description") or "",
                }
                for tname, row in tools_map.items()
                if isinstance(row, dict)
            ]
            r = index_mcp_server(
                name, user_id=uid, tools=tool_rows, probe=False
            )
            results.append(r)
        else:
            results.append(
                {
                    "ok": True,
                    "skipped": True,
                    "server": name,
                    "reason": "pas de cache catalogue (lance POST /mcp/servers/{name}/index)",
                }
            )

    ok = all(r.get("ok") for r in results) if results else True
    return {
        "ok": ok,
        "user_id": uid,
        "probed": do_probe,
        "servers": results,
        "n_servers": len(results),
    }


def boot_tool_index(user_id: str | None = None) -> dict[str, Any]:
    """Boot : index MCP (cache) puis rebuild catalogue unifié."""
    if not TOOL_INDEX_BOOT and not MCP_INDEX_BOOT:
        return {"ok": True, "skipped": True, "reason": "TOOL_INDEX_BOOT=0"}
    uid = _uid(user_id)
    # Même verrou que l'écriture JSON (I5) — pas de rebuild concurrent.
    with _INDEX_LOCK:
        mcp_out: dict[str, Any] = {"ok": True, "skipped": True}
        if MCP_INDEX_BOOT:
            try:
                # index_configured_mcp_servers utilise MERGE côté Neo4j
                # (assert_instance / assert_pair) — pas de doublons de nœuds.
                mcp_out = index_configured_mcp_servers(uid)
            except Exception as exc:
                mcp_out = {"ok": False, "error": str(exc)}
    idx = build_tool_index(uid) if TOOL_INDEX_BOOT else {"ok": True, "skipped": True}
    return {
        "ok": bool(mcp_out.get("ok")) and bool(idx.get("ok")),
        "user_id": uid,
        "mcp": mcp_out,
        "index": {
            k: idx.get(k)
            for k in (
                "n_native",
                "n_mcp",
                "n_total",
                "n_standalone",
                "n_read_safe",
                "indexed_at",
                "skipped",
                "ok",
            )
            if k in idx or k == "ok"
        },
    }
