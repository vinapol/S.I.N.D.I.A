"""Portfolio Moïse : projets découpés en thèmes + compétences, maillés au graphe.

Tout est dans le graphe métier (user ``moise``), pas une partition isolée.
Les thèmes / compétences / domaines sont des nœuds partagés : un thème
relie projets, compétences et secteurs — pas seulement le nœud ``moise``.

Relations :
  moise -[:construit]-> projet
  projet -[:porte_sur]-> theme
  projet -[:utilise]-> competence
  projet -[:appartient_a]-> organisation (si connu)
  theme -[:releve_de]-> domaine|secteur
  competence -[:sert_a]-> theme
  moise -[:maitrise]-> competence (renforcé si besoin)
"""

from __future__ import annotations

import re
from typing import Any

from core.identity import DEFAULT_USER_ID
from core.relations_store import norm_symbol

ME = "moise"
DEFAULT_OWNER = "moise"

# ── Thèmes = vocabulaire d'offres freelance (secteurs / métiers) ────────────
# IDs déjà « norm_symbol-safe » (éviter pluriels FR qui mangent le -s).
# Tous sont seedés dans le graphe ; seuls ceux des projets sont reliés via porte_sur.

THEMES: dict[str, dict[str, Any]] = {
    # —— Secteurs classiques des annonces ——
    "finance": {"label": "Finance", "domaines": ["domaine_business"]},
    "banque": {"label": "Banque", "domaines": ["domaine_business"]},
    "assurance": {"label": "Assurance", "domaines": ["domaine_business"]},
    "fintech": {"label": "Fintech", "domaines": ["domaine_business", "domaine_logiciel"]},
    "sante": {"label": "Santé", "domaines": ["domaine_sante"]},
    "medtech": {"label": "Medtech", "domaines": ["domaine_sante", "domaine_logiciel"]},
    "pharmacie": {"label": "Pharmacie", "domaines": ["domaine_sante"]},
    "aeronautique": {"label": "Aéronautique", "domaines": ["domaine_industrie"]},
    "aerospatial": {"label": "Aérospatial", "domaines": ["domaine_industrie"]},
    "defense": {"label": "Défense", "domaines": ["domaine_industrie"]},
    "automobile": {"label": "Automobile", "domaines": ["domaine_industrie"]},
    "logistique": {"label": "Transport / logistique", "domaines": ["domaine_industrie"]},
    "energie": {"label": "Énergie", "domaines": ["domaine_industrie"]},
    "environnement": {"label": "Environnement", "domaines": ["domaine_industrie"]},
    "collectivite": {"label": "Collectivités", "domaines": ["domaine_public"]},
    "service_public": {"label": "Service public", "domaines": ["domaine_public"]},
    "education": {"label": "Éducation", "domaines": ["domaine_public"]},
    "retail": {"label": "Retail / distribution", "domaines": ["domaine_business"]},
    "e_commerce": {"label": "E-commerce", "domaines": ["domaine_web", "domaine_business"]},
    "luxe": {"label": "Luxe", "domaines": ["domaine_business"]},
    "media": {"label": "Médias", "domaines": ["domaine_culture"]},
    "culture": {"label": "Culture", "domaines": ["domaine_culture"]},
    "tourisme": {"label": "Tourisme", "domaines": ["domaine_business"]},
    "immobilier": {"label": "Immobilier", "domaines": ["domaine_business"]},
    "btp": {"label": "BTP / construction", "domaines": ["domaine_industrie"]},
    "agroalimentaire": {"label": "Agroalimentaire", "domaines": ["domaine_industrie"]},
    "telecom": {"label": "Télécom", "domaines": ["domaine_logiciel"]},
    "cybersecurite": {"label": "Cybersécurité", "domaines": ["domaine_logiciel"]},
    "industrie": {"label": "Industrie", "domaines": ["domaine_industrie"]},
    "saas_b2b": {"label": "SaaS B2B", "domaines": ["domaine_logiciel", "domaine_business"]},
    "startup": {"label": "Startup", "domaines": ["domaine_business"]},
    "pme": {"label": "PME", "domaines": ["domaine_business"]},
    "rh": {"label": "RH", "domaines": ["domaine_business"]},
    "formation_pro": {"label": "Formation professionnelle", "domaines": ["domaine_public"]},
    "juridique": {"label": "Juridique / legaltech", "domaines": ["domaine_business"]},
    "paleontologie": {"label": "Paléontologie", "domaines": ["domaine_recherche"]},
    "recherche_scientifique": {
        "label": "Recherche scientifique",
        "domaines": ["domaine_recherche"],
    },
    "jeux_video": {"label": "Jeux vidéo", "domaines": ["domaine_culture", "domaine_logiciel"]},
    "outre_mer": {"label": "Outre-mer", "domaines": ["domaine_public", "domaine_culture"]},
    # —— Thèmes transverses fréquents dans les briefs ——
    "intelligence_artificielle": {
        "label": "Intelligence artificielle",
        "domaines": ["domaine_logiciel"],
    },
    "automatisation": {"label": "Automatisation", "domaines": ["domaine_logiciel"]},
    "systeme_information": {
        "label": "Système d'information",
        "domaines": ["domaine_logiciel"],
    },
    "data": {"label": "Data", "domaines": ["domaine_logiciel"]},
    "site_vitrine": {"label": "Site vitrine / WordPress", "domaines": ["domaine_web"]},
    "application_web": {"label": "Application web", "domaines": ["domaine_web"]},
    "mobile_app": {"label": "Application mobile", "domaines": ["domaine_web"]},
    "product_management": {
        "label": "Product / gestion de projet",
        "domaines": ["domaine_business"],
    },
    "marketing_digital": {
        "label": "Marketing digital",
        "domaines": ["domaine_business"],
    },
    "freelance": {"label": "Freelance / indépendant", "domaines": ["domaine_business"]},
    "iot": {"label": "IoT / objets connectés", "domaines": ["domaine_industrie", "domaine_logiciel"]},
    "cloud_souverain": {
        "label": "Cloud souverain",
        "domaines": ["domaine_logiciel"],
    },
    "paiement": {"label": "Paiement / PSP", "domaines": ["domaine_business", "domaine_logiciel"]},
    "devops": {"label": "DevOps / SRE", "domaines": ["domaine_logiciel"]},
    "management_tech": {
        "label": "Management technique",
        "domaines": ["domaine_business"],
    },
}

