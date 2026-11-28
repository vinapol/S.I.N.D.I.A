#!/usr/bin/env python3
"""Seed graphe facturation FR + e-invoicing (réforme 2026/2027).

Couvre : taxonomie document, mentions obligatoires, TVA, parties, lignes,
formats Factur-X/UBL/CII, PDP / Chorus Pro, parcours photo→facture.

Idempotent. Usage :
  cd sindia/backend && set -a && . ./.env && set +a
  PYTHONPATH=. ../.venv/bin/python -m scripts.seed_facture_graph
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from memory.create_memory import create_memory
from tools.inference_tools import (
    assert_instance,
    assert_pair,
    assert_relation,
    assert_subset,
)

USER = DEFAULT_USER_ID
ME = DEFAULT_USER_ID
ORG = "demo_org"

SUBSETS: list[tuple[str, str]] = [
    # documents
    ("document_commercial", "document"),
    ("facture", "document_commercial"),
    ("facture_electronique", "facture"),
    ("avoir", "document_commercial"),
    ("devis", "document_commercial"),
    ("bon_de_commande", "document_commercial"),
    ("avoir_electronique", "avoir"),
    # parties
    ("partie_facture", "entite"),
    ("emetteur_facture", "partie_facture"),
    ("destinataire_facture", "partie_facture"),
    ("client_b2b", "destinataire_facture"),
    ("client_b2c", "destinataire_facture"),
    ("client_b2g", "destinataire_facture"),
    # lignes / montants
    ("ligne_facture", "element_document"),
    ("element_document", "chose"),
    ("montant", "valeur"),
    ("montant_ht", "montant"),
    ("montant_tva", "montant"),
    ("montant_ttc", "montant"),
    ("prix_unitaire_ht", "montant"),
    ("taux_tva", "valeur"),
    # TVA
    ("regime_tva", "concept_fiscal"),
    ("concept_fiscal", "concept"),
    ("tva_normale", "taux_tva"),
    ("tva_intermediaire", "taux_tva"),
    ("tva_reduite", "taux_tva"),
    ("tva_super_reduite", "taux_tva"),
    ("tva_exoneree", "regime_tva"),
    ("franchise_base_tva", "regime_tva"),
    ("tva_sur_debits", "regime_tva"),
    ("tva_sur_encaissements", "regime_tva"),
    # catégories d'opération (mention e-invoicing)
    ("categorie_operation", "concept_fiscal"),
    ("livraison_biens", "categorie_operation"),
    ("prestation_services", "categorie_operation"),
    ("operation_mixte", "categorie_operation"),
    # mentions
    ("mention_facture", "concept_juridique"),
    ("concept_juridique", "concept"),
    ("mention_obligatoire", "mention_facture"),
    ("mention_e_invoicing", "mention_obligatoire"),
    ("mention_paiement", "mention_facture"),
    # formats & plateformes
    ("format_facture", "standard_technique"),
    ("standard_technique", "concept"),
    ("factur_x", "format_facture"),
    ("ubl", "format_facture"),
    ("cii", "format_facture"),
    ("pdf_a3", "format_facture"),
    ("plateforme_facturation", "systeme"),
    ("systeme", "entite"),
    ("plateforme_agreee", "plateforme_facturation"),
    ("pdp", "plateforme_agreee"),
    ("chorus_pro", "plateforme_facturation"),
    ("annuaire_facturation", "systeme"),
    # cycle de vie
    ("statut_facture", "etat"),
    ("etat", "concept"),
    ("brouillon", "statut_facture"),
    ("emise", "statut_facture"),
    ("envoyee", "statut_facture"),
    ("recue", "statut_facture"),
    ("payee", "statut_facture"),
    ("en_retard", "statut_facture"),
    ("annulee", "statut_facture"),
    # prestation facturable (lien vision / codeur)
    ("prestation_facturable", "service"),
    ("service", "chose"),
    ("mission_freelance", "prestation_facturable"),
    ("dev_web", "prestation_facturable"),
    ("gestion_projet", "prestation_facturable"),
    ("jour_homme", "unite_facturation"),
    ("unite_facturation", "unite"),
]

# Mentions obligatoires (CGI / Code commerce + réforme)
MENTIONS = [
    "date_emission",
    "numero_facture",
    "date_vente_ou_prestation",
    "identite_vendeur",
    "siren_vendeur",
    "adresse_vendeur",
    "forme_juridique_vendeur",
    "capital_social_vendeur",
    "identite_acheteur",
    "siren_acheteur",
    "adresse_acheteur",
    "adresse_facturation",
    "adresse_livraison",
    "numero_tva_vendeur",
    "numero_tva_acheteur",
    "designation_produit_ou_prestation",
    "quantite",
    "prix_unitaire_ht",
    "taux_tva_ligne",
    "total_ht",
    "total_tva",
    "total_ttc",
    "reduction_prix",
    "date_echeance_paiement",
    "conditions_escompte",
    "penalites_retard",
    "indemnite_forfaitaire_40e",
    "numero_bon_commande",
    # e-invoicing (émission GE/ETI 2026, PME 2027)
    "siren_client_e_invoice",
    "categorie_operation_e_invoice",
    "option_tva_debits",
    "adresse_livraison_si_differente",
]

DECLS = (
    ("emet", "emetteur_facture", "facture"),
    ("facture_pour", "facture", "destinataire_facture"),
    ("contient_ligne", "facture", "ligne_facture"),
    ("ligne_designe", "ligne_facture", "prestation_facturable"),
    ("applique_taux", "ligne_facture", "taux_tva"),
    ("montant_de", "facture", "montant"),
    ("mentionne", "facture", "mention_facture"),
    ("utilise_format", "facture_electronique", "format_facture"),
    ("transmise_via", "facture_electronique", "plateforme_facturation"),
    ("a_statut", "facture", "statut_facture"),
    ("paye_par", "facture", "destinataire_facture"),
    ("facturable_en", "prestation_facturable", "unite_facturation"),
    ("tjm_de", "humain", "montant"),
    ("siren_de", "partie_facture", "identifiant"),
    ("siret_de", "partie_facture", "identifiant"),
    ("tva_intracom_de", "partie_facture", "identifiant"),
)

# Paires concrètes profil démo (génération)
PAIRS = [
    ("travaille_pour", ME, ORG),
    ("tjm_de", ME, "200"),
    ("facturable_en", "dev_web", "jour_homme"),
    ("facturable_en", "gestion_projet", "jour_homme"),
    ("facturable_en", "mission_freelance", "jour_homme"),
]

INSTANCES = [
    (ME, "humain"),
    (ME, "emetteur_facture"),
    (ORG, "organisation"),
    (ORG, "emetteur_facture"),
    ("facture_type_prestation", "facture"),
    ("facture_type_prestation", "prestation_services"),
    ("taux_20", "tva_normale"),
    ("taux_10", "tva_intermediaire"),
    ("taux_5_5", "tva_reduite"),
    ("taux_2_1", "tva_super_reduite"),
    ("factur_x", "format_facture"),
    ("ubl", "format_facture"),
    ("cii", "format_facture"),
    ("chorus_pro", "plateforme_facturation"),
    ("pdp", "plateforme_agreee"),
    ("dev_web", "prestation_facturable"),
    ("gestion_projet", "prestation_facturable"),
    ("mission_freelance", "prestation_facturable"),
    ("jour_homme", "unite_facturation"),
]

FACTS = [
    (
        "Réforme facturation électronique FR : réception obligatoire pour toutes les "
        "entreprises assujetties TVA au 1er septembre 2026. Émission : GE/ETI au "
        "1er septembre 2026 ; PME et micro-entreprises au 1er septembre 2027.",
        ["facture", "e_invoicing", "calendrier"],
    ),
    (
        "Facture électronique B2B : émission/transmission/réception via plateforme "
        "agréée (PDP) ou solution raccordée. Formats socle : Factur-X, UBL, CII. "
        "B2G : Chorus Pro reste la plateforme de référence du secteur public.",
        ["facture", "e_invoicing", "pdp", "chorus_pro"],
    ),
    (
        "Mentions e-invoicing ajoutées : SIREN client ; catégorie d'opération "
        "(biens / services / mixte) ; option TVA sur les débits le cas échéant ; "
        "adresse de livraison si différente de l'adresse de facturation.",
        ["facture", "e_invoicing", "mentions"],
    ),
    (
        "Mentions paiement B2B : date d'échéance ; escompte (ou « néant ») ; "
        "pénalités de retard ; indemnité forfaitaire 40 € pour frais de recouvrement.",
        ["facture", "mentions", "paiement"],
    ),
    (
        "Profil démo facturation : prestations de services (dev web, gestion de "
        "projet, missions freelance) en jours-homme, TJM configurable via env "
        "(MOISE_TJM / SLACK_CODEUR_TJM). Catégorie : prestation_services.",
        ["facture", "profil", DEFAULT_USER_ID, "exemple"],
    ),
    (
        "Parcours Sindia facture : photo/PDF → observation ou read_pdf_invoice → "
        "symboles (emetteur, destinataire, lignes, TVA, totaux) → candidates HITL → "
        "assert graphe → génération document (Factur-X / PDF).",
        ["facture", "vision", "sindia", "pipeline"],
    ),
]


def _ok(label: str, out: dict) -> None:
    status = "ok" if out.get("ok") else f"ERR {out.get('error')}"
    print(f"  [{status}] {label}")


def seed() -> dict:
    print("— taxonomie facture")
    for c, p in SUBSETS:
        _ok(f"{c} ⊆ {p}", assert_subset(USER, c, p))

    print("— mentions ∈ mention_obligatoire / e_invoicing")
    e_inv = {
        "siren_client_e_invoice",
        "categorie_operation_e_invoice",
        "option_tva_debits",
        "adresse_livraison_si_differente",
    }
    for m in MENTIONS:
        parent = "mention_e_invoicing" if m in e_inv else "mention_obligatoire"
        _ok(f"{m} ∈ {parent}", assert_instance(USER, m, parent))
        _ok(f"{m} ∈ mention_facture", assert_instance(USER, m, "mention_facture"))

    print("— déclarations de relations")
    for name, dom, cod in DECLS:
        _ok(f"{name} ⊆ {dom}×{cod}", assert_relation(USER, name, dom, cod))

    print("— instances")
    for el, st in INSTANCES:
        _ok(f"{el} ∈ {st}", assert_instance(USER, el, st))

    print("— paires")
    for rel, a, b in PAIRS:
        _ok(f"({a},{b}) ∈ {rel}", assert_pair(USER, rel, a, b))

    # Chaque mention est requise_par facture_type_prestation (checklist)
    print("— checklist mentions → facture_type_prestation")
    for m in MENTIONS:
        if m.startswith("adresse_livraison"):
            continue  # conditionnelle
        _ok(
            f"(facture_type_prestation,{m}) ∈ mentionne",
            assert_pair(USER, "mentionne", "facture_type_prestation", m),
        )

    _ok(
        "(facture_type_prestation,prestation_services) ∈ categorie",
        assert_pair(USER, "categorie", "facture_type_prestation", "prestation_services"),
    )
    _ok(
        "(facture_type_prestation,factur_x) ∈ utilise_format",
        assert_pair(USER, "utilise_format", "facture_type_prestation", "factur_x"),
    )

    print("— faits mémoire")
    for text, tags in FACTS:
        out = create_memory(
            text,
            tags=tags,
            user_id=USER,
            source="seed:facture",
            confiance=0.95,
        )
        _ok(text[:64] + "…", out)

    from graph.neo4j_store import run

    stats = {
        "mentions": run(
            """
            MATCH (:Symbole {user_id:$u})-[:INSTANCE]->(m:Symbole {nom:'mention_obligatoire'})
            RETURN count(*) AS c
            """,
            u=USER,
        )[0]["c"],
        "subsets_facture": run(
            """
            MATCH (a:Symbole {user_id:$u})-[:SUBSET]->(b)
            WHERE a.nom CONTAINS 'facture' OR b.nom CONTAINS 'facture'
               OR a.nom CONTAINS 'mention' OR b.nom = 'format_facture'
            RETURN count(*) AS c
            """,
            u=USER,
        )[0]["c"],
        "checklist_pairs": run(
            """
            MATCH (:Symbole {user_id:$u, nom:'facture_type_prestation'})
                  -[r:PAIR {rel:'mentionne'}]->()
            RETURN count(r) AS c
            """,
            u=USER,
        )[0]["c"],
    }
    return stats


def main() -> int:
    print(f"Seed facturation user={USER}")
    stats = seed()
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
