#!/usr/bin/env python3
"""Densifie le graphe avec ≥5 entités déductibles (leads B2B / clients).

Cible plan puissance Phase 3 : common_sets sur entités réelles.
Idempotent via MERGE-like assert_*.
"""

from __future__ import annotations

import sys
from pathlib import Path
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from tools.inference_tools import (
    assert_instance,
    assert_pair,
    assert_relation,
    assert_subset,
)

USER = DEFAULT_USER_ID


def _ok(label: str, out: dict) -> None:
    status = "ok" if out.get("ok") else f"ERR {out.get('error')}"
    print(f"  [{status}] {label}")


def seed() -> None:
    print("— taxonomie leads / clients")
    for child, parent in (
        ("lead", "entite"),
        ("client", "entite"),
        ("lead_chaud", "lead"),
        ("lead_b2b", "lead"),
        ("client_b2b", "client"),
        ("prestation_dev", "prestation"),
        ("prestation", "offre"),
    ):
        _ok(f"{child} ⊆ {parent}", assert_subset(USER, child, parent))

    print("— 5+ entités déductibles")
    entities = [
        ("acme_sas", "lead_chaud"),
        ("acme_sas", "lead_b2b"),
        ("dupont_sarl", "lead_b2b"),
        ("dupont_sarl", "lead_chaud"),
        ("beta_tech", "lead_chaud"),
        ("beta_tech", "lead_b2b"),
        ("gamma_studio", "client_b2b"),
        ("gamma_studio", "client"),
        ("helix_io", "lead_b2b"),
        ("demo_org", "organisation"),
    ]
    for el, st in entities:
        _ok(f"{el} ∈ {st}", assert_instance(USER, el, st))

    print("— relations")
    _ok(
        "travaille_avec ⊆ humain × organisation",
        assert_relation(USER, "travaille_avec", "humain", "organisation"),
    )
    _ok(
        "prospecte ⊆ humain × lead",
        assert_relation(USER, "prospecte", "humain", "lead"),
    )
    for lead in ("acme_sas", "dupont_sarl", "beta_tech", "helix_io"):
        _ok(
            f"({DEFAULT_USER_ID}, {lead}) ∈ prospecte",
            assert_pair(USER, "prospecte", DEFAULT_USER_ID, lead),
        )
    _ok(
        f"({DEFAULT_USER_ID}, gamma_studio) ∈ travaille_avec",
        assert_pair(USER, "travaille_avec", DEFAULT_USER_ID, "gamma_studio"),
    )
    _ok(
        "interesse_par ⊆ lead × offre",
        assert_relation(USER, "interesse_par", "lead", "offre"),
    )
    _ok(
        "(acme_sas, prestation_dev) ∈ interesse_par",
        assert_pair(USER, "interesse_par", "acme_sas", "prestation_dev"),
    )
    print("done — common_sets(acme_sas, dupont_sarl) devrait voir lead_chaud ∩ lead_b2b")


if __name__ == "__main__":
    seed()