# Alias langage offre → thème canonique (après norm_symbol)
THEME_ALIASES: dict[str, str] = {
    "fintech": "fintech",
    "finance": "finance",
    "bancaire": "banque",
    "bank": "banque",
    "banking": "banque",
    "insurtech": "assurance",
    "health": "sante",
    "healthcare": "sante",
    "medical": "sante",
    "medtech": "medtech",
    "hds": "medtech",
    "sante": "sante",
    "pharma": "pharmacie",
    "iot": "iot",
    "telemetrie": "iot",
    "flotte": "iot",
    "paiement": "paiement",
    "payment": "paiement",
    "psp": "paiement",
    "scaleway": "cloud_souverain",
    "cloud": "cloud_souverain",
    "devops": "devops",
    "kubernetes": "devops",
    "terraform": "devops",
    "aero": "aeronautique",
    "aerospace": "aerospatial",
    "aviation": "aeronautique",
    "spatial": "aerospatial",
    "space": "aerospatial",
    "defense": "defense",
    "defence": "defense",
    "auto": "automobile",
    "automotive": "automobile",
    "supply_chain": "logistique",
    "logistique": "logistique",
    "green": "environnement",
    "dechet": "environnement",
    "waste": "environnement",
    "mairie": "collectivite",
    "commune": "collectivite",
    "public": "service_public",
    "edtech": "education",
    "ecommerce": "e_commerce",
    "e_commerce": "e_commerce",
    "shopify": "e_commerce",
    "wordpress": "site_vitrine",
    "vitrine": "site_vitrine",
    "si": "systeme_information",
    "erp": "systeme_information",
    "crm": "systeme_information",
    "ia": "intelligence_artificielle",
    "ai": "intelligence_artificielle",
    "llm": "intelligence_artificielle",
    "ml": "intelligence_artificielle",
    "machine_learning": "intelligence_artificielle",
    "rpa": "automatisation",
    "nocode": "automatisation",
    "no_code": "automatisation",
    "cyber": "cybersecurite",
    "securite": "cybersecurite",
    "saas": "saas_b2b",
    "saa": "saas_b2b",  # norm_symbol('saas') → saa
    "b2b": "saas_b2b",
    "startup": "startup",
    "pme": "pme",
    "pmi": "pme",
    "legaltech": "juridique",
    "legal": "juridique",
    "fossile": "paleontologie",
    "archeologie": "paleontologie",
    "recherche": "recherche_scientifique",
    "science": "recherche_scientifique",
    "gaming": "jeux_video",
    "game": "jeux_video",
    "reunion": "outre_mer",
    "creole": "outre_mer",
    "dom_tom": "outre_mer",
}

