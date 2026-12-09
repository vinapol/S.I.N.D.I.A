"""Workflows indexés dans le graphe — chaque étape → action réelle.

Taxonomie :
  workflow ⊆ concept_systeme
  etape ⊆ concept_systeme
  (workflow)-[:PAIR a_pour_etape]->(etape)
  (etape)-[:PAIR etape_suivante]->(etape)
  (etape)-[:PAIR execute_via]->(outil)   # application, comme route_vers

L'action exécutable est stockée hors Neo4j (JSON) et rejouée via
``tool`` natif ou ``mcp_call``. Exploration = composer des chaînes
à partir de l'index d'outils (natif + MCP).
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID
from core.relations_store import norm_symbol

STORE_PATH = Path(
    os.getenv("WORKFLOW_STORE_PATH")
    or (Path(__file__).resolve().parent.parent / "data" / "workflows.json")
)

WORKFLOW_GRAPH_SEED = os.getenv("WORKFLOW_GRAPH_SEED", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)

SET_WORKFLOW = "workflow"
SET_ETAPE = "etape"
REL_HAS_STEP = "a_pour_etape"
REL_NEXT = "etape_suivante"
REL_EXECUTE = "execute_via"


def _uid(user_id: str | None = None) -> str:
    return (
        user_id or os.getenv("DEFAULT_USER_ID") or DEFAULT_USER_ID
    ).strip() or DEFAULT_USER_ID


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_store() -> dict[str, Any]:
    try:
        raw = json.loads(STORE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_store(data: dict[str, Any]) -> None:
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORE_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def seed_workflow_taxonomy(user_id: str | None = None) -> dict[str, Any]:
    """Déclare sets + relations (applications execute_via / etape_suivante)."""
    from core.relations_ops import add_relation_decl
    from core.relations_store import add_instance, add_subset

    uid = _uid(user_id)
    errors: list[str] = []
    written = 0

    for child, parent in (
        (SET_WORKFLOW, "concept_systeme"),
        (SET_ETAPE, "concept_systeme"),
        ("outil", "concept_systeme"),
        ("concept_systeme", "entite"),
        ("application", "relation"),
    ):
        r = add_subset(uid, child, parent)
        if r.get("ok"):
            written += 1
        else:
            errors.append(f"subset {child}⊆{parent}: {r.get('error')}")

    for rel, dom, cod in (
        (REL_HAS_STEP, SET_WORKFLOW, SET_ETAPE),
        (REL_NEXT, SET_ETAPE, SET_ETAPE),
        (REL_EXECUTE, SET_ETAPE, "outil"),
    ):
        r = add_relation_decl(uid, rel, dom, cod, allow_system=True)
        if r.get("ok"):
            written += 1
        else:
            errors.append(f"decl {rel}: {r.get('error')}")

    for app_rel in (REL_EXECUTE, REL_NEXT, "route_vers"):
        r = add_instance(uid, norm_symbol(app_rel), "application")
        if r.get("ok"):
            written += 1

    return {
        "ok": len(errors) == 0,
        "user_id": uid,
        "written": written,
        "errors": errors[:12],
    }


def _tool_graph_el(tool_id: str) -> str:
    """Symbole graphe pour un outil (natif ou MCP)."""
    from world.mcp_catalog import parse_mcp_tool_id

    parsed = parse_mcp_tool_id(tool_id)
    if parsed:
        server, tool = parsed
        return f"mcp_{server}_{tool}".replace(".", "_")
    return norm_symbol(tool_id)


def _action_from_tool_id(tool_id: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    from world.tool_index import resolve_callable

    resolved = resolve_callable(tool_id)
    if not resolved.get("ok"):
        return {"type": "noop", "error": resolved.get("error")}
    action = dict(resolved["action"])
    if resolved["kind"] == "mcp":
        action["arguments"] = dict(args or action.get("arguments") or {})
    else:
        action["args"] = dict(args or action.get("args") or {})
    return action


def _validate_steps(steps: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Normalise les étapes ; exige une action réelle liée à un outil indexé."""
    from world.tool_index import resolve_callable

    errors: list[str] = []
    normed: list[dict[str, Any]] = []
    for i, raw in enumerate(steps or []):
        if not isinstance(raw, dict):
            errors.append(f"étape {i}: objet requis")
            continue
        tool_id = str(raw.get("tool_id") or raw.get("tool") or "").strip()
        action = raw.get("action")
        if not isinstance(action, dict):
            action = None
        if not tool_id and action:
            at = (action.get("type") or "").strip()
            if at == "tool":
                tool_id = str(action.get("name") or "").strip()
            elif at == "mcp_call":
                server = str(action.get("server") or "").strip()
                tool = str(action.get("tool") or "").strip()
                if server and tool:
                    tool_id = f"mcp.{server}.{tool}"
        if not tool_id:
            errors.append(f"étape {i}: tool_id / action manquant")
            continue
        resolved = resolve_callable(tool_id)
        if not resolved.get("ok"):
            errors.append(f"étape {i}: {resolved.get('error')}")
            continue
        if not action or (action.get("type") or "") in ("", "noop"):
            action = _action_from_tool_id(
                tool_id,
                raw.get("args") or raw.get("arguments") or {},
            )
        label = str(raw.get("label") or tool_id)[:160]
        step_id = str(raw.get("id") or f"s{i}_{norm_symbol(tool_id)[:40]}")
        normed.append(
            {
                "id": step_id,
                "label": label,
                "tool_id": tool_id,
                "action": action,
                "kind": resolved.get("kind"),
            }
        )
    return normed, errors


