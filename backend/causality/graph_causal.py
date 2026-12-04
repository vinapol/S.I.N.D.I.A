"""Causalité symbolique — règles d'ensemble, applications, équivalences.

Complète le journal capteur (métriques) par des chaînes dérivées du graphe
de relations. Déterministe, sans LLM.
"""

from __future__ import annotations

import os
from typing import Any

from core.identity import DEFAULT_USER_ID
from core.infer import infer_all
from core.infer_apps import causal_steps_via_apps, list_applications
from core.relations_graph import get_full_graph
from core.relations_store import norm_symbol

DEFAULT_USER = os.getenv("CONSOLIDATION_USER_ID", DEFAULT_USER_ID)


def _load_inferred(user_id: str) -> tuple[dict, dict]:
    g = get_full_graph(user_id)
    inferred = infer_all(
        g.get("subsets") or set(),
        g.get("instances") or set(),
        g.get("set_ops") or set(),
        g.get("decls") or set(),
        g.get("pairs") or set(),
        g.get("rules"),
        g.get("negatives"),
    )
    return g, inferred


def explain_membership(
    user_id: str,
    element: str,
    set_name: str,
) -> dict[str, Any]:
    """Preuve : pourquoi ``element ∈ set_name`` ?

    Sources possibles :
      - assertion directe
      - inclusion A ⊆ B
      - règle d'ensemble (x ∈ A ⇒ x ∈ B)
      - équivalence a ≡ b
    """
    el = norm_symbol(element)
    st = norm_symbol(set_name)
    if not el or not st:
        return {"ok": False, "error": "element et set_name requis"}

    _g, inf = _load_inferred(user_id)
    steps: list[dict[str, Any]] = []

    if (el, st) not in inf["instances"]:
        return {
            "ok": True,
            "holds": False,
            "element": el,
            "set_name": st,
            "steps": [],
            "reply": f"Je ne peux pas déduire {el} ∈ {st}.",
        }

    # Direct
    raw_inst = _g.get("instances") or set()
    if (el, st) in raw_inst:
        steps.append({"kind": "assert", "detail": f"{el} ∈ {st} (assertion)"})

    # Via ⊆
    for a, b in inf.get("subsets") or set():
        if b == st and (el, a) in inf["instances"]:
            steps.append(
                {
                    "kind": "subset",
                    "detail": f"{el} ∈ {a} et {a} ⊆ {st} ⇒ {el} ∈ {st}",
                }
            )

    # Via règle d'ensemble
    for cond, concl, exc in _g.get("rules") or set():
        if concl != st:
            continue
        if (el, cond) in inf["instances"]:
            if exc and (el, exc) in inf["instances"]:
                continue
            steps.append(
                {
                    "kind": "rule",
                    "detail": (
                        f"règle {cond}→{st}"
                        + (f" sauf {exc}" if exc else "")
                        + f" et {el} ∈ {cond}"
                    ),
                }
            )

    # Via équivalence
    for rel, a, b in inf.get("equiv_pairs") or set():
        if a == el and (b, st) in (_g.get("instances") or set()):
            steps.append(
                {
                    "kind": "equivalence",
                    "detail": f"{el} ≡[{rel}] {b} et {b} ∈ {st}",
                }
            )
        if b == el and (a, st) in (_g.get("instances") or set()):
            steps.append(
                {
                    "kind": "equivalence",
                    "detail": f"{el} ≡[{rel}] {a} et {a} ∈ {st}",
                }
            )

    if not steps:
        steps.append(
            {
                "kind": "derived",
                "detail": f"{el} ∈ {st} (dérivé par fermeture du graphe)",
            }
        )

    reply = f"Oui — {el} ∈ {st}.\n" + "\n".join(f"— {s['detail']}" for s in steps)
    return {
        "ok": True,
        "holds": True,
        "element": el,
        "set_name": st,
        "steps": steps,
        "reply": reply,
    }