DOMAINES = {
    "domaine_logiciel": "Logiciel / digital",
    "domaine_web": "Web",
    "domaine_business": "Business",
    "domaine_industrie": "Industrie / énergie",
    "domaine_public": "Public / éducation",
    "domaine_sante": "Santé",
    "domaine_culture": "Culture / médias",
    "domaine_recherche": "Recherche / sciences",
}

# Compétences → thèmes d'offre qu'elles aident à adresser
SKILL_TO_THEMES: dict[str, list[str]] = {
    "python": [
        "intelligence_artificielle",
        "automatisation",
        "data",
        "saas_b2b",
        "finance",
        "aerospatial",
        "recherche_scientifique",
        "paleontologie",
    ],
    "typescript": ["application_web", "saas_b2b", "startup", "fintech"],
    "react": [
        "application_web",
        "saas_b2b",
        "e_commerce",
        "fintech",
        "finance",
        "pme",
        "aeronautique",
        "sante",
    ],
    "nodejs": ["application_web", "saas_b2b", "startup", "fintech", "finance"],
    "html_css": ["site_vitrine", "e_commerce", "marketing_digital"],
    "apis_rest": [
        "systeme_information",
        "saas_b2b",
        "automatisation",
        "fintech",
        "finance",
        "aeronautique",
        "defense",
        "sante",
    ],
    "git": ["saas_b2b", "startup"],
    "neo4j": ["intelligence_artificielle", "data", "saas_b2b", "recherche_scientifique"],
    "ollama": ["intelligence_artificielle"],
    "llm": ["intelligence_artificielle", "automatisation", "finance", "juridique"],
    "agents_ia": ["intelligence_artificielle", "automatisation", "saas_b2b"],
    "prompt_engineering": ["intelligence_artificielle"],
    "chatgpt": ["intelligence_artificielle", "automatisation"],
    "make": ["automatisation", "pme", "saas_b2b"],
    "n8n": ["automatisation", "pme"],
    "airtable": ["automatisation", "pme", "product_management", "recherche_scientifique"],
    "zapier": ["automatisation", "pme"],
    "notion": ["product_management", "pme"],
    "no_code": ["automatisation", "pme"],
    "low_code": ["automatisation", "systeme_information"],
    "gestion_de_projet": [
        "product_management",
        "systeme_information",
        "pme",
        "saas_b2b",
        "aeronautique",
        "industrie",
    ],
    "agile_scrum": ["product_management", "saas_b2b"],
    "cadrage_backlog": ["product_management", "startup"],
    "commercial": ["saas_b2b", "freelance", "pme"],
    "marketing": ["marketing_digital", "e_commerce", "freelance"],
    "social_media": ["marketing_digital", "media"],
    "linkedin": ["marketing_digital", "freelance"],
    "content_creation": ["marketing_digital", "media", "culture", "paleontologie"],
}