def register_workflow(
    user_id: str | None,
    *,
    name: str,
    steps: list[dict[str, Any]],
    description: str = "",
    source: str = "manual",
    workflow_id: str | None = None,
    seed_graph: bool = True,
) -> dict[str, Any]:
    """Enregistre un workflow (JSON + graphe). Chaque étape → outil réel."""
    uid = _uid(user_id)
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "name requis"}
    normed, errors = _validate_steps(steps)
    if errors:
        return {"ok": False, "error": "étapes invalides", "errors": errors}
    if not normed:
        return {"ok": False, "error": "au moins une étape liée à une action réelle"}

    wid = (workflow_id or f"wf_{uuid.uuid4().hex[:10]}").strip()
    graph_el = norm_symbol(wid)
    row = {
        "id": wid,
        "graph_el": graph_el,
        "name": name[:120],
        "description": (description or "")[:400],
        "user_id": uid,
        "source": source,
        "created_at": _now(),
        "updated_at": _now(),
        "steps": normed,
    }

    store = _load_store()
    workflows = store.setdefault("workflows", {})
    if not isinstance(workflows, dict):
        workflows = {}
        store["workflows"] = workflows
    workflows[wid] = row
    _save_store(store)

    graph_out: dict[str, Any] = {"skipped": True}
    if seed_graph and WORKFLOW_GRAPH_SEED:
        graph_out = _seed_workflow_in_graph(uid, row)

    return {"ok": True, "workflow": row, "graph": graph_out}


def _seed_workflow_in_graph(user_id: str, row: dict[str, Any]) -> dict[str, Any]:
    from core.relations_ops import add_pair
    from core.relations_store import add_instance

    errors: list[str] = []
    n = 0
    seed_workflow_taxonomy(user_id)

    wf = row["graph_el"]
    r = add_instance(user_id, wf, SET_WORKFLOW)
    if not r.get("ok"):
        errors.append(f"workflow: {r.get('error')}")
        return {"ok": False, "errors": errors}
    n += 1

    prev_step: str | None = None
    for step in row.get("steps") or []:
        sid = norm_symbol(str(step["id"]))
        tool_el = _tool_graph_el(str(step["tool_id"]))
        for el, set_name in ((sid, SET_ETAPE), (tool_el, "outil")):
            ri = add_instance(user_id, el, set_name)
            if ri.get("ok"):
                n += 1
            else:
                errors.append(f"instance {el}: {ri.get('error')}")
        for rel, a, b in (
            (REL_HAS_STEP, wf, sid),
            (REL_EXECUTE, sid, tool_el),
        ):
            rp = add_pair(user_id, rel, a, b, allow_system=True)
            if rp.get("ok"):
                n += 1
            else:
                errors.append(f"pair {rel}: {rp.get('error')}")
        if prev_step:
            rp = add_pair(
                user_id, REL_NEXT, prev_step, sid, allow_system=True
            )
            if rp.get("ok"):
                n += 1
        prev_step = sid

    return {"ok": len(errors) == 0, "written": n, "errors": errors[:12]}


