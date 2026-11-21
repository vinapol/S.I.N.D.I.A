"""Moteur d'inférence ∈ / ⊆ / ∪ ∩ ∖ × / R ⊆ A × B / règles si-alors."""

from __future__ import annotations

from core.infer_close import close_instances, close_subsets
from core.infer_ops import apply_set_ops
from core.infer_pairs import derive_pairs
from core.infer_rules import apply_rules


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
    rules: set[tuple[str, str, str]] | None = None,
    negatives: set[tuple[str, str, str]] | None = None,
) -> dict:
    ops = set_ops or set()
    dcl = decls or set()
    prs = pairs or set()
    rls = rules or set()
    neg = negatives or set()
    neg_inst = {(a, b) for k, a, b in neg if k == "not_instance"}
    neg_sub = {(a, b) for k, a, b in neg if k == "not_subset"}

    closed_sub = close_subsets(subsets) - neg_sub
    derived = close_instances(closed_sub, instances)
    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)
    base = set(derived) - neg_inst

    derived = apply_rules(derived, rls, base, neg_inst)
    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)
    derived = apply_rules(derived, rls, base, neg_inst)

    derived_pairs, derived = derive_pairs(dcl, prs, derived, ops)
    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)
    derived = apply_rules(derived, rls, base, neg_inst)
    derived = (derived - neg_inst) - neg_sub

    return {
        "subsets": closed_sub - neg_sub,
        "instances": derived,
        "pairs": derived_pairs,
        "neg_instances": neg_inst,
        "neg_subsets": neg_sub,
    }
