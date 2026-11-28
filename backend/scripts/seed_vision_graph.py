#!/usr/bin/env python3
"""Seed taxonomie vision / scène — marge pour ancrer media_uri ↔ objet_N.

Idempotent (MERGE Neo4j / ON CONFLICT PG). Ne touche pas au profil Moïse.
Usage:
  cd sindia/backend && set -a && . ./.env && set +a
  PYTHONPATH=. ../.venv/bin/python -m scripts.seed_vision_graph
"""

from __future__ import annotations

import json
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

# child ⊆ parent — taxonomie large pour borner moondream + priors
SUBSETS: list[tuple[str, str]] = [
    # racines
    ("objet", "chose"),
    ("meuble", "objet"),
    ("vaisselle", "objet"),
    ("electronique", "objet"),
    ("nature", "objet"),
    ("fourniture", "objet"),
    ("vetement", "objet"),
    ("aliment", "chose"),
    ("piece", "lieu"),
    ("support", "meuble"),
    # vaisselle
    ("tasse", "vaisselle"),
    ("verre", "vaisselle"),
    ("mug", "tasse"),
    ("bouteille", "vaisselle"),
    ("assiette", "vaisselle"),
    ("bol", "vaisselle"),
    ("carafe", "vaisselle"),
    ("couvert", "vaisselle"),
    ("fourchette", "couvert"),
    ("couteau", "couvert"),
    ("cuillere", "couvert"),
    # meubles / supports
    ("table", "support"),
    ("bureau", "support"),
    ("chaise", "meuble"),
    ("fauteuil", "meuble"),
    ("canape", "meuble"),
    ("etagere", "meuble"),
    ("armoire", "meuble"),
    ("lit", "meuble"),
    # électronique
    ("ordinateur", "electronique"),
    ("laptop", "ordinateur"),
    ("telephone", "electronique"),
    ("smartphone", "telephone"),
    ("clavier", "electronique"),
    ("ecran", "electronique"),
    ("souris", "electronique"),
    ("casque", "electronique"),
    ("enceinte", "electronique"),
    ("tablette", "electronique"),
    ("chargeur", "electronique"),
    ("webcam", "electronique"),
    # fournitures / bureau
    ("livre", "fourniture"),
    ("cahier", "fourniture"),
    ("stylo", "fourniture"),
    ("crayon", "fourniture"),
    ("carnet", "fourniture"),
    ("lampe", "fourniture"),
    ("agenda", "fourniture"),
    ("dossier", "fourniture"),
    ("postit", "fourniture"),
    # nature / divers
    ("plante", "nature"),
    ("fleur", "nature"),
    ("sac", "objet"),
    ("cle", "objet"),
    ("lunettes", "objet"),
    ("montre", "objet"),
    # pièces
    ("bureau_piece", "piece"),
    ("cuisine", "piece"),
    ("salon", "piece"),
    ("chambre", "piece"),
    ("salle_de_bain", "piece"),
    ("entree", "piece"),
]

# Classes « concrètes » aussi ∈ objet (fermeture utile pour infer)
CLASSES = sorted(
    {
        "tasse",
        "verre",
        "bouteille",
        "assiette",
        "bol",
        "carafe",
        "fourchette",
        "couteau",
        "cuillere",
        "table",
        "bureau",
        "chaise",
        "fauteuil",
        "canape",
        "etagere",
        "armoire",
        "lit",
        "ordinateur",
        "telephone",
        "clavier",
        "ecran",
        "souris",
        "casque",
        "enceinte",
        "tablette",
        "chargeur",
        "webcam",
        "livre",
        "cahier",
        "stylo",
        "crayon",
        "carnet",
        "lampe",
        "agenda",
        "dossier",
        "postit",
        "plante",
        "fleur",
        "sac",
        "cle",
        "lunettes",
        "montre",
    }
)

# Déclarations de relations spatiales / scéniques
DECLS = (
    ("sur", "objet", "support"),
    ("dans", "objet", "objet"),
    ("sous", "objet", "support"),
    ("a_cote", "objet", "objet"),
    ("devant", "objet", "objet"),
    ("derriere", "objet", "objet"),
    ("contient", "piece", "objet"),
    ("pose_sur", "objet", "support"),
    ("typique_de", "objet", "piece"),
)

# (classe, piece) — priors scéniques
TYPIQUE_DE: list[tuple[str, str]] = [
    ("ordinateur", "bureau_piece"),
    ("clavier", "bureau_piece"),
    ("ecran", "bureau_piece"),
    ("souris", "bureau_piece"),
    ("telephone", "bureau_piece"),
    ("tasse", "bureau_piece"),
    ("verre", "bureau_piece"),
    ("livre", "bureau_piece"),
    ("lampe", "bureau_piece"),
    ("stylo", "bureau_piece"),
    ("cahier", "bureau_piece"),
    ("chargeur", "bureau_piece"),
    ("webcam", "bureau_piece"),
    ("tasse", "cuisine"),
    ("verre", "cuisine"),
    ("bouteille", "cuisine"),
    ("assiette", "cuisine"),
    ("bol", "cuisine"),
    ("table", "cuisine"),
    ("plante", "salon"),
    ("canape", "salon"),
    ("livre", "salon"),
    ("ecran", "salon"),
    ("table", "salon"),
    ("chaise", "salon"),
    ("lampe", "chambre"),
    ("lit", "chambre"),
    ("livre", "chambre"),
]