def explain_application(
    user_id: str,
    rel: str,
    arg: str,
) -> dict[str, Any]:
    """Évalue / explique R(arg) si R est une application."""
    r = norm_symbol(rel)
    a = norm_symbol(arg)
    _g, inf = _load_inferred(user_id)
    apps = inf.get("applications") or list_applications(
        inf.get("pairs") or set(),
        _g.get("decls") or set(),
    )
    app_rels = {x["rel"] for x in apps if x.get("functional")}
    if r not in app_rels:
        return {
            "ok": True,
            "holds": False,
            "reply": f"{r!r} n'est pas une application fonctionnelle connue.",
        }

    hits = [b for rel_n, x, b in (inf.get("pairs") or set()) if rel_n == r and x == a]
    if not hits:
        return {
            "ok": True,
            "holds": False,
            "rel": r,
            "arg": a,
            "reply": f"{r}({a}) non défini.",
        }
    image = hits[0]
    chain = causal_steps_via_apps(inf.get("pairs") or set(), apps, a, max_depth=3)
    steps = [{"kind": "application", "detail": f"{r}({a}) = {image}"}]
    for c in chain[:5]:
        if c.get("from") == a:
            steps.append(
                {
                    "kind": "chain",
                    "detail": f"{c['from']} —[{c['rel']}]→ {c['to']}",
                }
            )
    return {
        "ok": True,
        "holds": True,
        "rel": r,
        "arg": a,
        "image": image,
        "steps": steps,
        "reply": "\n".join(s["detail"] for s in steps),
    }


def seed_causal_taxonomy(user_id: str | None = None) -> dict[str, Any]:
    """Taxonomie : application / equivalence ⊆ relation ⊆ concept_systeme."""
    from core.relations_store import add_instance, add_subset

    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    errors: list[str] = []
    n = 0
    for child, parent in (
        ("relation", "concept_systeme"),
        ("application", "relation"),
        ("equivalence", "relation"),
        ("intent", "concept_systeme"),
        ("outil", "concept_systeme"),
    ):
        r = add_subset(uid, child, parent)
        if r.get("ok"):
            n += 1
        else:
            errors.append(str(r.get("error")))

    # route_vers est une application (routage intent→outil)
    for el, st in (
        ("route_vers", "application"),
        ("route_ver", "application"),
        ("egal", "equivalence"),
        ("equiv", "equivalence"),
    ):
        r = add_instance(uid, el, st)
        if r.get("ok"):
            n += 1
        else:
            errors.append(str(r.get("error")))

    return {"ok": len(errors) == 0, "written": n, "errors": errors[:10], "user_id": uid}


def graph_causal_journal(user_id: str | None = None) -> dict[str, Any]:
    """Résumé causal du graphe : règles, applications, équivalences."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    try:
        g, inf = _load_inferred(uid)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "user_id": uid}

    rules = sorted(g.get("rules") or set())
    apps = inf.get("applications") or []
    equivs = inf.get("equiv_relations") or []

    lines = ["Causalité graphe (ensembles / applications / équivalences) :"]
    lines.append(f"— {len(rules)} règle(s) d'ensemble (x ∈ A ⇒ x ∈ B)")
    for cond, concl, exc in rules[:8]:
        extra = f" sauf {exc}" if exc else ""
        lines.append(f"  · {cond} → {concl}{extra}")
    lines.append(f"— {len(apps)} application(s) fonctionnelle(s)")
    for a in apps[:8]:
        mark = "★" if a.get("marked") else ""
        lines.append(f"  · {a['rel']}{mark} (n={a.get('size', 0)})")
    lines.append(f"— {len(equivs)} relation(s) d'équivalence : {', '.join(equivs) or '—'}")

    # Exemple chaîne via route_vers (intent→outil) si présent
    route_apps = [a for a in apps if a["rel"] in {"route_ver", "route_vers"}]
    if route_apps:
        sample = (route_apps[0].get("sample") or [])[:3]
        if sample:
            lines.append("— Routage intent→outil (application route_vers) :")
            for src, dst in sample:
                lines.append(f"  · {src} ↦ {dst}")

    return {
        "ok": True,
        "user_id": uid,
        "rules": [
            {"condition": c, "conclusion": k, "exception": e} for c, k, e in rules
        ],
        "applications": apps,
        "equivalences": equivs,
        "reply": "\n".join(lines),
        "n_instances": len(inf.get("instances") or []),
        "n_pairs": len(inf.get("pairs") or []),
    }


def merge_causal_journals(
    sensor_journal: dict[str, Any],
    user_id: str | None = None,
) -> dict[str, Any]:
    """Fusionne journal capteur + journal graphe pour ``journal_causal``."""
    graph = graph_causal_journal(user_id)
    out = dict(sensor_journal or {})
    out["graph_causal"] = graph
    # Enrichir reply
    sensor_reply = str(out.get("reply") or "")
    graph_reply = str(graph.get("reply") or "")
    if graph.get("ok") and graph_reply:
        if sensor_reply:
            out["reply"] = sensor_reply.rstrip() + "\n\n" + graph_reply
        else:
            out["reply"] = graph_reply
    return out
