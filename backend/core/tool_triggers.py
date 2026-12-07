"""Déduction des outils utilisables « en plus » selon la situation.

Les déclencheurs appris ({condition, tool_name}) s'activent quand :
  1. le mot de la condition apparaît tel quel dans le message, OU
  2. un symbole mentionné appartient (directement ou dérivable) à l'ensemble
     condition — le graphe fait le pont (« toucan ⊆ oiseau » + « oiseau →
     web_search » ⇒ parler de toucan autorise web_search).

Aucune écriture ni décision de narration ici : on renvoie une liste filtrée
les outils sûrs (lecture/consultation) auto-exécutables et ceux seulement
suggérés (écriture, mail, fichiers → jamais lancés automatiquement).
"""

from __future__ import annotations

import re

from core.infer import infer_all
from core.relations_store import norm_symbol

# Outils consultatifs : peuvent être lancés d'eux-mêmes quand un déclencheur
# s'active (aucune écriture, aucun envoi, aucun effet hors mémoire).
AUTO_SAFE_TOOLS = frozenset(
    {
        "web_search",
        "recall_memory",
        "agenda_list",
        "mail_list",
        "list_documents",
        "list_files",
        "read_pdf_invoice",
        "ocr_pdf",
        "read_page",
        "weather_free",
        "github_rest",
        "system_stats",
    }
)

# Liste fermée des outils qu'un déclencheur peut enregistrer / activer.
# Pas d'ide_*, pas de run_python, pas d'outils à effet de bord.
TRIGGERABLE_TOOLS = frozenset(AUTO_SAFE_TOOLS)
_FORBIDDEN_TRIGGER_TOOLS = frozenset({"run_python"})

# Outils à effet (écriture/envoi) : seulement suggérés, jamais auto.
# mail_send, agenda_create, create_file, save_document_text, fill_relations…

# Args minimaux par tool auto-exécutable (user_id est ajouté par l'appelant).
_AUTO_ARGS: dict[str, dict[str, object]] = {
    "web_search": {"query": None},        # rempli avec le message
    "recall_memory": {"query": None},
    "agenda_list": {},
    "mail_list": {},
    "list_documents": {},
    "list_files": {},
    "read_pdf_invoice": {"query": None},  # chemin .pdf si présent dans le message
    "ocr_pdf": {"query": None, "max_chars": 6000},
    "read_page": {"max_chars": 4000},  # url remplie si présente dans le message
    "weather_free": {"query": None},
    "github_rest": {"query": None},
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

            return is_mcp_read_safe(name)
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
            "liste fermée (lecture seule ; pas ide_* ni run_python)"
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

            if not is_mcp_read_safe(tool_name):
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
    if tool_name in {"web_search", "recall_memory", "weather_free"}:
        query = " ".join((message or "").split())[:300]
        if not query:
            return None
        base["query"] = query
    elif tool_name == "github_rest":
        query = " ".join((message or "").split())[:300]
        if not query:
            return None
        base["query"] = query
        m = re.search(r"(?i)\b([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\b", message or "")
        if m:
            base["repo"] = m.group(1)
    elif tool_name in {"read_pdf_invoice", "ocr_pdf"}:
        m = re.search(
            r"(?i)(~/[\w./\-]+\.pdf|/[\w./\-]+\.pdf|[\w./\-]+\.pdf)",
            message or "",
        )
        if not m:
            return None  # pas de chemin → suggéré seulement
        base["path"] = m.group(1)
        base["query"] = m.group(1)
        if tool_name == "ocr_pdf":
            base["max_chars"] = int(base.get("max_chars") or 6000)
    elif tool_name == "read_page":
        m = re.search(r"(?i)(https?://\S+)", message or "")
        if not m:
            return None
        url = m.group(1).rstrip(").,;]")
        base["url"] = url
        base["max_chars"] = int(base.get("max_chars") or 4000)
    return base
