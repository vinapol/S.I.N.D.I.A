"""
Registry des tools SINDIA.

Pour ajouter un tool :
  1. Implémenter la fonction (ex. memory/… ou tools/…).
  2. L’enregistrer dans TOOL_FUNCS.
  3. Déclarer intent + required args + ROUTE dans core/sets.py.
  4. Étendre le prompt de input/parse.py (nouveaux symboles).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from memory.create_memory import create_memory
from memory.recall_memory import recall_memory
from tools.document_tools import (
    list_documents_tool,
    read_document_tool,
    save_document_text,
)
from tools.fill_relations import fill_relations
from tools.inference_tools import (
    assert_instance,
    assert_pair,
    assert_relation,
    assert_set_op,
    assert_subset,
    deduce_membership,
    deduce_pair,
)
from tools.web_search import web_search

ToolFn = Callable[..., dict[str, Any]]

TOOL_FUNCS: dict[str, ToolFn] = {
    "create_memory": create_memory,
    "recall_memory": recall_memory,
    "assert_subset": assert_subset,
    "assert_instance": assert_instance,
    "assert_set_op": assert_set_op,
    "assert_relation": assert_relation,
    "assert_pair": assert_pair,
    "deduce_membership": deduce_membership,
    "deduce_pair": deduce_pair,
    "read_document": read_document_tool,
    "list_documents": list_documents_tool,
    "save_document_text": save_document_text,
    "web_search": web_search,
    "fill_relations": fill_relations,
}


def get_tool(name: str) -> ToolFn | None:
    return TOOL_FUNCS.get(name)


def list_tools() -> list[str]:
    return sorted(TOOL_FUNCS)
