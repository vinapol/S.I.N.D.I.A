"""Moteur d'inférence ∈ / ⊆ / ∪ ∩ ∖ × / R ⊆ A × B / règles / équiv / applications."""

from __future__ import annotations

from core.infer_apps import (
    compose_applications,
    list_applications,
)
from core.infer_close import close_instances, close_subsets
from core.infer_equiv import (
    close_all_equivalences,
    propagate_instances_via_equiv,
)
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


def _marked_kinds(
    instances: set[tuple[str, str]],
) -> tuple[set[str], set[str]]:
    """Relations marquées : R ∈ equivalence / R ∈ application."""
    equiv: set[str] = set()
    apps: set[str] = set()
    for el, s in instances:
        if s in {"equivalence", "equiv"}:
            equiv.add(el)
        if s in {"application", "fonction", "function"}:
            apps.add(el)
    return equiv, apps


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

    marked_equiv, marked_apps = _marked_kinds(instances)

    closed_sub = close_subsets(subsets) - neg_sub
    derived = close_instances(closed_sub, instances)
    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)
    base = set(derived) - neg_inst

    # Règles d'ensemble (x ∈ A ⇒ x ∈ B)
    derived = apply_rules(derived, rls, base, neg_inst)
    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)
    derived = apply_rules(derived, rls, base, neg_inst)

    # Pairs / applications déclarées
    derived_pairs, derived = derive_pairs(dcl, prs, derived, ops)

    # Équivalences : fermeture puis propagation des ∈
    universe = {x for x, _s in derived} | {a for _r, a, b in derived_pairs} | {
        b for _r, a, b in derived_pairs
    }
    derived_pairs = close_all_equivalences(
        derived_pairs,
        marked=marked_equiv,
        universe=universe,
    )
    equiv_only = {
        (r, a, b)
        for r, a, b in derived_pairs
        if r in marked_equiv
        or r
        in {
            "egal",
            "égale",
            "equiv",
            "equivalence",
            "equivalent",
            "meme",
            "identique",
            "same_as",
            "eq",
        }
    }
    derived = propagate_instances_via_equiv(derived, equiv_only)

    # Applications : catalogue + compositions (hors relations d'équivalence)
    apps = list_applications(
        derived_pairs,
        dcl,
        marked=marked_apps,
        exclude=marked_equiv
        | {
            "egal",
            "égale",
            "equiv",
            "equivalence",
            "equivalent",
            "meme",
            "identique",
            "same_as",
            "eq",
        },
    )
    composed = compose_applications(derived_pairs, apps)
    if composed:
        derived_pairs |= composed
        # Re-dérive ∈ via decls éventuels
        derived_pairs, derived = derive_pairs(dcl, derived_pairs, derived, ops)

    derived = apply_set_ops(derived, ops)
    derived = close_instances(closed_sub, derived)
    derived = apply_rules(derived, rls, base, neg_inst)
    derived = propagate_instances_via_equiv(derived, equiv_only)
    derived = (derived - neg_inst) - neg_sub

    return {
        "subsets": closed_sub - neg_sub,
        "instances": derived,
        "pairs": derived_pairs,
        "neg_instances": neg_inst,
        "neg_subsets": neg_sub,
        "applications": apps,
        "equivalences": sorted({r for r, _a, _b in equiv_only}),
        "equiv_pairs": equiv_only,
    }
