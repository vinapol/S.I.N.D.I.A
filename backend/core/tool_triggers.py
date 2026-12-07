"""Déduction des outils utilisables « en plus » selon la situation.

Les déclencheurs appris ({condition, tool_name}) s'activent quand :
  1. le mot de la condition apparaît tel quel dans le message, OU
  2. un symbole mentionné appartient (directement ou dérivable) à l'ensemble
     condition — le graphe fait le pont (« toucan ⊆ oiseau » + « oiseau →
     recall_memory » ⇒ parler de toucan autorise recall_memory).

Liste fermée **locale** uniquement (pas de web / mail / fichiers). Les outils
MCP ne passent que si le catalogue porte ``read_safe=true`` explicite — aucune
heuristique ``search_*`` / ``get_*``.
"""

from __future__ import annotations

import re

from core.infer import infer_all
from core.relations_store import norm_symbol

# Outils consultatifs locaux : auto-exécutables quand un déclencheur s'active.
AUTO_SAFE_TOOLS = frozenset(
    {
        "recall_memory",
        "agenda_list",
        "system_stats",
    }
)

# Liste fermée des outils qu'un déclencheur peut enregistrer / activer.
# Pas d'ide_*, pas de run_python, pas de web/mail/fichiers.
TRIGGERABLE_TOOLS = frozenset(AUTO_SAFE_TOOLS)
_FORBIDDEN_TRIGGER_TOOLS = frozenset({"run_python"})

# Args minimaux par tool auto-exécutable (user_id est ajouté par l'appelant).
_AUTO_ARGS: dict[str, dict[str, object]] = {
    "recall_memory": {"query": None},
    "agenda_list": {},
    "system_stats": {},
}

_WORD_SPLIT = re.compile(r"\W+")


def deduce_tools(
    graph: dict,
    triggers: set[tuple[str, str]],
    message: str,
    arg_symbols: set[str] | None = None,
) -> list[str]:
    """Déclencheurs applicables au message → tools dedupliqués.

    graph       : dictionnaire complet (subsets/instances/ops/decls/pairs/rules/negatives)
    triggers    : {(condition, tool_name)} appris
    message     : texte libre de l'utilisateur
    arg_symbols : symboles de la payload en cours (optionnel)
    """
    tokens = {norm_symbol(w) for w in _WORD_SPLIT.split(message or "")}
    tokens.discard("")
    if arg_symbols:
        tokens |= arg_symbols
    if not tokens or not triggers:
        return []

    derived = infer_all(
        graph.get("subsets") or set(),
        graph.get("instances") or set(),
        graph.get("set_ops") or set(),
        graph.get("decls") or set(),
        graph.get("pairs") or set(),
        graph.get("rules"),
        graph.get("negatives"),
    )

    out: list[str] = []
    for condition, tool_name in triggers:
        if tool_name in out:
            continue
        if not is_triggerable_tool(tool_name):
            continue
        if condition in tokens:
            out.append(tool_name)
            continue
        # pont par le graphe : un symbole cité est-il (sous-)membre de condition ?
        if any(
            (t, condition) in derived["instances"]
            or (t, condition) in derived["subsets"]
            for t in tokens
        ):
            out.append(tool_name)
    return out


def is_triggerable_tool(tool_name: str) -> bool:
    """True si un déclencheur peut cibler cet outil (liste fermée)."""
    name = (tool_name or "").strip()
    if not name:
        return False
    if name in _FORBIDDEN_TRIGGER_TOOLS or name.startswith("ide_"):
        return False
    if name in TRIGGERABLE_TOOLS:
        return True
    if name.startswith("mcp."):
        try:
            from world.mcp_catalog import is_mcp_read_safe

            # Uniquement si le catalogue a un drapeau explicite (pas d'heuristique).
            return is_mcp_read_safe(name, require_catalog=True)
        except Exception:
            return False
    return False


def refuse_non_triggerable_tool(tool_name: str) -> dict | None:
    """None si autorisé ; sinon payload d'erreur pour assert_tool_trigger."""
    if is_triggerable_tool(tool_name):
        return None
    label = (tool_name or "").strip() or "?"
    return {
        "ok": False,
        "error": (
            f"outil non déclenchable: {label!r} — "
            "liste fermée locale (recall_memory, agenda_list, system_stats ; "
            "MCP seulement si read_safe explicite au catalogue)"
        ),
        "code": "tool_trigger_forbidden",
        "tool_name": label,
    }


def is_auto_safe_tool(tool_name: str) -> bool:
    """True si tool natif safe ou MCP lecture indexé (`mcp.<server>.<tool>`)."""
    return is_triggerable_tool(tool_name)


def auto_args_for(tool_name: str, message: str) -> dict | None:
    """Args prêts pour l'auto-exécution, ou None si le tool n'est pas auto."""
    if tool_name.startswith("mcp."):
        try:
            from world.mcp_catalog import (
                default_mcp_arguments,
                is_mcp_read_safe,
                parse_mcp_tool_id,
            )

            if not is_mcp_read_safe(tool_name, require_catalog=True):
                return None
            parsed = parse_mcp_tool_id(tool_name)
            if not parsed:
                return None
            server, tool = parsed
            return {
                "server": server,
                "tool": tool,
                "arguments": default_mcp_arguments(server, tool, message),
            }
        except Exception:
            return None
    if tool_name not in AUTO_SAFE_TOOLS:
        return None
    base = dict(_AUTO_ARGS.get(tool_name, {}))
    if tool_name == "recall_memory":
        query = " ".join((message or "").split())[:300]
        if not query:
            return None
        base["query"] = query
    return base
