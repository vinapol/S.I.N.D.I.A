#!/usr/bin/env python3
"""Seed graphe + mémoire — profil d'exemple (impersonnel).

Pour un vrai profil perso : copie vers `seed_profile.local.py` (gitignoré)
ou renseigne DEFAULT_USER_ID / OWNER_* puis adapte les faits.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from core.identity import DEFAULT_USER_ID, OWNER_DISPLAY_NAME
from memory.create_memory import create_memory
from tools.inference_tools import (
    assert_instance,
    assert_pair,
    assert_relation,
    assert_subset,
    assert_tool_trigger,
)

USER = DEFAULT_USER_ID
ME = DEFAULT_USER_ID


def _ok(label: str, out: dict) -> None:
    status = "ok" if out.get("ok") else f"ERR {out.get('error')}"
    print(f"  [{status}] {label}")


def seed_types() -> None:
    print("— subsets / instances types")
    for child, parent in (
        ("developpeur", "humain"),
        ("developpeur_frontend", "developpeur"),
        ("freelance", "humain"),
        ("organisation", "entite"),
        ("projet", "entite"),
        ("competence_tech", "competence"),
    ):
        _ok(f"{child} ⊆ {parent}", assert_subset(USER, child, parent))


def seed_relations() -> None:
    print("— relations")
    for name, left, right in (
        ("travaille_pour", "humain", "organisation"),
        ("maitrise", "humain", "competence"),
        ("construit", "humain", "projet"),
    ):
        _ok(f"{name} ⊆ {left} × {right}", assert_relation(USER, name, left, right))


def seed_pairs() -> None:
    print("— instances + paires")
    _ok(f"{ME} ∈ developpeur", assert_instance(USER, ME, "developpeur"))
    _ok(f"{ME} ∈ freelance", assert_instance(USER, ME, "freelance"))
    _ok("demo_org ∈ organisation", assert_instance(USER, "demo_org", "organisation"))
    _ok("sindia ∈ projet", assert_instance(USER, "sindia", "projet"))
    for sk in ("react", "python", "api_rest"):
        _ok(f"{sk} ∈ competence_tech", assert_instance(USER, sk, "competence_tech"))
        _ok(f"({ME},{sk}) ∈ maitrise", assert_pair(USER, "maitrise", ME, sk))
    _ok(
        f"({ME},demo_org) ∈ travaille_pour",
        assert_pair(USER, "travaille_pour", ME, "demo_org"),
    )
    _ok(f"({ME},sindia) ∈ construit", assert_pair(USER, "construit", ME, "sindia"))


def seed_facts() -> None:
    print("— faits mémoire")
    name = OWNER_DISPLAY_NAME
    facts = [
        f"Identité : {name}. Compte utilisateur Sindia : {USER}.",
        f"{name} est développeur / freelance (profil d'exemple).",
        f"{name} construit Sindia : assistant déterministe local "
        "(parse_guard → tools → graphe → plan_next).",
        "Langue de travail avec Sindia : français.",
    ]
    for text in facts:
        out = create_memory(
            text,
            tags=["profil", "exemple"],
            user_id=USER,
            source="profile:example",
            confiance=0.9,
        )
        _ok(text[:70] + "…", out)


def seed_triggers() -> None:
    print("— tool triggers")
    for cond, tool in (
        ("qui suis-je", "recall_memory"),
        ("mes compétences", "recall_memory"),
        ("mon profil", "recall_memory"),
    ):
        _ok(f"{cond} → {tool}", assert_tool_trigger(USER, cond, tool))


def main() -> int:
    print(f"Seed profil exemple user={USER} symbole={ME}")
    seed_types()
    seed_relations()
    seed_pairs()
    seed_facts()
    seed_triggers()
    from graph.neo4j_store import list_relations

    data = list_relations(USER)["data"]
    mine = [
        p
        for p in (data.get("pairs") or [])
        if p.get("left_el") == ME or p.get("right_el") == ME
    ]
    print(
        json.dumps(
            {"pairs_user": len(mine), "sample": mine[:12]},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
