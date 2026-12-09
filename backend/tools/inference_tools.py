"""Tools déterministes autour de core.infer."""

from __future__ import annotations

import ast
import operator

from core.infer import infer_all
from core.infer_symbols import pair_symbol
from core.relations_ops import add_pair, add_relation_decl, add_set_op
from core.relations_store import (
    add_instance,
    add_negative,
    add_rule,
    add_subset,
    add_tool_trigger,
    get_graph,
    get_tool_triggers,
    norm_symbol,
)


def assert_subset(user_id: str, child: str, parent: str) -> dict:
    return add_subset(user_id, child, parent)


def assert_instance(
    user_id: str,
    element: str,
    set_name: str,
    *,
    media_uri: str | None = None,
) -> dict:
    """element ∈ set_name. ``media_uri`` attache une source (web, HITL)."""
    return add_instance(user_id, element, set_name, media_uri=media_uri)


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


def assert_rule(
    user_id: str,
    condition: str,
    conclusion: str,
    exception: str = "",
    metrique: str | None = None,
    op: str = ">",
    seuil: float | None = None,
    periodes: int = 1,
    evenement: str | None = None,
    tool_action: str | None = None,
    predire: str | None = None,
    delai_min: int = 5,
) -> dict:
    """Règle si/alors : x ∈ condition ⇒ x ∈ conclusion (sauf x ∈ exception).

    Règle causale (Phase 4) si métrique + seuil + action sont présents :
    déclencheur perceptif (« anomalie sur P ») → créer un fait (evenement),
    lancer un tool (tool_action, file de confirmation si effet sortant) ou
    émettre une prédiction (predire, échéance delai_min minutes plus tard,
    vérifiée sur la métrique à l'échéance — par défaut « redescend sous
    seuil »).
    """
    if metrique and seuil is not None:
        from causality.engine import upsert_regle

        try:
            seuil_f = float(str(seuil).replace(",", "."))
        except ValueError:
            return {"ok": False, "error": f"seuil non numérique : {seuil}"}

        if predire:
            kind, delai_s = "predire", max(1, int(delai_min)) * 60
            verification = {"type": "metrique_inf", "metrique": metrique, "seuil": seuil_f}
        elif evenement:
            kind, delai_s, verification = "evenement", None, None
        elif tool_action:
            kind, delai_s, verification = "tool", None, None
        else:
            return {"ok": False, "error": "action requise : predire, evenement ou tool_action"}

        return upsert_regle(
            user_id=user_id,
            metrique=metrique,
            seuil=seuil_f,
            action_kind=kind,
            op=op if op in {">", "<", ">=", "<=", "=="} else ">",
            periodes=periodes,
            evenement=evenement,
            tool_name=tool_action,
            prediction=predire,
            delai_s=delai_s,
            verification=verification,
        )
    return add_rule(user_id, condition, conclusion, exception or "")


def assert_tool_trigger(user_id: str, condition: str, tool_name: str) -> dict:
    """Déclencheur : « quand on parle de condition, tool_name devient utilisable ».

    Liste fermée locale (``TRIGGERABLE_TOOLS``) — jamais ``ide_*``, ``run_python``,
    web/mail ni MCP. Création humaine (fast_path / UI) ; intent bloqué côté LLM.
    """
    from core.tool_triggers import refuse_non_triggerable_tool

    tool_name = (tool_name or "").strip()
    blocked = refuse_non_triggerable_tool(tool_name)
    if blocked:
        return blocked
    return add_tool_trigger(user_id, condition, tool_name)


def suggest_tools(user_id: str, message: str) -> dict:
    """Selon le graphe et les déclencheurs appris : outils utilisables en plus."""
    from core.tool_triggers import deduce_tools

    try:
        g = get_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    tools = deduce_tools(g, get_tool_triggers(user_id), message)
    return {
        "ok": True,
        "message": message,
        "tools": tools,
        "autorisés_maintenant": tools or "aucun supplémentaire",
    }


def assert_negative(
    user_id: str, kind: str, left_el: str, right_el: str
) -> dict:
    """Négation explicite : « x n'appartient pas à A » (not_instance)

    ou « A n'est pas inclus dans B » (not_subset).
    """
    return add_negative(user_id, kind, left_el, right_el)


def _derived_with_neg(user_id: str) -> dict | dict[str, str]:
    try:
        g = get_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return infer_all(
        g["subsets"], g["instances"], g["set_ops"], g["decls"], g["pairs"],
        g.get("rules"), g.get("negatives"),
    )


