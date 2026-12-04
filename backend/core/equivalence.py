"""Équivalence de noms sans fusion.

Un cycle ⊆ dit que deux symboles sont le même référent (l'étoile du matin
et Vénus). On ne remplace pas l'un par l'autre : chaque fait qui parle de
l'un est aussi un fait qui parle de l'autre. Une classe d'un seul nom
(boucle A ⊆ A) ne recopie rien.
"""

from __future__ import annotations

from core.inconsistencies import sort_inconsistencies


def _classes(result: dict) -> dict[str, tuple[str, ...]]:
    index: dict[str, tuple[str, ...]] = {}
    for eq in result.get("equivalences") or []:
        names = tuple(eq.get("sets") or ())
        if len(names) < 2:
            continue
        for name in names:
            index[name] = names
    return index


def _alts(index: dict[str, tuple[str, ...]], symbol: str) -> tuple[str, ...]:
    return index.get(symbol, (symbol,))


def _expand_binary(rows: set[tuple[str, str]], index: dict[str, tuple[str, ...]]) -> set[tuple[str, str]]:
    out = set(rows)
    for left, right in list(rows):
        for a in _alts(index, left):
            for b in _alts(index, right):
                out.add((a, b))
    return out


def apply_name_equivalence(result: dict) -> dict:
    """Recopie ∈, ⊆, paires et négations sur les noms équivalents."""
    index = _classes(result)
    if not index:
        return result

    inst = _expand_binary(set(result["instances"]), index)
    subs = _expand_binary(set(result["subsets"]), index)
    neg_i = _expand_binary(set(result["neg_instances"]), index)
    neg_s = _expand_binary(set(result["neg_subsets"]), index)
    pairs = set(result["pairs"])
    for rel, left, right in list(pairs):
        for rel2 in _alts(index, rel):
            for a in _alts(index, left):
                for b in _alts(index, right):
                    pairs.add((rel2, a, b))

    contradicted_in = inst & neg_i
    contradicted_sub = subs & neg_s
    inst -= neg_i
    inst -= neg_s
    subs -= neg_s

    incons = list(result.get("inconsistencies") or [])
    have_in = {
        (i.get("element"), i.get("set"))
        for i in incons
        if i.get("kind") == "membership_contradiction"
    }
    have_sub = {
        (i.get("child"), i.get("parent"))
        for i in incons
        if i.get("kind") == "subset_contradiction"
    }
    for element, set_name in sorted(contradicted_in):
        if (element, set_name) not in have_in:
            incons.append(
                {
                    "kind": "membership_contradiction",
                    "element": element,
                    "set": set_name,
                }
            )
    for child, parent in sorted(contradicted_sub):
        if (child, parent) not in have_sub:
            incons.append(
                {
                    "kind": "subset_contradiction",
                    "child": child,
                    "parent": parent,
                }
            )

    out = dict(result)
    out["instances"] = inst
    out["subsets"] = subs
    out["pairs"] = pairs
    out["neg_instances"] = neg_i
    out["neg_subsets"] = neg_s
    out["inconsistencies"] = sort_inconsistencies(incons)
    return out
