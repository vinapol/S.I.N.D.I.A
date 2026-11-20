"""Moteur d'inférence ∈ / ⊆ / ∪ ∩ ∖ × / R ⊆ A × B."""

from __future__ import annotations

from core.infer_close import close_instances, close_subsets
from core.infer_ops import apply_set_ops
from core.infer_pairs import derive_pairs


def infer(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]] | None = None,
    decls: set[tuple[str, str, str]] | None = None,
    pairs: set[tuple[str, str, str]] | None = None,
) -> set[tuple[str, str]]:
    """Compat : retourne uniquement les ∈ dérivées."""
    return infer_all(subsets, instances, set_ops, decls, pairs)["instances"]


def infer_all(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]] | None = None,
    decls: set[tuple[str, str, str]] | None = None,
    pairs: set[tuple[str, str, str]] | None = None,
) -> dict:
    ops = set_ops or set()
    dcl = decls or set()
    prs = pairs or set()

    closed_sub = close_subsets(subsets)
    derived = close_instances(closed_sub, instances)
    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)

    derived_pairs, derived = derive_pairs(dcl, prs, derived, ops)
    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)

    return {
        "subsets": closed_sub,
        "instances": derived,
        "pairs": derived_pairs,
    }