# Projets → thèmes d'offre matchables (+ stack en compétences)
PROJECTS: list[dict[str, Any]] = [
    {
        "id": "sindia",
        "sets": ["projet", "assistant"],
        "org": "techer_digital",
        "themes": [
            "intelligence_artificielle",
            "automatisation",
            "saas_b2b",
            "startup",
            "data",
            "application_web",
        ],
        "skills": [
            "python",
            "typescript",
            "react",
            "neo4j",
            "ollama",
            "llm",
            "agents_ia",
            "apis_rest",
            "git",
        ],
        "blurb": "Assistant déterministe local : parse → tools → graphe → plan_next",
    },
    {
        "id": "zot_si",
        "sets": ["projet", "marque"],
        "org": "techer_digital",
        "themes": [
            "systeme_information",
            "pme",
            "saas_b2b",
            "product_management",
            "application_web",
        ],
        "skills": ["react", "apis_rest", "gestion_de_projet", "typescript", "nodejs"],
        "blurb": "vDSI / Cockpit SI pour PME",
    },
    {
        "id": "wasto",
        "sets": ["projet", "marque"],
        "org": "techer_digital",
        "themes": [
            "environnement",
            "collectivite",
            "service_public",
            "application_web",
            "systeme_information",
        ],
        "skills": ["react", "apis_rest", "nodejs", "gestion_de_projet"],
        "blurb": "Gestion des déchets pour collectivités",
    },
    {
        "id": "zot_web",
        "sets": ["projet", "marque"],
        "org": "techer_digital",
        "themes": ["site_vitrine", "pme", "marketing_digital", "e_commerce"],
        "skills": ["html_css", "apis_rest", "content_creation"],
        "blurb": "Sites WordPress / vitrines",
    },
    {
        "id": "mi_koz",
        "sets": ["projet", "marque"],
        "org": "techer_digital",
        "themes": ["culture", "education", "outre_mer", "application_web"],
        "skills": ["react", "html_css", "content_creation"],
        "blurb": "Produit autour du créole réunionnais",
    },
    {
        "id": "jst6",
        "sets": ["projet", "marque"],
        "org": "techer_digital",
        "themes": ["startup", "saas_b2b", "application_web", "product_management"],
        "skills": ["typescript", "react", "nodejs", "git", "cadrage_backlog"],
        "blurb": "Rôle founding engineer / early product",
    },
    {
        "id": "site_offre",
        "sets": ["projet"],
        "org": None,
        "themes": ["freelance", "marketing_digital", "site_vitrine"],
        "skills": ["html_css", "marketing", "linkedin", "commercial", "content_creation"],
        "url": "https://vinapol.github.io/site-offre/",
        "blurb": "Site offre / positionnement freelance",
    },
]

def _uid(user_id: str | None) -> str:
    return (user_id or DEFAULT_OWNER or DEFAULT_USER_ID).strip() or DEFAULT_OWNER


