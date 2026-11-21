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
    }
)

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


def auto_args_for(tool_name: str, message: str) -> dict | None:
    """Args prêts pour l'auto-exécution, ou None si le tool n'est pas auto."""
    if tool_name not in AUTO_SAFE_TOOLS:
        return None
    base = dict(_AUTO_ARGS.get(tool_name, {}))
    if tool_name in {"web_search", "recall_memory"}:
        query = " ".join((message or "").split())[:300]
        if not query:
            return None
        base["query"] = query
    return base