# (objet, support) — typiquement posé sur
SUR: list[tuple[str, str]] = [
    ("tasse", "table"),
    ("tasse", "bureau"),
    ("verre", "table"),
    ("verre", "bureau"),
    ("bouteille", "table"),
    ("livre", "table"),
    ("livre", "bureau"),
    ("ordinateur", "bureau"),
    ("ordinateur", "table"),
    ("clavier", "bureau"),
    ("souris", "bureau"),
    ("telephone", "bureau"),
    ("telephone", "table"),
    ("lampe", "bureau"),
    ("lampe", "table"),
    ("plante", "table"),
    ("assiette", "table"),
    ("bol", "table"),
    ("stylo", "bureau"),
    ("cahier", "bureau"),
    ("ecran", "bureau"),
    ("casque", "bureau"),
    ("chargeur", "bureau"),
]

# Emplacements scène pré-alloués — IDs stables pour rattacher media_uri
N_SLOTS = 40


def _ok(label: str, out: dict) -> None:
    status = "ok" if out.get("ok") else f"ERR {out.get('error')}"
    print(f"  [{status}] {label}")


def seed_taxonomie() -> None:
    print("— taxonomie vision (⊆)")
    for child, parent in SUBSETS:
        _ok(f"{child} ⊆ {parent}", assert_subset(USER, child, parent))
    print("— classes ∈ objet / catégorie")
    for c in CLASSES:
        _ok(f"{c} ∈ objet", assert_instance(USER, c, "objet"))


def seed_relations() -> None:
    print("— déclarations spatiales")
    for name, dom, cod in DECLS:
        _ok(f"{name} ⊆ {dom}×{cod}", assert_relation(USER, name, dom, cod))


def seed_scene_pairs() -> None:
    print("— typique_de / sur")
    for obj, piece in TYPIQUE_DE:
        _ok(f"({obj},{piece}) ∈ typique_de", assert_pair(USER, "typique_de", obj, piece))
    for obj, support in SUR:
        _ok(f"({obj},{support}) ∈ sur", assert_pair(USER, "sur", obj, support))
        _ok(
            f"({obj},{support}) ∈ pose_sur",
            assert_pair(USER, "pose_sur", obj, support),
        )


def seed_slots() -> None:
    """Pré-alloue objet_scene_NN ∈ emplacement_scene (+ ⊆ objet)."""
    print(f"— {N_SLOTS} emplacements scène (slots objet_*)")
    _ok("emplacement_scene ⊆ objet", assert_subset(USER, "emplacement_scene", "objet"))
    for i in range(1, N_SLOTS + 1):
        slot = f"objet_scene_{i:02d}"
        _ok(
            f"{slot} ∈ emplacement_scene",
            assert_instance(USER, slot, "emplacement_scene"),
        )
        # Aussi ∈ objet pour fermetures
        _ok(f"{slot} ∈ objet", assert_instance(USER, slot, "objet"))


def seed_piece_instances() -> None:
    print("— pièces comme instances de lieu")
    for piece in (
        "bureau_piece",
        "cuisine",
        "salon",
        "chambre",
        "salle_de_bain",
        "entree",
    ):
        _ok(f"{piece} ∈ piece", assert_instance(USER, piece, "piece"))
        _ok(f"{piece} ∈ lieu", assert_instance(USER, piece, "lieu"))


def main() -> int:
    print(f"Seed vision graph user={USER}")
    seed_taxonomie()
    seed_relations()
    seed_piece_instances()
    seed_scene_pairs()
    seed_slots()

    from graph.neo4j_store import run

    stats = {
        "subsets_vision": run(
            """
            MATCH (:Symbole {user_id:$u})-[r:SUBSET]->()
            RETURN count(r) AS c
            """,
            u=USER,
        )[0]["c"],
        "pairs_sur": run(
            """
            MATCH (:Symbole {user_id:$u})-[r:PAIR {rel:'sur'}]->()
            RETURN count(r) AS c
            """,
            u=USER,
        )[0]["c"],
        "pairs_typique": run(
            """
            MATCH (:Symbole {user_id:$u})-[r:PAIR {rel:'typique_de'}]->()
            RETURN count(r) AS c
            """,
            u=USER,
        )[0]["c"],
        "slots": run(
            """
            MATCH (e:Symbole {user_id:$u})-[:INSTANCE]->(s:Symbole {nom:'emplacement_scene'})
            RETURN count(e) AS c
            """,
            u=USER,
        )[0]["c"],
        "classes_vaisselle": run(
            """
            MATCH (a:Symbole {user_id:$u})-[:SUBSET]->(b:Symbole {nom:'vaisselle'})
            RETURN collect(a.nom) AS noms
            """,
            u=USER,
        )[0]["noms"],
    }
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