def quant_query(user_id: str, mode: str, set_name: str, superset: str = "") -> dict:
    """Quantificateurs sur le monde clos dérivé.

    mode="exists" → y a-t-il au moins un élément dans set_name ?
    mode="forall" → tous les éléments de set_name appartiennent-ils à superset ?
    mode="count"  → combien d'éléments distincts dans set_name ?
    """
    mode = (mode or "").strip().casefold()
    set_name, superset = norm_symbol(set_name), norm_symbol(superset)
    if mode not in {"exists", "forall", "count"}:
        return {"ok": False, "error": "mode ∈ {exists, forall, count} requis"}
    if mode == "forall" and not superset:
        return {"ok": False, "error": "forall exige superset (le contenant)"}

    derived = _derived_with_neg(user_id)
    if not isinstance(derived, dict) or not derived.get("instances"):
        return derived if isinstance(derived, dict) else {"ok": False}
    members = sorted({x for (x, s) in derived["instances"] if s == set_name})
    out = {
        "ok": True,
        "mode": mode,
        "set_name": set_name,
        "members": members,
        "world": "clos : impossible de prouver ≠ « faux », c'est « non dérivable »",
    }
    if mode == "count":
        out["count"] = len(members)
    elif mode == "exists":
        out["exists"] = bool(members)
        out["examples"] = members[:5]
    else:  # forall
        missing = [x for x in members if (x, superset) not in derived["instances"]]
        out["superset"] = superset
        out["forall"] = bool(members) and not missing
        out["counterexamples"] = missing[:5]
    return out


_ARITH_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_ARITH_MAX = 10 ** 18


def _arith_eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _arith_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        val = _arith_eval(node.operand)
        return val if isinstance(node.op, ast.UAdd) else -val
    if isinstance(node, ast.BinOp) and type(node.op) in _ARITH_OPS:
        left, right = _arith_eval(node.left), _arith_eval(node.right)
        if isinstance(node.op, ast.Pow):
            if abs(right) > 256 or abs(left) > 10 ** 12:
                raise ValueError("puissance trop grande")
        result = _ARITH_OPS[type(node.op)](left, right)
        if isinstance(result, complex) or abs(result) > _ARITH_MAX:
            raise ValueError("résultat hors limites")
        return result
    raise ValueError(f"expression non permise : {ast.dump(node)[:60]}")


def compute_arith(expression: str) -> dict:
    """Évalue une expression arithmétique en toute sécurité (AST, pas eval)."""
    expression = (expression or "").strip().strip("?")
    if not expression or len(expression) > 200:
        return {"ok": False, "error": "expression vide ou trop longue (max 200)"}
    try:
        tree = ast.parse(expression, mode="eval")
        result = _arith_eval(tree)
    except ZeroDivisionError:
        return {"ok": False, "expression": expression, "error": "division par zéro"}
    except (ValueError, SyntaxError, TypeError) as e:
        return {"ok": False, "expression": expression, "error": str(e)}
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    out = {"ok": True, "expression": expression, "result": result}
    if isinstance(result, int):
        out["result"] = result
    else:
        out["result"] = round(result, 10)
        out["result_exact"] = result
    return out


def deduce_membership(user_id: str, element: str, set_name: str) -> dict:
    element, set_name = norm_symbol(element), norm_symbol(set_name)
    try:
        g = get_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    derived = infer_all(
        g["subsets"], g["instances"], g["set_ops"], g["decls"], g["pairs"],
        g.get("rules"), g.get("negatives"),
    )
    # « les X sont des Y ? » : X peut être un ENSEMBLE (inclusion) et pas un
    # élément — la clôture des subsets répond alors à la question.
    sub_hit = element != set_name and (element, set_name) in derived["subsets"]
    hit = sub_hit or (element, set_name) in derived["instances"]
    negated = ((element, set_name) in derived.get("neg_instances", set())) or (
        (element, set_name) in derived.get("neg_subsets", set())
    )
    base = infer_all(
        g["subsets"], g["instances"], g["set_ops"], g["decls"], g["pairs"],
        None, g.get("negatives"),
    )
    base_hit = sub_hit or (element, set_name) in base["instances"]
    blocked_by_exception: list[tuple[str, str, str]] = []
    for cond, concl, exc in g.get("rules") or set():
        if not exc or concl != set_name:
            continue
        if (element, cond) in base["instances"] and (element, exc) in base["instances"]:
            blocked_by_exception.append((cond, concl, exc))
    proof: dict = {}
    if hit and not negated:
        try:
            from causality.graph_causal import explain_membership

            proof = explain_membership(user_id, element, set_name)
        except Exception:
            proof = {}
    return {
        "ok": True,
        "element": element,
        "set_name": set_name,
        "belongs": hit,
        "negated": negated,
        "via_rules": bool(hit) and not base_hit,
        "via_equivalence": bool(
            (derived.get("equiv_relations") or [])
            and hit
            and not base_hit
        ),
        "blocked_by_exception": blocked_by_exception,
        "applications": derived.get("applications") or [],
        "equiv_relations": derived.get("equiv_relations") or [],
        "proof": proof,
        "derived_sets": sorted(s for x, s in derived["instances"] if x == element),
        "subsets": sorted(derived["subsets"]),
        "given_instances": sorted(g["instances"]),
        "set_ops": sorted(g["set_ops"]),
        "rules": sorted(g.get("rules") or set()),
        "pairs": sorted(derived["pairs"]),
        "inconsistencies": list(derived.get("inconsistencies") or []),
        "equivalences": list(derived.get("equivalences") or []),
    }


