"""Refus d'une écriture qui rend le modèle impossible.

Une contradiction est un atome à la fois affirmé ou dérivé, et nié :
``x ∈ S`` et ``x ∉ S`` (y compris parce que ``x ∈ A`` et ``A ⊆ S``), ou
``A ⊆ B`` et ``A ⊄ B``. L'écriture est refusée avant la persistance.

Une exception (règle si-alors bloquée par une négation, ou « sauf … ») ne
produit pas l'atome : ce n'est pas une contradiction, l'écriture passe.

Un cycle ⊆ n'est pas une impossibilité : il devient une équivalence, il
n'est pas un motif de refus.
"""

from __future__ import annotations

import json

from core.infer import infer_all

_FORBIDDEN = frozenset({"membership_contradiction", "subset_contradiction"})

_KEYS = (
    "subsets",
    "instances",
    "set_ops",
    "decls",
    "pairs",
    "rules",
    "negatives",
)


def _copy_graph(graph: dict) -> dict:
    out: dict = {}
    for key in _KEYS:
        out[key] = set(graph.get(key) or set())
    return out


def _apply(graph: dict, change: tuple) -> dict:
    g = _copy_graph(graph)
    kind = change[0]
    if kind == "instance":
        _, element, set_name = change
        g["instances"].add((element, set_name))
    elif kind == "subset":
        _, child, parent = change
        g["subsets"].add((child, parent))
    elif kind == "negative":
        _, neg_kind, left, right = change
        g["negatives"].add((neg_kind, left, right))
    elif kind == "rule":
        _, cond, concl, exc = change
        g["rules"].add((cond, concl, exc or ""))
    elif kind == "set_op":
        _, result, op, left, right = change
        g["set_ops"].add((result, op, left, right))
    elif kind == "decl":
        _, name, domain, codomain = change
        g["decls"].add((name, domain, codomain))
    elif kind == "pair":
        _, rel, left, right = change
        g["pairs"].add((rel, left, right))
    else:
        raise ValueError(f"écriture inconnue : {kind}")
    return g


def _run(graph: dict) -> dict:
    return infer_all(
        graph["subsets"],
        graph["instances"],
        graph["set_ops"],
        graph["decls"],
        graph["pairs"],
        graph["rules"],
        graph["negatives"],
        backend="python",
    )


def _sig(item: dict) -> str:
    return json.dumps(item, ensure_ascii=False, sort_keys=True)


def new_contradictions(before: dict, after: dict) -> list[dict]:
    """Contradictions présentes dans ``after`` et absentes de ``before``."""
    prev = {
        _sig(i)
        for i in _run(before)["inconsistencies"]
        if i.get("kind") in _FORBIDDEN
    }
    fresh = []
    for item in _run(after)["inconsistencies"]:
        if item.get("kind") not in _FORBIDDEN:
            continue
        if _sig(item) in prev:
            continue
        fresh.append(item)
    return fresh


def _phrase(item: dict) -> str:
    if item["kind"] == "membership_contradiction":
        el, s = item["element"], item["set"]
        return f"{el} ∈ {s} et {el} ∉ {s} (directement ou par inclusion)"
    child, parent = item["child"], item["parent"]
    return f"{child} ⊆ {parent} et {child} ⊄ {parent}"


def assess_write(graph: dict, change: tuple) -> dict | None:
    """``None`` si l'écriture est possible. Sinon un dict ``ok: False`` pour le HITL.

    Les relations système sont refusées en amont (``relations_ops`` /
    ``refuse_system_relation``) pour laisser le seed ``allow_system=True``.
    """
    fresh = new_contradictions(graph, _apply(graph, change))
    if not fresh:
        return None
    detail = " ; ".join(_phrase(i) for i in fresh)
    return {
        "ok": False,
        "refused": True,
        "error": f"écriture refusée : contradiction — {detail}",
        "contradictions": fresh,
    }


def guard_user_write(user_id: str, change: tuple) -> dict | None:
    """Charge le graphe persistant et applique ``assess_write``."""
    from core.relations_graph import get_full_graph

    return assess_write(get_full_graph(user_id), change)
