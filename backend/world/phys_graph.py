"""Graphe physique isolé — partition ``{user_id}__phys``.

Les faits sandbox / téléphone (rigid_body, sur, en_chute, inclinaison…)
n'entrent PAS dans le graphe métier principal. Même moteur relations
(Neo4j / Postgres), autre ``user_id`` de partition.
"""

from __future__ import annotations

import os
from typing import Any

from core.identity import DEFAULT_USER_ID

PHYS_GRAPH_SUFFIX = os.getenv("PHYS_GRAPH_SUFFIX", "__phys").strip() or "__phys"


def _base_uid(user_id: str | None) -> str:
    return (user_id or os.getenv("DEFAULT_USER_ID") or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID


def phys_graph_user_id(user_id: str | None = None) -> str:
    """Partition graphe physique pour un utilisateur métier."""
    uid = _base_uid(user_id)
    if uid.endswith(PHYS_GRAPH_SUFFIX):
        return uid
    return f"{uid}{PHYS_GRAPH_SUFFIX}"


def is_phys_graph_user(user_id: str | None) -> bool:
    return _base_uid(user_id).endswith(PHYS_GRAPH_SUFFIX)


def get_phys_graph(user_id: str | None = None) -> dict[str, Any]:
    """Lit le graphe physique (partition dédiée)."""
    from core.relations_store import get_graph

    gid = phys_graph_user_id(user_id)
    try:
        g = get_graph(gid)
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "graph_user_id": gid,
            "owner_user_id": _base_uid(user_id),
        }
    return {
        "ok": True,
        "graph_user_id": gid,
        "owner_user_id": _base_uid(user_id),
        "partition": "phys",
        "graph": g,
        "n_instances": len(g.get("instances") or []),
        "n_pairs": len(g.get("pairs") or []),
        "n_subsets": len(g.get("subsets") or []),
        "n_rules": len(g.get("rules") or []),
    }
