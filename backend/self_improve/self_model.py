"""S2 — self-model : inventaire des modules (domaine ``self``) + causalité pending."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from self_improve.config import (
    UserIdRequired,
    hitl_self_model_required,
    is_enabled,
    require_user_id,
)

# Inventaire statique des modules / pipelines SINDIA (entité domaine self).
STATIC_MODULES: tuple[dict[str, Any], ...] = (
    {"id": "parse", "label": "parse / route_task", "package": "input"},
    {"id": "recall", "label": "recall / RAG Qdrant", "package": "memory"},
    {"id": "infer", "label": "inférence clingo / python", "package": "core"},
    {"id": "prediction", "label": "world.prediction", "package": "world"},
    {"id": "decision", "label": "world.decision", "package": "world"},
    {"id": "executors", "label": "world.executors", "package": "world"},
    {"id": "compare_outcome", "label": "world.compare_outcome", "package": "world"},
    {"id": "action_stats", "label": "world.action_stats", "package": "world"},
    {"id": "EXPLORE_WEB", "label": "exploration web", "package": "core"},
    {"id": "LLM", "label": "LLM Ollama", "package": "api"},
    {"id": "IDE", "label": "bac à sable IDE", "package": "ide"},
    {"id": "causality", "label": "causality.learn / engine", "package": "causality"},
    {"id": "perception", "label": "perception / vision", "package": "perception"},
    {"id": "self_improve", "label": "auto-amélioration", "package": "self_improve"},
)

# Pending HITL pour mises à jour du graphe de soi — file par user_id.
_pending_graph_updates: dict[str, list[dict[str, Any]]] = {}


def module_entities() -> list[dict[str, Any]]:
    """Entités Atom-like domaine ``self``, observation seule."""
    out: list[dict[str, Any]] = []
    for mod in STATIC_MODULES:
        out.append({
            "domain": "self",
            "pred": "module",
            "args": [mod["id"]],
            "value": mod["label"],
            "confidence": 1.0,
            "source": "inventory",
            "observation_only": True,
            "package": mod.get("package"),
        })
    return out


def _backend_root() -> Path:
    return Path(__file__).resolve().parents[1]


def scan_import_edges(*, max_files: int = 80) -> list[dict[str, str]]:
    """Scan léger des imports internes → arêtes module→module."""
    root = _backend_root()
    pkg_to_mod = {m["package"]: m["id"] for m in STATIC_MODULES if m.get("package")}
    edges: set[tuple[str, str]] = set()
    scanned = 0
    for path in sorted(root.rglob("*.py")):
        if scanned >= max_files:
            break
        rel = path.relative_to(root).as_posix()
        if rel.startswith(("tests/", "snippets/", "scripts/")):
            continue
        top = rel.split("/", 1)[0]
        src = pkg_to_mod.get(top)
        if not src:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except Exception:
            continue
        scanned += 1
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".", 1)[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".", 1)[0]]
            for name in names:
                dst = pkg_to_mod.get(name)
                if dst and dst != src:
                    edges.add((src, dst))
    return [{"from": a, "to": b, "rel": "imports"} for a, b in sorted(edges)]


def self_model_graph(*, user_id: str | None = None, scan: bool = True) -> dict[str, Any]:
    """Graphe statique (+ arêtes optionnelles). HITL requis pour persister.

    ``pending_updates`` filtrées par ``user_id`` (requis pour lire la file).
    """
    entities = module_entities()
    edges = scan_import_edges() if scan else []
    pending: list[dict[str, Any]] = []
    if user_id is not None:
        try:
            uid = require_user_id(user_id)
            pending = list(_pending_graph_updates.get(uid) or [])
        except UserIdRequired:
            pending = []
    return {
        "domain": "self",
        "entities": entities,
        "edges": edges,
        "hitl_required": hitl_self_model_required(),
        "pending_updates": pending,
    }


def propose_self_model_update(
    update: dict[str, Any],
    *,
    user_id: str = "",
) -> dict[str, Any]:
    """Stub HITL : file une mise à jour du graphe de soi en pending (par user)."""
    if not is_enabled():
        return {"ok": True, "queued": False, "why": "self_improve_disabled"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "queued": False, "error": "user_id_required"}
    item = {
        "kind": "self_model_graph",
        "statut": "pending",
        "update": dict(update or {}),
        "user_id": uid,
        "hitl_required": hitl_self_model_required(),
    }
    bucket = _pending_graph_updates.setdefault(uid, [])
    bucket.append(item)
    return {"ok": True, "queued": True, "pending": len(bucket)}


def clear_pending_updates(user_id: str | None = None) -> None:
    if user_id is None:
        _pending_graph_updates.clear()
        return
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return
    _pending_graph_updates.pop(uid, None)


def propose_causal_from_traces(
    user_id: str,
    *,
    min_support: int = 2,
    fenetre_s: float = 900.0,
) -> dict[str, Any]:
    """Candidates causales depuis les traces — ``pending`` seulement (HITL plus tard).

    Logique déterministe : même module avec outcome_class A suivi de B dans
    ``fenetre_s`` (corrélation temporelle). Aucune écriture de règle.
    """
    if not is_enabled():
        return {"ok": True, "proposees": [], "why": "self_improve_disabled"}
    try:
        uid = require_user_id(user_id)
    except UserIdRequired:
        return {"ok": False, "proposees": [], "error": "user_id_required"}

    from self_improve.telemetry import list_traces

    traces = list_traces(uid, limit=400)
    # events: (t, module, class)
    events: list[tuple[float, str, str]] = []
    for tr in traces:
        mod = str(tr.get("module") or "unknown")
        klass = str(tr.get("outcome_class") or "")
        if not klass:
            continue
        obs = tr.get("observed_at")
        try:
            if hasattr(obs, "timestamp"):
                t = float(obs.timestamp())
            else:
                from datetime import datetime

                t = datetime.fromisoformat(str(obs).replace("Z", "+00:00")).timestamp()
        except Exception:
            continue
        events.append((t, mod, klass))
    events.sort(key=lambda e: e[0])

    # Compte (cause_key → effect_key) dans la fenêtre
    counts: dict[tuple[str, str], int] = {}
    for i, (t_a, mod_a, class_a) in enumerate(events):
        for t_b, mod_b, class_b in events[i + 1 :]:
            if t_b - t_a > fenetre_s:
                break
            if (mod_a, class_a) == (mod_b, class_b):
                continue
            key = (f"{mod_a}:{class_a}", f"{mod_b}:{class_b}")
            counts[key] = counts.get(key, 0) + 1

    proposees: list[dict[str, Any]] = []
    for (a, b), n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if n < min_support:
            continue
        cand = {
            "metrique_a": a,
            "metrique_b": b,
            "occurrences": n,
            "fenetre_s": fenetre_s,
            "source": "self_traces",
            "statut": "pending",
            "kind": "self_causal",
        }
        proposees.append(cand)
        # File HITL stub (pas d'INSERT causal_candidates — pending local)
        _pending_graph_updates.setdefault(uid, []).append({
            "kind": "self_causal_candidate",
            "statut": "pending",
            "candidate": cand,
            "user_id": uid,
            "hitl_required": True,
        })

    return {
        "ok": True,
        "proposees": proposees,
        "pending_only": True,
        "n_pending": len(proposees),
    }
