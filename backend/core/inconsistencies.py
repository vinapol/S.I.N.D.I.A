"""Incohérences du graphe symbolique — rapportées, pas effacées en silence.

Philosophie HITL : une contradiction ou un cycle reste visible pour qu'un
humain tranche. Le moteur continue de calculer une clôture (la négation
explicite l'emporte dans les ensembles dérivés, comme une exception), mais
le conflit figure dans ``inconsistencies``.
"""

from __future__ import annotations

import json

from core.infer_close import close_subsets


def sort_inconsistencies(items: list[dict]) -> list[dict]:
    return sorted(
        items,
        key=lambda d: (
            d.get("kind", ""),
            json.dumps(d, ensure_ascii=False, sort_keys=True),
        ),
    )


def _canon_cycle(cycle: list[str]) -> tuple[str, ...]:
    """Cycle normalisé : sommet minimal en tête, retour au départ à la fin."""
    body = cycle[:-1]
    if not body:
        return tuple(cycle)
    start = min(body)
    i = body.index(start)
    rotated = body[i:] + body[:i]
    return tuple(rotated + [rotated[0]])


def _subset_cycles(subsets: set[tuple[str, str]]) -> list[list[str]]:
    """Cycles dirigés de ⊆ (boucle A ⊆ A comprise)."""
    graph: dict[str, set[str]] = {}
    nodes: set[str] = set()
    for a, b in subsets:
        graph.setdefault(a, set()).add(b)
        nodes.add(a)
        nodes.add(b)

    found: set[tuple[str, ...]] = set()
    for start in sorted(nodes):
        stack: list[tuple[str, list[str]]] = [(start, [start])]
        steps = 0
        while stack and steps < 4000:
            steps += 1
            node, path = stack.pop()
            if len(path) > 48:
                continue
            for nxt in sorted(graph.get(node, ())):
                if nxt == start and len(path) >= 1:
                    found.add(_canon_cycle(path + [start]))
                    continue
                if nxt < start or nxt in path:
                    continue
                stack.append((nxt, path + [nxt]))

    if not found:
        # Filet : la clôture réflexive (a, a) n'existe que s'il y a un cycle.
        for a, b in close_subsets(subsets):
            if a == b:
                found.add((a, a))
    return [list(c) for c in sorted(found)]


def detect_inconsistencies(
    subsets: set[tuple[str, str]],
    neg_sub: set[tuple[str, str]],
    neg_inst: set[tuple[str, str]],
    pre_filter_instances: set[tuple[str, str]],
) -> list[dict]:
    """Cycles ⊆, et atomes à la fois affirmés (ou dérivés) et niés.

    ``pre_filter_instances`` est l'ensemble des ∈ avant le retrait final des
    négations. Une conclusion de règle bloquée par une exception n'y figure
    pas : ce n'est pas une contradiction, c'est une négation par défaut.
    """
    found: list[dict] = []
    for cycle in _subset_cycles(subsets):
        found.append({"kind": "subset_cycle", "cycle": cycle})
    closed = close_subsets(subsets)
    for child, parent in sorted(closed & neg_sub):
        found.append(
            {
                "kind": "subset_contradiction",
                "child": child,
                "parent": parent,
            }
        )
    for element, set_name in sorted(pre_filter_instances & neg_inst):
        found.append(
            {
                "kind": "membership_contradiction",
                "element": element,
                "set": set_name,
            }
        )
    return sort_inconsistencies(found)
