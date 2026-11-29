#!/usr/bin/env python3
"""Seed graphe + mémoire — ontologie générique (démo publique).

Si `seed_profile.local.py` est présent (gitignoré), il est exécuté à la place.
Sinon : taxonomie minimale + faits techniques SINDIA, sans profil perso.
"""

from __future__ import annotations

import json
import runpy
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_LOCAL = _HERE / "seed_profile.local.py"
_BACKEND = _HERE.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from core.identity import DEFAULT_USER_ID
from memory.create_memory import create_memory
from tools.inference_tools import (
    assert_instance,
    assert_pair,
    assert_relation,
    assert_subset,
    assert_tool_trigger,
)

USER = DEFAULT_USER_ID


def _ok(label: str, out: dict) -> None:
    status = "ok" if out.get("ok") else f"ERR {out.get('error')}"
    print(f"  [{status}] {label}")


def seed_taxonomy() -> None:
    print("— taxonomie")
    for child, parent in (
        ("humain", "entite"),
        ("organisation", "entite"),
        ("projet", "entite"),
        ("outil", "entite"),
        ("competence", "entite"),
        ("langage", "competence"),
        ("assistant", "outil"),
    ):
        _ok(f"{child} ⊆ {parent}", assert_subset(USER, child, parent))


def seed_relations() -> None:
    print("— signatures de relations")
    for name, left, right in (
        ("utilise", "humain", "outil"),
        ("maitrise", "humain", "competence"),
        ("appartient_a", "projet", "organisation"),
        ("construit_avec", "projet", "outil"),
    ):
        _ok(f"{name} ⊆ {left} × {right}", assert_relation(USER, name, left, right))


def seed_demo() -> None:
    print("— instances démo")
    _ok("sindia ∈ assistant", assert_instance(USER, "sindia", "assistant"))
    _ok("sindia ∈ projet", assert_instance(USER, "sindia", "projet"))
    _ok("demo_org ∈ organisation", assert_instance(USER, "demo_org", "organisation"))
    for lang in ("python", "typescript", "sql"):
        _ok(f"{lang} ∈ langage", assert_instance(USER, lang, "langage"))
    _ok(
        "(sindia, demo_org) ∈ appartient_a",
        assert_pair(USER, "appartient_a", "sindia", "demo_org"),
    )
    _ok(
        "(sindia, python) ∈ construit_avec",
        assert_pair(USER, "construit_avec", "sindia", "python"),
    )


def seed_facts() -> None:
    print("— faits mémoire (produit)")
    facts = [
        "SINDIA est un assistant déterministe local : Input → Déterminisme → Tools → Mémoire.",
        "Le déterminisme utilise des ensembles et des relations (∈, ⊆, paires), pas du matching texte.",
        "La mémoire stocke des faits structurés (Postgres) et un graphe de relations (Neo4j).",
        "Langue d'interface par défaut : français.",
    ]
    for text in facts:
        out = create_memory(
            text,
            tags=["sindia", "demo"],
            user_id=USER,
            source="seed:graph",
            confiance=0.95,
        )
        _ok(text[:70] + "…", out)


def seed_triggers() -> None:
    print("— tool triggers")
    for cond, tool in (
        ("comment tu fonctionnes", "recall_memory"),
        ("qu est ce que sindia", "recall_memory"),
        ("architecture sindia", "recall_memory"),
    ):
        _ok(f"{cond} → {tool}", assert_tool_trigger(USER, cond, tool))


def seed_generic() -> int:
    print(f"Seed graphe générique user={USER}")
    seed_taxonomy()
    seed_relations()
    seed_demo()
    seed_facts()
    seed_triggers()
    from graph.neo4j_store import list_relations

    data = list_relations(USER)["data"]
    print(
        json.dumps(
            {
                "subsets": len(data.get("subsets") or []),
                "instances": len(data.get("instances") or []),
                "pairs": len(data.get("pairs") or []),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> int:
    if _LOCAL.is_file():
        print(f"→ {_LOCAL.name} (local)")
        runpy.run_path(str(_LOCAL), run_name="__main__")
        return 0
    return seed_generic()


if __name__ == "__main__":
    raise SystemExit(main())
