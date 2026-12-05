"""Routage déterministe intent → tool.

Le graphe ``route_vers`` vit sous un scope système immuable ; ``ROUTE`` dans
``core.sets`` est la liste blanche (outil autorisé par intent) et le fallback
si le graphe est vide / hors whitelist / injoignable
(sauf ``INTENT_GRAPH_ROUTE_STRICT=1``).
"""

from __future__ import annotations

from core.sets import missing_args, provided_args, is_known_intent


def route_task(intent: str, payload: dict | None = None) -> dict:
    payload = payload or {}
    if not is_known_intent(intent):
        return {"ok": False, "message": "Unknown intent"}

    user_id = payload.get("user_id")
    tool = None
    source = "none"
    try:
        from world.intent_graph import resolve_route

        resolved = resolve_route(str(intent), user_id=user_id)
        if resolved.get("ok"):
            tool = resolved.get("tool")
            source = str(resolved.get("source") or "graph")
        else:
            # resolve_route a déjà tenté le fallback ROUTE sauf strict
            return {
                "ok": False,
                "message": resolved.get("error")
                or f"Missing graph route for intent {intent}",
                "source": resolved.get("source") or "none",
            }
    except Exception as exc:
        # Graphe HS → dernier filet : ROUTE code
        from core.sets import ROUTE

        if intent not in ROUTE:
            return {
                "ok": False,
                "message": f"route graph error: {exc}",
                "source": "error",
            }
        tool = ROUTE[intent]
        source = "fallback_error"

    if tool is None:
        return {"ok": True, "task": None, "args": None, "source": source}

    _ = provided_args  # conservé pour compat : d'autres modules l'importent d'ici
    manquants = missing_args(tool, payload)
    if manquants:
        return {
            "ok": False,
            "message": f"Missing arguments: {manquants}",
            "source": source,
            "task": tool,
        }

    return {"ok": True, "task": tool, "args": payload, "source": source}
