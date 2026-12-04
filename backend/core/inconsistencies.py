"""Contradictions du graphe symbolique, et équivalences ⊆.

Une contradiction (atome à la fois affirmé ou dérivé, et nié) reste visible.
Un cycle ⊆ n'est pas une impossibilité : les ensembles du cycle sont une
équivalence (A ≡ B), pas une incohérence.

La clôture retire quand même l'atome nié des ensembles dérivés (négation par
défaut / exception). L'écriture, elle, refuse une contradiction nouvelle
(voir ``core.write_guard``).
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


def _subset_graph(
    subsets: set[tuple[str, str]],
) -> tuple[dict[str, set[str]], set[str]]:
    graph: dict[str, set[str]] = {}
    nodes: set[str] = set()
    for a, b in subsets:
        graph.setdefault(a, set()).add(b)
        nodes.add(a)
        nodes.add(b)
    return graph, nodes


def detect_equivalences(subsets: set[tuple[str, str]]) -> list[dict]:
    """Classes A ≡ B … dès qu'un cycle ⊆ relie des ensembles.

    Composante fortement connexe de taille > 1, ou boucle A ⊆ A.
    Une chaîne A ⊆ B ⊆ C sans retour n'est pas une équivalence.
    """
    graph, nodes = _subset_graph(subsets)
    if not nodes:
        return []
    rev: dict[str, set[str]] = {}
    for src, dests in graph.items():
        for dst in dests:
            rev.setdefault(dst, set()).add(src)

    order: list[str] = []
    color: dict[str, int] = {}
    for start in sorted(nodes):
        if start in color:
            continue
        stack = [(start, False)]
        while stack:
            node, done = stack.pop()
            if done:
                order.append(node)
                continue
            if color.get(node) == 1:
                continue
            color[node] = 1
            stack.append((node, True))
            for nxt in sorted(graph.get(node, ())):
                if color.get(nxt) != 1:
                    stack.append((nxt, False))

    seen2: set[str] = set()
    classes: list[list[str]] = []
    for start in reversed(order):
        if start in seen2:
            continue
        stack = [start]
        comp: list[str] = []
        seen2.add(start)
        while stack:
            node = stack.pop()
            comp.append(node)
            for nxt in sorted(rev.get(node, ())):
                if nxt not in seen2 and nxt in nodes:
                    seen2.add(nxt)
                    stack.append(nxt)
        group = set(comp)
        cyclic = False
        for src in group:
            for dst in graph.get(src, ()):
                if dst in group:
                    cyclic = True
                    break
            if cyclic:
                break
        if not cyclic:
            continue
        if len(group) == 1:
            only = next(iter(group))
            if only not in graph.get(only, ()):
                continue
        classes.append(sorted(group))
    classes.sort()
    return [{"sets": group} for group in classes]


def detect_inconsistencies(
    subsets: set[tuple[str, str]],
    neg_sub: set[tuple[str, str]],
    neg_inst: set[tuple[str, str]],
    pre_filter_instances: set[tuple[str, str]],
) -> list[dict]:
    """Atomes à la fois affirmés (ou dérivés) et niés.

    ``pre_filter_instances`` est l'ensemble des ∈ avant le retrait final des
    négations. Une conclusion de règle bloquée par une exception n'y figure
    pas : ce n'est pas une contradiction, c'est une négation par défaut.
    Les cycles ⊆ sont des équivalences (``detect_equivalences``), pas des
    incohérences.
    """
    found: list[dict] = []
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
