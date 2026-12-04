"""Moteur d'inférence ∈ / ⊆ / ∪ ∩ ∖ × / R ⊆ A × B / règles si-alors.

Backend par défaut : Python (``_infer_python``). ``INFER_BACKEND=clingo``
(ou ``backend="clingo"``) délègue à ``core.asp_backend``, mêmes clés en
sortie. Les règles à variables et les contraintes d'intégrité ne sont
prises en compte que par clingo.
"""

from __future__ import annotations

import os

from core.infer_close import close_instances, close_subsets
from core.infer_ops import apply_set_ops
from core.infer_pairs import derive_pairs
from core.infer_rules import apply_rules
from core.equivalence import apply_name_equivalence
from core.inconsistencies import detect_equivalences, detect_inconsistencies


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
        "equivalences": detect_equivalences(subsets),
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
    """Clôture ∈ / ⊆ / opérations / relations / règles.

    ``inconsistencies`` liste les contradictions ∈/∉ ou ⊆/⊄ (la clôture est
    quand même calculée : la négation explicite retire l'atome des ensembles
    dérivés). ``equivalences`` liste les cycles ⊆ comme A ≡ B, sans les
    compter comme des incohérences.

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
    else:
        result = _infer_python(
            subsets, instances, set_ops, decls, pairs, rules, negatives
        )
        if var_rules or constraints:
            from core.asp_backend import note_asp_required

            result["inconsistencies"] = note_asp_required(result["inconsistencies"])
    # Les deux moteurs : les noms restent distincts, les faits se recopient.
    return apply_name_equivalence(result)
