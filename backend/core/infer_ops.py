"""Règles ∪ ∩ ∖ × sur les appartenance dérivées."""

from __future__ import annotations

from core.infer_symbols import pair_symbol


def apply_set_ops(
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]],
) -> set[tuple[str, str]]:
    """
    set_ops: (result, op, left, right)
    Différence : monde clos sur les ∈ connus.
    """
    derived = set(instances)
    changed = True
    while changed:
        changed = False
        by_set: dict[str, set[str]] = {}
        for x, s in derived:
            by_set.setdefault(s, set()).add(x)

        for result, op, left, right in set_ops:
            before = len(derived)
            _apply_one(derived, by_set, result, op, left, right)
            if len(derived) > before:
                changed = True
    return derived


def _apply_one(
    derived: set[tuple[str, str]],
    by_set: dict[str, set[str]],
    result: str,
    op: str,
    left: str,
    right: str,
) -> None:
    L, R = by_set.get(left, set()), by_set.get(right, set())
    if op == "union":
        for x in L | R:
            derived.add((x, result))
    elif op == "intersection":
        for x in L & R:
            derived.add((x, result))
    elif op == "difference":
        for x in L - R:
            derived.add((x, result))
    elif op == "product":
        for a in L:
            for b in R:
                derived.add((pair_symbol(a, b), result))
