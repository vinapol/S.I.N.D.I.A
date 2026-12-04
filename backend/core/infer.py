"""Moteur d'inférence ∈ / ⊆ / ∪ ∩ ∖ × / R ⊆ A × B / règles / équiv / applications.

Backend par défaut : Python (``_infer_python``). ``INFER_BACKEND=clingo``
(ou ``backend="clingo"``) délègue à ``core.asp_backend``, mêmes clés en
sortie. Les règles à variables et les contraintes d'intégrité ne sont
prises en compte que par clingo. Les relations d'équivalence (``R ∈
equivalence``) et les applications (``R ∈ application``) ne sont calculées
que par le backend Python.
"""

from __future__ import annotations

import os

from core.equivalence import apply_name_equivalence
from core.inconsistencies import detect_equivalences, detect_inconsistencies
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

_EQUIV_RELS = {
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


def infer(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]] | None = None,
    decls: set[tuple[str, str, str]] | None = None,
    pairs: set[tuple[str, str, str]] | None = None,
) -> set[tuple[str, str]]:
    """Compat : retourne uniquement les ∈ dérivées."""
    return infer_all(subsets, instances, set_ops, decls, pairs)["instances"]


def resolve_backend(explicit: str | None = None) -> str:
    """``python`` (défaut) ou ``clingo``."""
    raw = explicit if explicit is not None else os.getenv("INFER_BACKEND", "python")
    name = (raw or "python").strip().lower()
    if name in {"clingo", "asp"}:
        return "clingo"
    return "python"


def _split_neg(
    negatives: set[tuple[str, str, str]] | None,
) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    neg = negatives or set()
    neg_inst = {(a, b) for k, a, b in neg if k == "not_instance"}
    neg_sub = {(a, b) for k, a, b in neg if k == "not_subset"}
    return neg_inst, neg_sub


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


def _infer_python(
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
    neg_inst, neg_sub = _split_neg(negatives)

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

    # Équivalences de relation : fermeture puis propagation des ∈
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
        if r in marked_equiv or r in _EQUIV_RELS
    }
    derived = propagate_instances_via_equiv(derived, equiv_only)

    # Applications : catalogue + compositions (hors relations d'équivalence)
    apps = list_applications(
        derived_pairs,
        dcl,
        marked=marked_apps,
        exclude=marked_equiv | _EQUIV_RELS,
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
    pre_filter = set(derived)
    derived = (derived - neg_inst) - neg_sub

    return {
        "subsets": closed_sub - neg_sub,
        "instances": derived,
        "pairs": derived_pairs,
        "neg_instances": neg_inst,
        "neg_subsets": neg_sub,
        "inconsistencies": detect_inconsistencies(
            subsets, neg_sub, neg_inst, pre_filter
        ),
        # Cycles ⊆ (A ≡ B) : liste de {"sets": [...]}.
        "equivalences": detect_equivalences(subsets),
        # Relations d'équivalence (R ∈ equivalence, egal, same_as…).
        "applications": apps,
        "equiv_relations": sorted({r for r, _a, _b in equiv_only}),
        "equiv_pairs": equiv_only,
    }


def infer_all(
    subsets: set[tuple[str, str]],
    instances: set[tuple[str, str]],
    set_ops: set[tuple[str, str, str, str]] | None = None,
    decls: set[tuple[str, str, str]] | None = None,
    pairs: set[tuple[str, str, str]] | None = None,
    rules: set[tuple[str, str, str]] | None = None,
    negatives: set[tuple[str, str, str]] | None = None,
    *,
    var_rules: list[str] | None = None,
    constraints: list[str] | None = None,
    backend: str | None = None,
) -> dict:
    """Clôture ∈ / ⊆ / opérations / relations / règles / équivalences.

    ``inconsistencies`` liste les contradictions ∈/∉ ou ⊆/⊄ (la clôture est
    quand même calculée : la négation explicite retire l'atome des ensembles
    dérivés). ``equivalences`` liste les cycles ⊆ comme A ≡ B, sans les
    compter comme des incohérences. ``equiv_relations`` / ``equiv_pairs``
    portent les relations d'équivalence, ``applications`` le catalogue des
    applications (backend Python).

    ``var_rules`` et ``constraints`` ne sont appliqués que si le backend
    est clingo. Sinon une incohérence ``asp_required`` est ajoutée.
    """
    which = resolve_backend(backend)
    if which == "clingo":
        from core.asp_backend import infer_clingo

        result = infer_clingo(
            subsets,
            instances,
            set_ops,
            decls,
            pairs,
            rules,
            negatives,
            var_rules=var_rules,
            constraints=constraints,
        )
        result.setdefault("applications", [])
        result.setdefault("equiv_relations", [])
        result.setdefault("equiv_pairs", set())
    else:
        result = _infer_python(
            subsets, instances, set_ops, decls, pairs, rules, negatives
        )
        if var_rules or constraints:
            from core.asp_backend import note_asp_required

            result["inconsistencies"] = note_asp_required(result["inconsistencies"])
    # Les deux moteurs : les noms restent distincts, les faits se recopient.
    return apply_name_equivalence(result)