def seed_portfolio_graph(
    user_id: str | None = None,
    *,
    person: str = ME,
) -> dict[str, Any]:
    """Écrit taxonomie + projets + thèmes + compétences croisées."""
    from tools.inference_tools import (
        assert_instance,
        assert_pair,
        assert_relation,
        assert_subset,
    )

    uid = _uid(user_id)
    person = norm_symbol(person or ME)
    errors: list[str] = []
    n = {"subsets": 0, "decls": 0, "instances": 0, "pairs": 0}

    persona_seed: dict[str, Any] = {}
    try:
        from world.persona_graph import seed_persona_graph

        persona_seed = seed_persona_graph(uid)
    except Exception as exc:
        persona_seed = {"ok": False, "error": str(exc)}

    def _sub(a: str, b: str) -> None:
        r = assert_subset(uid, a, b)
        if r.get("ok"):
            n["subsets"] += 1
        else:
            errors.append(f"subset {a}⊆{b}: {r.get('error')}")

    def _decl(rel: str, dom: str, cod: str) -> None:
        r = assert_relation(uid, rel, dom, cod)
        if r.get("ok"):
            n["decls"] += 1
        else:
            errors.append(f"decl {rel}: {r.get('error')}")

    def _inst(el: str, st: str) -> None:
        r = assert_instance(uid, norm_symbol(el), norm_symbol(st))
        if r.get("ok"):
            n["instances"] += 1
        else:
            errors.append(f"inst {el}∈{st}: {r.get('error')}")

    def _pair(rel: str, a: str, b: str) -> None:
        r = assert_pair(uid, norm_symbol(rel), norm_symbol(a), norm_symbol(b))
        if r.get("ok"):
            n["pairs"] += 1
        else:
            errors.append(f"pair {rel}({a},{b}): {r.get('error')}")

    # Taxonomie partagée
    for child, parent in (
        ("competence", "entite"),
        ("projet", "entite"),
        ("organisation", "entite"),
        ("marque", "entite"),
        ("theme", "entite"),
        ("domaine", "entite"),
        ("secteur", "entite"),
        ("assistant", "outil"),
        ("outil", "entite"),
        ("competence_tech", "competence"),
        ("competence_ia", "competence"),
        ("competence_no_code", "competence"),
        ("competence_business", "competence"),
        ("langage", "competence"),
    ):
        _sub(child, parent)

    for rel, dom, cod in (
        ("construit", "humain", "projet"),
        ("porte_sur", "projet", "theme"),
        ("utilise", "projet", "competence"),
        ("utilise", "humain", "competence"),
        ("maitrise", "humain", "competence"),
        ("sert_a", "competence", "theme"),
        ("releve_de", "theme", "domaine"),
        ("appartient_a", "projet", "organisation"),
        ("marque_de", "marque", "organisation"),
        ("alias_de", "theme", "theme"),
    ):
        _decl(rel, dom, cod)

    # Domaines (nœuds globaux)
    for did, _label in DOMAINES.items():
        _inst(did, "domaine")

    # Tous les thèmes d'offre (même non reliés à un projet encore)
    for tid, meta in THEMES.items():
        _inst(tid, "theme")
        for d in meta.get("domaines") or []:
            _pair("releve_de", tid, d)

    # Alias offre → thème canonique (nœuds + arêtes)
    for alias, canon in THEME_ALIASES.items():
        a, c = norm_symbol(alias), norm_symbol(canon)
        if a == c or c not in {norm_symbol(t) for t in THEMES}:
            continue
        _inst(a, "theme")
        _pair("alias_de", a, c)

    # Compétences → thèmes (maillage global)
    for skill, themes in SKILL_TO_THEMES.items():
        sk = norm_symbol(skill)
        # classer grossièrement
        if sk in {
            "python",
            "typescript",
            "react",
            "nodejs",
            "html_css",
            "apis_rest",
            "git",
            "neo4j",
        }:
            _inst(sk, "competence_tech")
            if sk in {"python", "typescript"}:
                _inst(sk, "langage")
        elif sk in {
            "llm",
            "agents_ia",
            "prompt_engineering",
            "chatgpt",
            "ollama",
            "automatisation",
        }:
            _inst(sk, "competence_ia")
        elif sk in {"make", "n8n", "airtable", "zapier", "notion", "no_code", "low_code"}:
            _inst(sk, "competence_no_code")
        else:
            _inst(sk, "competence_business")
        for th in themes:
            if th in THEMES:
                _pair("sert_a", sk, th)

    # Projets
    for proj in PROJECTS:
        pid = norm_symbol(proj["id"])
        for st in proj.get("sets") or ["projet"]:
            _inst(pid, st)
        _pair("construit", person, pid)
        org = proj.get("org")
        if org:
            _inst(org, "organisation")
            _pair("appartient_a", pid, org)
        for th in proj.get("themes") or []:
            if th in THEMES:
                _pair("porte_sur", pid, th)
        for sk in proj.get("skills") or []:
            _pair("utilise", pid, sk)
            _pair("maitrise", person, sk)
            _pair("utilise", person, sk)

    # Personne
    _inst(person, "humain")
    _inst(person, "freelance")
    _inst(person, "developpeur")

    return {
        "ok": len(errors) == 0,
        "user_id": uid,
        "person": person,
        "counts": n,
        "n_projects": len(PROJECTS),
        "n_themes": len(THEMES),
        "n_domaines": len(DOMAINES),
        "n_aliases": len(THEME_ALIASES),
        "errors": errors[:25],
        "error_count": len(errors),
        "persona_seed": persona_seed,
    }