def list_workflows(user_id: str | None = None) -> dict[str, Any]:
    uid = _uid(user_id)
    store = _load_store()
    rows = []
    for row in (store.get("workflows") or {}).values():
        if not isinstance(row, dict):
            continue
        if row.get("user_id") and row.get("user_id") != uid:
            # partage global si user_id vide ; sinon filtre
            continue
        rows.append(
            {
                "id": row.get("id"),
                "name": row.get("name"),
                "description": row.get("description"),
                "source": row.get("source"),
                "n_steps": len(row.get("steps") or []),
                "tools": [s.get("tool_id") for s in (row.get("steps") or [])],
                "updated_at": row.get("updated_at"),
            }
        )
    rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
    return {"ok": True, "user_id": uid, "workflows": rows, "count": len(rows)}


def get_workflow(workflow_id: str, user_id: str | None = None) -> dict[str, Any]:
    uid = _uid(user_id)
    store = _load_store()
    row = (store.get("workflows") or {}).get(workflow_id)
    if not isinstance(row, dict):
        return {"ok": False, "error": "workflow inconnu"}
    if row.get("user_id") and row.get("user_id") != uid:
        return {"ok": False, "error": "workflow inconnu"}
    return {"ok": True, "workflow": row}


def run_workflow(
    user_id: str | None,
    workflow_id: str,
    *,
    dry_run: bool = False,
    stop_on_error: bool = True,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Exécute chaque étape via son action réelle (tool / mcp_call)."""
    uid = _uid(user_id)
    got = get_workflow(workflow_id, uid)
    if not got.get("ok"):
        return got
    wf = got["workflow"]
    ctx = dict(context or {})
    results: list[dict[str, Any]] = []

    for step in wf.get("steps") or []:
        action = dict(step.get("action") or {})
        atype = (action.get("type") or "").strip()
        entry: dict[str, Any] = {
            "step_id": step.get("id"),
            "label": step.get("label"),
            "tool_id": step.get("tool_id"),
            "action_type": atype,
        }
        if dry_run:
            entry["ok"] = True
            entry["dry_run"] = True
            results.append(entry)
            continue
        try:
            out = _execute_action(uid, action, ctx)
        except Exception as exc:
            out = {"ok": False, "error": str(exc)}
        entry["ok"] = bool(out.get("ok"))
        entry["result"] = {
            k: out.get(k)
            for k in ("ok", "error", "reply", "count", "n", "data")
            if k in out
        }
        if out.get("error"):
            entry["error"] = out["error"]
        results.append(entry)
        if not entry["ok"] and stop_on_error:
            break
        # Contexte minimal pour chaînes (ex. urls)
        if isinstance(out.get("data"), list) and out["data"]:
            ctx["last_data"] = out["data"]

    ok = all(r.get("ok") for r in results) if results else False
    return {
        "ok": ok,
        "workflow_id": workflow_id,
        "name": wf.get("name"),
        "dry_run": dry_run,
        "results": results,
        "n_ok": sum(1 for r in results if r.get("ok")),
        "n_steps": len(results),
    }


def _flatten_tool_args(args: Any) -> dict[str, Any]:
    """Déplie ``{"args": {"query": …}}`` (LLM) → ``{"query": …}``."""
    if not isinstance(args, dict):
        return {}
    out = dict(args)
    for _ in range(4):
        inner = out.get("args")
        if not isinstance(inner, dict):
            break
        out.pop("args", None)
        out = {**inner, **out}
    return out


def _execute_action(
    user_id: str, action: dict[str, Any], ctx: dict[str, Any]
) -> dict[str, Any]:
    atype = (action.get("type") or "").strip()
    if atype == "tool":
        from core.replies import prepare_args
        from tools.registry import get_tool

        name = str(action.get("name") or "").strip()
        fn = get_tool(name)
        if not fn:
            return {"ok": False, "error": f"outil natif absent: {name}"}
        args = _flatten_tool_args(action.get("args") or {})
        args.pop("user_id", None)
        if ctx.get("query") and not args.get("query"):
            args["query"] = ctx["query"]
        # Identité session en dernier — args plan/LLM ne remplacent pas user_id.
        call_args = prepare_args(name, {**args, "user_id": user_id})
        return fn(**call_args)

    if atype == "mcp_call":
        from tools.mcp_client import mcp_call
        from world.mcp_catalog import default_mcp_arguments

        server = str(action.get("server") or "").strip()
        tool = str(action.get("tool") or "").strip()
        if not server or not tool:
            return {"ok": False, "error": "mcp_call: server/tool requis"}
        arguments = dict(action.get("arguments") or {})
        if not arguments:
            arguments = default_mcp_arguments(
                server, tool, str(ctx.get("query") or "")
            )
        return mcp_call(user_id, server, tool, arguments)

    return {"ok": False, "error": f"action inconnue: {atype}"}


# ── Exploration IA (heuristique déterministe + index) ──────────────────────

_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "tpl_research",
        "name": "Recherche web → mémoire",
        "description": "Chercher, lire, mémoriser",
        "tools": ["web_search", "read_page", "create_memory"],
        "optional_tail": True,
    },
    {
        "id": "tpl_agenda_mail",
        "name": "Agenda + mails",
        "description": "Vue journée : agenda puis boîte mail",
        "tools": ["agenda_list", "mail_list"],
    },
    {
        "id": "tpl_invoice_chain",
        "name": "Chaîne facture",
        "description": "Générer → finaliser → envoyer",
        "tools": ["generate_invoice_pdf", "finalize_invoice_draft", "send_invoice"],
    },
    {
        "id": "tpl_pdf_memory",
        "name": "PDF → mémoire",
        "description": "Lire une facture PDF puis mémoriser",
        "tools": ["read_pdf_invoice", "create_memory"],
    },
]


def explore_workflows(
    user_id: str | None = None,
    *,
    register: bool = False,
    query: str = "",
    limit: int = 8,
) -> dict[str, Any]:
    """Explore l'index d'outils et propose des workflows liés à des actions réelles.

    Inclut MCP (ex. list_tasks) en chaînes standalone ou hybrides.
    ``register=True`` matérialise les propositions acceptables dans le store/graphe.
    """
    from world.tool_index import build_tool_index

    uid = _uid(user_id)
    idx = build_tool_index(uid)
    available = {t["id"]: t for t in (idx.get("tools") or []) if t.get("callable")}
    q = (query or "").casefold()

    proposals: list[dict[str, Any]] = []

    # 1) Templates natifs si tous les outils existent
    for tpl in _TEMPLATES:
        tools = list(tpl["tools"])
        if tpl.get("optional_tail"):
            # drop trailing tools manquants
            while tools and tools[-1] not in available:
                tools.pop()
        if not tools or any(t not in available for t in tools):
            continue
        if q and q not in (tpl["name"] + " " + tpl["description"]).casefold():
            if not any(q in t for t in tools):
                continue
        steps = [
            {
                "id": f"{tpl['id']}_s{i}",
                "label": available[t].get("description") or t,
                "tool_id": t,
                "action": _action_from_tool_id(t),
            }
            for i, t in enumerate(tools)
        ]
        proposals.append(
            {
                "proposal_id": tpl["id"],
                "name": tpl["name"],
                "description": tpl["description"],
                "source": "template",
                "steps": steps,
                "tools": tools,
            }
        )

    # 2) MCP lecture seule → workflow 1 étape (outil seul, hors chaîne)
    mcp_reads = [
        t
        for t in available.values()
        if t.get("kind") == "mcp" and t.get("read_safe")
    ]
    mcp_reads.sort(key=lambda t: t["id"])
    for t in mcp_reads[:12]:
        if q and q not in (t["id"] + " " + (t.get("description") or "")).casefold():
            continue
        label = t.get("description") or t["name"]
        proposals.append(
            {
                "proposal_id": f"mcp_solo_{norm_symbol(t['id'])[:48]}",
                "name": f"MCP · {t['server']}.{t['name']}",
                "description": label[:200],
                "source": "mcp_standalone",
                "steps": [
                    {
                        "id": f"solo_{norm_symbol(t['name'])}",
                        "label": label[:120],
                        "tool_id": t["id"],
                        "action": _action_from_tool_id(t["id"]),
                    }
                ],
                "tools": [t["id"]],
            }
        )

    # 3) Hybride : MCP list_* → create_memory / list_documents si dispo
    for t in mcp_reads:
        name = str(t.get("name") or "")
        if not re.search(r"(?i)^(list_|get_|search_)", name):
            continue
        tail = None
        for cand in ("create_memory", "list_documents"):
            if cand in available:
                tail = cand
                break
        if not tail:
            break
        if q and "mcp" not in q and q not in name.casefold():
            continue
        proposals.append(
            {
                "proposal_id": f"hyb_{norm_symbol(t['id'])[:40]}",
                "name": f"{t['server']}.{name} → {tail}",
                "description": f"Lecture MCP puis {tail}",
                "source": "hybrid",
                "steps": [
                    {
                        "id": "h0",
                        "label": t.get("description") or name,
                        "tool_id": t["id"],
                        "action": _action_from_tool_id(t["id"]),
                    },
                    {
                        "id": "h1",
                        "label": available[tail].get("description") or tail,
                        "tool_id": tail,
                        "action": _action_from_tool_id(tail),
                    },
                ],
                "tools": [t["id"], tail],
            }
        )
        if len(proposals) >= limit * 2:
            break

    # Dédupliquer par tools tuple
    seen: set[tuple[str, ...]] = set()
    unique: list[dict[str, Any]] = []
    for p in proposals:
        key = tuple(p.get("tools") or [])
        if key in seen:
            continue
        seen.add(key)
        unique.append(p)
        if len(unique) >= limit:
            break

    registered: list[dict[str, Any]] = []
    if register:
        for p in unique:
            out = register_workflow(
                uid,
                name=p["name"],
                description=p.get("description") or "",
                steps=p["steps"],
                source=f"explore:{p.get('source')}",
                workflow_id=p["proposal_id"],
            )
            registered.append(
                {
                    "proposal_id": p["proposal_id"],
                    "ok": out.get("ok"),
                    "id": (out.get("workflow") or {}).get("id"),
                    "error": out.get("error"),
                }
            )

    return {
        "ok": True,
        "user_id": uid,
        "query": query,
        "n_tools_indexed": idx.get("n_total"),
        "n_mcp": idx.get("n_mcp"),
        "proposals": unique,
        "count": len(unique),
        "registered": registered,
    }


def boot_workflows(user_id: str | None = None) -> dict[str, Any]:
    """Taxonomie + exploration légère (enregistre templates disponibles)."""
    uid = _uid(user_id)
    tax = seed_workflow_taxonomy(uid) if WORKFLOW_GRAPH_SEED else {"skipped": True}
    explored = explore_workflows(uid, register=True, limit=6)
    return {
        "ok": bool(tax.get("ok", True)) and bool(explored.get("ok")),
        "taxonomy": tax,
        "explored": {
            "count": explored.get("count"),
            "registered": explored.get("registered"),
            "n_tools_indexed": explored.get("n_tools_indexed"),
            "n_mcp": explored.get("n_mcp"),
        },
    }
