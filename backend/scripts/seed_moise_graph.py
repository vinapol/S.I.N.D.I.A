#!/usr/bin/env python3
"""Seed graphe + mémoire profil Moïse (réutilisable par Sindia).

Source : profil Texer « Techer Moïse » + faits déjà connus (Paris, frontend).
Idempotent : MERGE Neo4j / create_memory peut dupliquer le texte — on tagge
source `profile:moise` pour tracer.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from memory.create_memory import create_memory
from tools.inference_tools import (
    assert_instance,
    assert_pair,
    assert_relation,
    assert_subset,
    assert_tool_trigger,
)

USER = "moise"
ME = "moise"


def _ok(label: str, out: dict) -> None:
    status = "ok" if out.get("ok") else f"ERR {out.get('error')}"
    print(f"  [{status}] {label}")


def seed_types() -> None:
    print("— subsets / instances types")
    for child, parent in (
        ("developpeur", "humain"),
        ("developpeur_frontend", "developpeur"),
        ("developpeur_fullstack", "developpeur"),
        ("project_manager", "humain"),
        ("founder_assistant", "humain"),
        ("freelance", "humain"),
        ("organisation", "entite"),
        ("marque", "entite"),
        ("projet", "entite"),
        ("competence_tech", "competence"),
        ("competence_no_code", "competence"),
        ("competence_ia", "competence"),
        ("competence_business", "competence"),
    ):
        _ok(f"{child} ⊆ {parent}", assert_subset(USER, child, parent))

    for el, st in (
        (ME, "humain"),
        (ME, "developpeur"),
        (ME, "developpeur_frontend"),
        (ME, "developpeur_fullstack"),
        (ME, "project_manager"),
        (ME, "founder_assistant"),
        (ME, "freelance"),
        ("techer_digital", "organisation"),
        ("zot_si", "marque"),
        ("zot_si", "organisation"),
        ("wasto", "marque"),
        ("zot_web", "marque"),
        ("mi_koz", "marque"),
        ("jst6", "marque"),
        ("sindia", "projet"),
        ("paris", "ville"),
        ("france", "pays"),
        ("francais", "langue"),
        ("creole_reunionnais", "langue"),
    ):
        _ok(f"{el} ∈ {st}", assert_instance(USER, el, st))


def seed_relations() -> None:
    print("— déclarations de relations")
    decls = (
        ("travaille_pour", "humain", "organisation"),
        ("habite", "humain", "ville"),
        ("parle", "humain", "langue"),
        ("maitrise", "humain", "competence"),
        ("construit", "humain", "projet"),
        ("role_chez", "humain", "organisation"),
        ("marque_de", "marque", "organisation"),
        ("intervient_pour", "humain", "organisation"),
        ("utilise", "humain", "competence"),
        ("tjm_eur", "humain", "nombre"),
    )
    for name, dom, cod in decls:
        _ok(f"{name} ⊆ {dom}×{cod}", assert_relation(USER, name, dom, cod))


def seed_pairs() -> None:
    print("— paires profil")
    pairs = [
        ("travaille_pour", ME, "techer_digital"),
        ("intervient_pour", ME, "techer_digital"),
        ("habite", ME, "paris"),
        ("parle", ME, "francais"),
        ("construit", ME, "sindia"),
        ("role_chez", ME, "techer_digital"),
        ("marque_de", "zot_si", "techer_digital"),
        ("marque_de", "wasto", "techer_digital"),
        ("marque_de", "zot_web", "techer_digital"),
        ("marque_de", "mi_koz", "techer_digital"),
        ("marque_de", "jst6", "techer_digital"),
        ("tjm_eur", ME, "200"),
        ("utilise", "sindia", "python"),
        ("utilise", "sindia", "neo4j"),
        ("utilise", "sindia", "ollama"),
    ]
    skills_tech = [
        "react",
        "nodejs",
        "html_css",
        "apis_rest",
        "python",
        "typescript",
        "git",
    ]
    skills_nocode = ["make", "n8n", "airtable", "zapier", "notion", "no_code", "low_code"]
    skills_ia = [
        "prompt_engineering",
        "llm",
        "agents_ia",
        "chatgpt",
        "automatisation",
    ]
    skills_biz = [
        "gestion_de_projet",
        "agile_scrum",
        "cadrage_backlog",
        "commercial",
        "marketing",
        "social_media",
        "linkedin",
        "content_creation",
    ]
    for sk in skills_tech:
        _ok(f"{sk} ∈ competence_tech", assert_instance(USER, sk, "competence_tech"))
        pairs.append(("maitrise", ME, sk))
        pairs.append(("utilise", ME, sk))
    for sk in skills_nocode:
        _ok(f"{sk} ∈ competence_no_code", assert_instance(USER, sk, "competence_no_code"))
        pairs.append(("maitrise", ME, sk))
    for sk in skills_ia:
        _ok(f"{sk} ∈ competence_ia", assert_instance(USER, sk, "competence_ia"))
        pairs.append(("maitrise", ME, sk))
    for sk in skills_biz:
        _ok(
            f"{sk} ∈ competence_business",
            assert_instance(USER, sk, "competence_business"),
        )
        pairs.append(("maitrise", ME, sk))

    for rel, a, b in pairs:
        _ok(f"({a},{b}) ∈ {rel}", assert_pair(USER, rel, a, b))


def seed_facts() -> None:
    print("— faits mémoire")
    facts = [
        "Identité : Techer Moïse (2e prénom Arhel). On l'appelle Moïse. Compte utilisateur Sindia : moise.",
        "Moïse est Fullstack Freelance / développeur frontend à Paris, TJM 200 €.",
        "Moïse intervient exclusivement pour Techer Digital (pas de mission externe hors Techer).",
        "Chez Techer Digital, Moïse est Project Manager (cadrage, backlog, planning, reporting, coordination stakeholders).",
        "Chez Techer Digital, Moïse est aussi Founder Assistant : commercial, marketing et social media (LinkedIn, contenus).",
        "Chez Techer Digital, Moïse développe et intègre du web (HTML/CSS, React, Node.js, APIs REST) et des automatisations IA / no-code.",
        "Diplômes Moïse : Titre Professionnel Développeur Web (2026) ; en alternance Titre Professionnel Gestion de projet IA / No-Code (visée 2027).",
        "Soft skills Moïse : organisation, communication stakeholders, coordination, écoute besoin, rigueur delivery, autonomie, sens commercial, polyvalence.",
        "Marques / produits autour de Techer Digital : zot-si (vDSI/CockpIT PME), Wast'O (déchets collectivités), ZOT Web (WordPress), Mi Koz (créole), jst6 (Founding Engineer).",
        "Moïse construit Sindia : assistant déterministe local (parse_guard → tools → graphe Neo4j → plan_next), chat qwen2.5:3b, coder 7b XOR.",
        "Contact Moïse : techermoisearhel@gmail.com ; fuseau Europe/Paris ; Slack Techer U09U5Q0QD4G.",
        "Langue de travail avec Sindia : français. Préférence workflow : coder directement, itérer, pas de jargon inutile.",
    ]
    for text in facts:
        out = create_memory(
            text,
            tags=["profil", "moise"],
            user_id=USER,
            source="profile:moise",
            confiance=0.95,
        )
        _ok(text[:70] + "…", out)


def seed_triggers() -> None:
    print("— tool triggers")
    for cond, tool in (
        ("profil moise", "recall_memory"),
        ("qui suis-je", "recall_memory"),
        ("mes compétences", "recall_memory"),
        ("techer digital", "recall_memory"),
        ("mon tjm", "recall_memory"),
        ("zot-si", "recall_memory"),
        ("wast'o", "recall_memory"),
    ):
        _ok(f"{cond} → {tool}", assert_tool_trigger(USER, cond, tool))


def main() -> int:
    print(f"Seed profil graphe user={USER} symbole={ME}")
    seed_types()
    seed_relations()
    seed_pairs()
    seed_facts()
    seed_triggers()
    # vérif rapide
    from graph.neo4j_store import list_relations

    data = list_relations(USER)["data"]
    mine = [
        p
        for p in (data.get("pairs") or [])
        if p.get("left_el") == ME or p.get("right_el") == ME
    ]
    print(json.dumps({"pairs_moise": len(mine), "sample": mine[:12]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
