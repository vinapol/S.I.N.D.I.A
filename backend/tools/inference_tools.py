"""Tools déterministes autour de core.infer."""

from __future__ import annotations

from core.infer import infer_all
from core.infer_symbols import pair_symbol
from core.relations_ops import add_pair, add_relation_decl, add_set_op
from core.relations_store import add_instance, add_subset, get_graph, norm_symbol


def assert_subset(user_id: str, child: str, parent: str) -> dict:
    return add_subset(user_id, child, parent)


def assert_instance(user_id: str, element: str, set_name: str) -> dict:
    return add_instance(user_id, element, set_name)


def assert_set_op(
    user_id: str, result: str, op: str, left: str, right: str
) -> dict:
    """Enregistre result = left op right (∪ ∩ ∖ ×)."""
    return add_set_op(user_id, result, op, left, right)


def assert_relation(
    user_id: str, name: str, domain: str, codomain: str
) -> dict:
    """Enregistre R ⊆ domain × codomain."""
    return add_relation_decl(user_id, name, domain, codomain)


def assert_pair(
    user_id: str, rel_name: str, left_el: str, right_el: str
) -> dict:
    """Enregistre (left_el, right_el) ∈ rel_name."""
    return add_pair(user_id, rel_name, left_el, right_el)


def deduce_membership(user_id: str, element: str, set_name: str) -> dict:
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    try:
        g = get_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    derived = infer_all(
        g["subsets"], g["instances"], g["set_ops"], g["decls"], g["pairs"]
    )
    hit = (element, set_name) in derived["instances"]
    return {
        "ok": True,
        "element": element,
        "set_name": set_name,
        "belongs": hit,
        "derived_sets": sorted(s for x, s in derived["instances"] if x == element),
        "subsets": sorted(derived["subsets"]),
        "given_instances": sorted(g["instances"]),
        "set_ops": sorted(g["set_ops"]),
        "pairs": sorted(derived["pairs"]),
    }


def deduce_pair(
    user_id: str, rel_name: str, left_el: str, right_el: str
) -> dict:
    rel_name, left_el, right_el = map(
        norm_symbol, (rel_name, left_el, right_el)
    )
    try:
        g = get_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    derived = infer_all(
        g["subsets"], g["instances"], g["set_ops"], g["decls"], g["pairs"]
    )
    hit = (rel_name, left_el, right_el) in derived["pairs"]
    as_el = pair_symbol(left_el, right_el)
    in_set = (as_el, rel_name) in derived["instances"]
    return {
        "ok": True,
        "rel_name": rel_name,
        "left_el": left_el,
        "right_el": right_el,
        "belongs": hit or in_set,
        "pairs": sorted(derived["pairs"]),
    }