def derive_graph(user_id: str, cap: int = 15, new_only: bool = True) -> dict:
    """Grâce aux règles du moteur : tout ce qui est dérivable du graphe stocké.

    new_only=True  → listes restreintes aux déductions ABSENTES des assertions
                     (utile après une assertion : « ce que ça implique de neuf »).
    new_only=False → ajoute aussi les listes complètes "instances"/"subsets"/"pairs"
                     (graphe dérivé, utile pour injecter la connaissance en contexte).
    """
    try:
        g = get_graph(user_id)
        derived = infer_all(
            g["subsets"], g["instances"], g["set_ops"], g["decls"], g["pairs"],
            g.get("rules"), g.get("negatives"),
        )
    except Exception as e:
        return {"ok": False, "error": str(e)}

    out = {
        "ok": True,
        "new_subsets": sorted(derived["subsets"] - g["subsets"])[:cap],
        "new_instances": sorted(derived["instances"] - g["instances"])[:cap],
        "new_pairs": sorted(derived["pairs"] - g["pairs"])[:cap],
        "inconsistencies": list(derived.get("inconsistencies") or []),
        "equivalences": list(derived.get("equivalences") or []),
        "counts": {
            "subsets": len(derived["subsets"]),
            "instances": len(derived["instances"]),
            "pairs": len(derived["pairs"]),
            "inconsistencies": len(derived.get("inconsistencies") or []),
            "equivalences": len(derived.get("equivalences") or []),
        },
    }
    if not new_only:
        out["subsets"] = sorted(derived["subsets"])[:cap]
        out["instances"] = sorted(derived["instances"])[:cap]
        out["pairs"] = sorted(derived["pairs"])[:cap]
        out["negatives"] = sorted(g.get("negatives") or set())[:cap]
    return out


def common_sets(user_id: str, left_el: str, right_el: str) -> dict:
    """Ensembles communs à deux éléments (intersection des ∈ dérivés).

    `specific` = ancêtres communs les plus spécifiques (aucun autre commun
    n'est ⊆ d'eux) — réponse à « premier ensemble commun en remontant ».
    """
    left_el, right_el = norm_symbol(left_el), norm_symbol(right_el)
    if not left_el or not right_el:
        return {"ok": False, "error": "left_el et right_el requis"}
    if left_el == right_el:
        return {
            "ok": True,
            "left_el": left_el,
            "right_el": right_el,
            "common": [],
            "specific": [],
            "left_sets": [],
            "right_sets": [],
            "count": 0,
            "same_element": True,
        }
    try:
        g = get_graph(user_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    derived = infer_all(
        g["subsets"],
        g["instances"],
        g["set_ops"],
        g["decls"],
        g["pairs"],
        g.get("rules"),
        g.get("negatives"),
    )
    left_sets = {s for x, s in derived["instances"] if x == left_el}
    right_sets = {s for x, s in derived["instances"] if x == right_el}
    # Si l'un est un ensemble contenant l'autre, l'inclure comme « commun »
    if (right_el, left_el) in derived["instances"] or (
        right_el,
        left_el,
    ) in derived["subsets"]:
        left_sets = left_sets | {left_el}
    if (left_el, right_el) in derived["instances"] or (
        left_el,
        right_el,
    ) in derived["subsets"]:
        right_sets = right_sets | {right_el}

    common = left_sets & right_sets
    subsets = derived["subsets"]
    specific = sorted(
        c
        for c in common
        if not any((d, c) in subsets for d in common if d != c)
    )
    pairs = sorted(
        (rel, a, b)
        for rel, a, b in derived["pairs"]
        if {a, b} == {left_el, right_el}
    )
    return {
        "ok": True,
        "left_el": left_el,
        "right_el": right_el,
        "common": sorted(common),
        "specific": specific,
        "left_sets": sorted(left_sets),
        "right_sets": sorted(right_sets),
        "pairs": pairs,
        "count": len(common),
        "same_element": False,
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
        g["subsets"], g["instances"], g["set_ops"], g["decls"], g["pairs"],
        g.get("rules"), g.get("negatives"),
    )
    hit = (rel_name, left_el, right_el) in derived["pairs"]
    as_el = pair_symbol(left_el, right_el)
    in_set = (as_el, rel_name) in derived["instances"]
    negated = (as_el, rel_name) in derived.get("neg_instances", set())
    return {
        "ok": True,
        "rel_name": rel_name,
        "left_el": left_el,
        "right_el": right_el,
        "belongs": hit or in_set,
        "negated": negated,
        "pairs": sorted(derived["pairs"]),
        "inconsistencies": list(derived.get("inconsistencies") or []),
        "equivalences": list(derived.get("equivalences") or []),
    }