def _canonicalize_theme(raw: str) -> str:
    """Normalise un libellé d'offre vers un id de thème (alias avant pluriel)."""
    from core.relations_store import sans_accents

    t0 = sans_accents(raw or "").strip().casefold()
    t0 = t0.replace(" ", "_").replace("-", "_")
    if not t0:
        return ""
    # Alias sur forme brute (évite saas→saa)
    if t0 in THEME_ALIASES:
        return norm_symbol(THEME_ALIASES[t0])
    t = norm_symbol(t0)
    if t in THEME_ALIASES:
        return norm_symbol(THEME_ALIASES[t])
    theme_norms = {norm_symbol(k): norm_symbol(k) for k in THEMES}
    if t0 in theme_norms:
        return theme_norms[t0]
    if t in theme_norms:
        return theme_norms[t]
    return t


def themes_from_text(text: str) -> list[str]:
    """Détecte les thèmes d'offre présents dans un texte libre (annonce, brief)."""
    from core.relations_store import sans_accents

    blob = sans_accents(text or "").casefold()
    found: list[str] = []
    seen: set[str] = set()
    # Alias + ids canoniques, plus longs d'abord (cloud_souverain avant cloud)
    keys = sorted(
        set(THEME_ALIASES) | set(THEMES),
        key=lambda k: (-len(k), k),
    )
    for key in keys:
        pattern = key.replace("_", r"[\s_\-]*")
        if not re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", blob):
            continue
        canon = _canonicalize_theme(key)
        if canon and canon not in seen:
            seen.add(canon)
            found.append(canon)
    return found


def match_offer_to_projects(
    skills: list[str],
    themes: list[str],
    *,
    limit: int = 5,
    owner: str | None = None,
) -> dict[str, Any]:
    """Score déterministe offre → projets (thèmes = secteurs d'annonce).

    Points : thème direct projet×offre (3) + compétence directe (1)
    + pont compétence→thème d'offre via SKILL_TO_THEMES (1) pour
    secteurs sans projet dédié (finance, aéro…).
    """
    try:
        from world.portfolio_jst6 import register_catalog

        register_catalog()
    except Exception:
        pass
    want_skills = {norm_symbol(s) for s in skills if s}
    want_themes = {_canonicalize_theme(t) for t in themes if t}
    want_themes.discard("")
    owner_n = norm_symbol(owner) if owner else None
    ranked: list[dict[str, Any]] = []
    for proj in PROJECTS:
        if owner_n and norm_symbol(str(proj.get("owner") or ME)) != owner_n:
            continue
        p_skills = {norm_symbol(s) for s in (proj.get("skills") or [])}
        p_themes = {norm_symbol(t) for t in (proj.get("themes") or [])}
        inter_s = want_skills & p_skills
        inter_t = want_themes & p_themes
        # Compétences du projet (ou demandées) qui servent un thème d'offre
        bridge: set[str] = set()
        for sk in p_skills | inter_s:
            for th in SKILL_TO_THEMES.get(sk, []):
                cth = norm_symbol(th)
                if cth in want_themes and cth not in inter_t:
                    bridge.add(cth)
        score = 3 * len(inter_t) + len(inter_s) + len(bridge)
        if score <= 0:
            continue
        ranked.append(
            {
                "project": proj["id"],
                "score": score,
                "matched_themes": sorted(inter_t),
                "matched_skills": sorted(inter_s),
                "bridged_themes": sorted(bridge),
                "blurb": proj.get("blurb"),
                "url": proj.get("url"),
                "owner": proj.get("owner") or ME,
            }
        )
    ranked.sort(key=lambda x: (-x["score"], x["project"]))
    return {
        "ok": True,
        "query_skills": sorted(want_skills),
        "query_themes": sorted(want_themes),
        "owner": owner_n,
        "matches": ranked[: max(1, min(limit, 10))],
    }


def portfolio_catalog() -> dict[str, Any]:
    try:
        from world.portfolio_jst6 import register_catalog

        register_catalog()
    except Exception:
        pass
    return {
        "ok": True,
        "person": ME,
        "projects": [
            {
                "id": p["id"],
                "themes": p.get("themes"),
                "skills": p.get("skills"),
                "org": p.get("org"),
                "blurb": p.get("blurb"),
            }
            for p in PROJECTS
        ],
        "themes": [
            {"id": k, **{kk: vv for kk, vv in v.items() if kk != "label"}, "label": v.get("label")}
            for k, v in THEMES.items()
        ],
        "domaines": list(DOMAINES),
        "aliases": dict(THEME_ALIASES),
    }
