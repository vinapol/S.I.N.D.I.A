"""Catalogue intents → outils dans le graphe de relations.

Chaque intent de ``core.sets.ROUTE`` / ``INTENTS`` est un symbole ∈ ``intent``.
Chaque outil associé (et les outils orphelins de ``TOOLS``) est ∈ ``outil``.
L'arête ``(intent, outil) ∈ route_vers`` matérialise le routage déterministe.

Le graphe de routage vit sous un **utilisateur système** immuable
(``INTENT_ROUTE_USER_ID``, défaut ``sindia-system``) : le graphe utilisateur
ne peut plus détourner intent → outil. ``ROUTE`` reste la liste blanche
et le fallback. Kill switch : ``INTENT_GRAPH_SEED`` (défaut ON).
"""

from __future__ import annotations

import logging
import os
from typing import Any

from core.identity import DEFAULT_USER_ID
from core.relations_store import norm_symbol
from core.sets import INTENTS, ROUTE, TOOLS

_log = logging.getLogger(__name__)

# Partition graphe UI (seed historique / listing) — distinct du scope routage
INTENT_GRAPH_USER = (
    os.getenv("INTENT_GRAPH_USER_ID") or os.getenv("DEFAULT_USER_ID") or DEFAULT_USER_ID
).strip() or DEFAULT_USER_ID

# Scope immuable pour le routage runtime (jamais le user_id client)
INTENT_ROUTE_USER = (
    os.getenv("INTENT_ROUTE_USER_ID")
    or os.getenv("PERCEPTION_SYSTEM_USER_ID")
    or "sindia-system"
).strip() or "sindia-system"

INTENT_GRAPH_SEED = os.getenv("INTENT_GRAPH_SEED", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)

# Runtime : résoudre les tools via le graphe (route_vers). Fallback ROUTE si miss.
INTENT_GRAPH_ROUTE = os.getenv("INTENT_GRAPH_ROUTE", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
# Si 1 : pas de fallback ROUTE — intent inconnu du graphe = erreur
INTENT_GRAPH_ROUTE_STRICT = os.getenv(
    "INTENT_GRAPH_ROUTE_STRICT", "0"
).strip().lower() in ("1", "true", "yes", "on")

# Relation canonique intent → outil (déclaration R ⊆ intent × outil)
REL_ROUTE = "route_vers"
SET_INTENT = "intent"
SET_TOOL = "outil"
# Intent sans tool ROUTE (traité inline dans dispatch)
TOOL_DISPATCH = "dispatch"

# Cache processus par scope système : norm(intent) → tool | None (= dispatch)
# Clé = user_id du scope (INTENT_ROUTE_USER) — pas de fuite cross-user.
_route_caches: dict[str, dict[str, str | None]] = {}


def seed_enabled() -> bool:
    return INTENT_GRAPH_SEED


def route_from_graph_enabled() -> bool:
    return INTENT_GRAPH_ROUTE


def _uid(user_id: str | None = None) -> str:
    return (user_id or INTENT_GRAPH_USER).strip() or INTENT_GRAPH_USER


def _route_uid(user_id: str | None = None) -> str:
    """Scope de lecture/écriture du routage : toujours le user système.

    ``user_id`` client est ignoré (anti-détournement H1).
    """
    _ = user_id
    return INTENT_ROUTE_USER


def _intent_norm_map() -> dict[str, str]:
    """norm(intent) → INTENT canonique (SCREAMING)."""
    out: dict[str, str] = {}
    for intent in INTENTS:
        out[norm_symbol(intent)] = intent
        out[intent.casefold()] = intent
    for intent in ROUTE:
        out.setdefault(norm_symbol(intent), intent)
        out.setdefault(intent.casefold(), intent)
    return out


def _tool_norm_map() -> dict[str, str]:
    """norm(tool) → nom d'outil registry (TOOLS / ROUTE values)."""
    out: dict[str, str] = {}
    for tool in TOOLS:
        out[norm_symbol(tool)] = tool
        out[tool.casefold()] = tool
    for tool in ROUTE.values():
        if not tool:
            continue
        out.setdefault(norm_symbol(tool), tool)
        out.setdefault(tool.casefold(), tool)
    out[norm_symbol(TOOL_DISPATCH)] = TOOL_DISPATCH
    out[TOOL_DISPATCH] = TOOL_DISPATCH
    return out


def _canonical_tool(sym: str | None) -> str | None:
    """Symbole graphe → tool registry ; ``dispatch`` / vide / inconnu → None.

    Ne renvoie plus un symbole étranger tel quel (anti-hijack H1).
    """
    if sym is None:
        return None
    s = str(sym).strip()
    if not s:
        return None
    if s in {TOOL_DISPATCH, norm_symbol(TOOL_DISPATCH)}:
        return None
    return _tool_norm_map().get(s) or _tool_norm_map().get(norm_symbol(s))


def allowed_tools_for_intent(intent: str) -> set[str | None]:
    """Liste blanche d'outils pour un intent (= ``{ROUTE[intent]}``)."""
    raw = (intent or "").strip()
    if not raw:
        return set()
    intent_key = norm_symbol(raw) or raw.casefold()
    screaming = _intent_norm_map().get(intent_key) or raw.upper()
    if screaming in ROUTE:
        return {ROUTE[screaming]}
    if raw in ROUTE:
        return {ROUTE[raw]}
    return set()


def _tool_allowed_for_intent(intent: str, tool: str | None) -> bool:
    allowed = allowed_tools_for_intent(intent)
    if not allowed:
        return False
    return tool in allowed


def clear_route_cache(user_id: str | None = None) -> None:
    """Invalide le cache de routage (tout, ou un scope donné)."""
    global _route_caches
    if user_id is None:
        _route_caches = {}
        return
    uid = _route_uid(user_id)
    _route_caches.pop(uid, None)
    # Compat : aussi purger l'ancien scope UI si distinct
    _route_caches.pop(_uid(user_id), None)


def refresh_route_cache(user_id: str | None = None) -> dict[str, Any]:
    """Charge ``route_vers`` depuis le scope système dans le cache processus."""
    global _route_caches
    uid = _route_uid(user_id)
    listed = list_intent_routes(uid, limit=1000)
    cache: dict[str, str | None] = {}
    if listed.get("ok"):
        for row in listed.get("data") or []:
            intent_sym = str(row.get("intent") or "").strip()
            tool_sym = str(row.get("tool") or "").strip()
            if not intent_sym:
                continue
            cache[intent_sym] = _canonical_tool(tool_sym)
            cache.setdefault(intent_sym.casefold(), cache[intent_sym])
            # Clé normalisée (norm_symbol)
            nk = norm_symbol(intent_sym)
            if nk:
                cache.setdefault(nk, cache[intent_sym])
    _route_caches[uid] = cache
    return {
        "ok": bool(listed.get("ok")),
        "user_id": uid,
        "size": len(cache),
        "error": listed.get("error"),
    }


def _ensure_route_cache(user_id: str | None = None) -> dict[str, str | None]:
    uid = _route_uid(user_id)
    if uid not in _route_caches:
        refresh_route_cache(uid)
    return _route_caches.get(uid) or {}


def resolve_route(
    intent: str,
    user_id: str | None = None,
    *,
    allow_fallback: bool = True,
) -> dict[str, Any]:
    """Résout intent → tool via le graphe système ``route_vers``.

    L'outil graphe doit appartenir à la liste blanche ``ROUTE[intent]`` ;
    sinon log + fallback ROUTE. Le ``user_id`` client n'influence pas le
    graphe de routage (scope ``INTENT_ROUTE_USER``).

    Retour :
      ok, tool (str|None), source (graph|fallback|none), intent
    ``tool is None`` = intent connu mais traité inline (dispatch).
    """
    raw = (intent or "").strip()
    if not raw:
        return {
            "ok": False,
            "tool": None,
            "source": "none",
            "intent": intent,
            "error": "intent vide",
        }

    intent_key = norm_symbol(raw) or raw.casefold()

    def _fallback() -> dict[str, Any]:
        if not (allow_fallback and not INTENT_GRAPH_ROUTE_STRICT):
            return {
                "ok": False,
                "tool": None,
                "source": "none",
                "intent": raw,
                "intent_key": intent_key,
                "error": f"pas de route_vers pour {raw!r}",
            }
        screaming = _intent_norm_map().get(intent_key) or raw.upper()
        if screaming in ROUTE:
            return {
                "ok": True,
                "tool": ROUTE[screaming],
                "source": "fallback",
                "intent": screaming,
                "intent_key": intent_key,
            }
        if raw in ROUTE:
            return {
                "ok": True,
                "tool": ROUTE[raw],
                "source": "fallback",
                "intent": raw,
                "intent_key": intent_key,
            }
        return {
            "ok": False,
            "tool": None,
            "source": "none",
            "intent": raw,
            "intent_key": intent_key,
            "error": f"pas de route_vers pour {raw!r}",
        }

    # 1) Graphe système (si activé) — jamais le graphe user client
    if route_from_graph_enabled():
        cache = _ensure_route_cache(user_id)
        for key in (intent_key, raw.casefold(), raw.upper()):
            if key not in cache:
                continue
            tool = cache[key]
            if _tool_allowed_for_intent(raw, tool):
                return {
                    "ok": True,
                    "tool": tool,
                    "source": "graph",
                    "intent": raw,
                    "intent_key": intent_key,
                }
            _log.warning(
                "route_vers ignoré (outil hors whitelist) intent=%r tool=%r "
                "scope=%s — fallback ROUTE",
                raw,
                tool,
                INTENT_ROUTE_USER,
            )
            break

    # 2) Fallback ROUTE (seed code) — sauf strict
    return _fallback()


def catalog_entries() -> list[dict[str, str | None]]:
    """Liste déterministe {intent, tool} dérivée de ROUTE + INTENTS."""
    rows: list[dict[str, str | None]] = []
    seen: set[str] = set()
    for intent in sorted(INTENTS):
        tool = ROUTE.get(intent)
        rows.append({"intent": intent, "tool": tool})
        seen.add(intent)
    # Sécurité : clés ROUTE hors INTENTS (ne devrait pas arriver)
    for intent, tool in sorted(ROUTE.items()):
        if intent in seen:
            continue
        rows.append({"intent": intent, "tool": tool})
    return rows


def seed_intent_tool_graph(
    user_id: str | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Écrit le catalogue dans le graphe système (instances + pairs + déclaration).

    ``force`` ignore le kill switch (endpoint manuel / tests).
    Écrit sous ``INTENT_ROUTE_USER`` (scope routage), pas sous le user client.
    ``user_id`` explicite n'est honoré que s'il égale déjà le scope système
    (tests) — sinon on force le scope routage.
    """
    if not force and not seed_enabled():
        return {
            "ok": True,
            "skipped": True,
            "reason": "INTENT_GRAPH_SEED=0",
            "user_id": _route_uid(user_id),
        }

    from core.relations_ops import add_pair, add_relation_decl
    from core.relations_store import add_instance, add_subset

    # Seed routage → scope système uniquement (sauf override explicite = même id)
    uid = _route_uid(user_id)
    if user_id and str(user_id).strip() == uid:
        uid = str(user_id).strip()
    errors: list[str] = []
    n_intent = 0
    n_tool = 0
    n_route = 0
    n_dispatch = 0
    tools_written: set[str] = set()

    # Taxonomie minimale
    for child, parent in (
        (SET_INTENT, "concept_systeme"),
        (SET_TOOL, "concept_systeme"),
        ("concept_systeme", "entite"),
    ):
        r = add_subset(uid, child, parent)
        if not r.get("ok"):
            errors.append(f"subset {child}⊆{parent}: {r.get('error')}")

    decl = add_relation_decl(
        uid, REL_ROUTE, SET_INTENT, SET_TOOL, allow_system=True
    )
    if not decl.get("ok"):
        errors.append(f"decl {REL_ROUTE}: {decl.get('error')}")

    # Outil sentinelle pour intents inline (pas de ROUTE tool)
    r_disp = add_instance(uid, TOOL_DISPATCH, SET_TOOL)
    if r_disp.get("ok"):
        tools_written.add(norm_symbol(TOOL_DISPATCH))
        n_tool += 1
    else:
        errors.append(f"instance {TOOL_DISPATCH}: {r_disp.get('error')}")

    for entry in catalog_entries():
        intent_raw = str(entry["intent"] or "")
        tool_raw = entry.get("tool")
        intent_sym = norm_symbol(intent_raw)
        if not intent_sym:
            continue

        ri = add_instance(uid, intent_sym, SET_INTENT)
        if ri.get("ok"):
            n_intent += 1
        else:
            errors.append(f"instance intent {intent_sym}: {ri.get('error')}")
            continue

        if tool_raw:
            tool_sym = norm_symbol(str(tool_raw))
            if not tool_sym:
                continue
            if tool_sym not in tools_written:
                rt = add_instance(uid, tool_sym, SET_TOOL)
                if rt.get("ok"):
                    tools_written.add(tool_sym)
                    n_tool += 1
                else:
                    errors.append(f"instance outil {tool_sym}: {rt.get('error')}")
                    continue
            rp = add_pair(
                uid, REL_ROUTE, intent_sym, tool_sym, allow_system=True
            )
            if rp.get("ok"):
                n_route += 1
            else:
                errors.append(
                    f"pair {intent_sym}-[{REL_ROUTE}]->{tool_sym}: {rp.get('error')}"
                )
        else:
            rp = add_pair(
                uid, REL_ROUTE, intent_sym, TOOL_DISPATCH, allow_system=True
            )
            if rp.get("ok"):
                n_dispatch += 1
                n_route += 1
            else:
                errors.append(
                    f"pair {intent_sym}-[{REL_ROUTE}]->{TOOL_DISPATCH}: {rp.get('error')}"
                )

    # Outils déclarés dans TOOLS mais absents de ROUTE
    for tool_raw in sorted(TOOLS):
        tool_sym = norm_symbol(str(tool_raw))
        if not tool_sym or tool_sym in tools_written:
            continue
        rt = add_instance(uid, tool_sym, SET_TOOL)
        if rt.get("ok"):
            tools_written.add(tool_sym)
            n_tool += 1
        else:
            errors.append(f"instance outil orphelin {tool_sym}: {rt.get('error')}")

    out = {
        "ok": len(errors) == 0,
        "user_id": uid,
        "intents": n_intent,
        "tools": n_tool,
        "routes": n_route,
        "dispatch_routes": n_dispatch,
        "relation": REL_ROUTE,
        "errors": errors[:20],
        "error_count": len(errors),
    }
    # Recharge le cache de routage runtime après seed
    try:
        clear_route_cache()
        out["cache"] = refresh_route_cache(uid)
    except Exception as exc:
        out["cache"] = {"ok": False, "error": str(exc)}
    return out


def list_intent_routes(
    user_id: str | None = None,
    *,
    limit: int = 300,
) -> dict[str, Any]:
    """Lit les pairs ``route_vers`` (+ fallback catalogue code si graphe vide)."""
    uid = _uid(user_id)
    rows: list[dict[str, Any]] = []
    try:
        from graph.store import vers_neo4j

        if vers_neo4j():
            from graph.neo4j_store import run

            data = run(
                """
                MATCH (a:Symbole {user_id: $u})-[r:PAIR {rel: $rel}]->(b:Symbole)
                RETURN a.nom AS intent, b.nom AS tool
                ORDER BY a.nom, b.nom
                LIMIT $lim
                """,
                u=uid,
                rel=norm_symbol(REL_ROUTE),
                lim=max(1, min(int(limit), 1000)),
            )
            rows = [
                {"intent": d.get("intent"), "tool": d.get("tool"), "source": "graph"}
                for d in data
            ]
        else:
            from db import get_connection

            conn = get_connection()
            try:
                data = conn.execute(
                    """
                    SELECT left_el AS intent, right_el AS tool
                    FROM relation_pairs
                    WHERE user_id = %s AND rel_name = %s
                    ORDER BY left_el, right_el
                    LIMIT %s
                    """,
                    (uid, norm_symbol(REL_ROUTE), max(1, min(int(limit), 1000))),
                ).fetchall()
                rows = []
                for r in data or []:
                    d = dict(r) if hasattr(r, "keys") else {"intent": r[0], "tool": r[1]}
                    rows.append(
                        {
                            "intent": d.get("intent"),
                            "tool": d.get("tool"),
                            "source": "graph",
                        }
                    )
            finally:
                conn.close()
    except Exception as exc:
        return {
            "ok": False,
            "user_id": uid,
            "count": 0,
            "data": [],
            "error": str(exc),
            "catalog_size": len(catalog_entries()),
        }

    return {
        "ok": True,
        "user_id": uid,
        "count": len(rows),
        "data": rows,
        "relation": norm_symbol(REL_ROUTE),
        "catalog_size": len(catalog_entries()),
    }
