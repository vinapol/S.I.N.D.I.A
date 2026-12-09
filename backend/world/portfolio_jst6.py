"""Jean-Sébastien Techer (JST6) — projets du portfolio public.

Sources :
  https://www.jst6.fr/portfolio/
  https://www.jst6.fr/publications/cas-d-usage/

Même modèle que Moïse : personne → projets → thèmes d'offre + compétences,
maillés au graphe métier (techer_digital, jst6, thèmes partagés).
"""

from __future__ import annotations

from typing import Any

from core.relations_store import norm_symbol
from world.portfolio_graph import THEMES, seed_portfolio_graph

JS = "jean_sebastien_techer"
SOURCE_URL = "https://www.jst6.fr/portfolio/"
CASES_URL = "https://www.jst6.fr/publications/cas-d-usage/"

# Compétences listées sur le portfolio (+ stacks cas d'usage)
JS_SKILLS: list[tuple[str, str]] = [
    ("react", "competence_tech"),
    ("react_native", "competence_tech"),
    ("next_js", "competence_tech"),
    ("vuejs", "competence_tech"),
    ("node_js", "competence_tech"),
    ("nest_js", "competence_tech"),
    ("typescript", "competence_tech"),
    ("golang", "competence_tech"),
    ("python", "competence_tech"),
    ("symfony", "competence_tech"),
    ("postgresql", "competence_tech"),
    ("prisma", "competence_tech"),
    ("mongodb", "competence_tech"),
    ("dynamodb", "competence_tech"),
    ("redis", "competence_tech"),
    ("docker", "competence_tech"),
    ("terraform", "competence_tech"),
    ("ansible", "competence_tech"),
    ("k8s", "competence_tech"),
    ("gcp", "competence_tech"),
    ("aws", "competence_tech"),
    ("scaleway", "competence_tech"),
    ("mcp", "competence_ia"),
    ("agents_ia", "competence_ia"),
    ("llm", "competence_ia"),
    ("vlm", "competence_ia"),
    ("gestion_de_projet", "competence_business"),
    ("agile_scrum", "competence_business"),
    ("management_equipe", "competence_business"),
]

JS_PROJECTS: list[dict[str, Any]] = [
    # —— Portfolio / parcours (phares) ——
    {
        "id": "parallel_hds_rpa",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "medtech",
            "sante",
            "intelligence_artificielle",
            "automatisation",
            "saas_b2b",
        ],
        "skills": [
            "agents_ia",
            "vlm",
            "llm",
            "python",
            "apis_rest",
            "typescript",
        ],
        "blurb": (
            "Parallel — agent RPA (VLM & agents IA) d'extraction structurée "
            "de données en environnement conforme HDS"
        ),
        "url": SOURCE_URL,
        "role": "AI Developer",
        "client": "parallel",
    },
    {
        "id": "pictaderm_medtech",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "medtech",
            "sante",
            "pharmacie",
            "mobile_app",
            "application_web",
            "saas_b2b",
        ],
        "skills": [
            "nest_js",
            "typescript",
            "react_native",
            "postgresql",
            "prisma",
            "apis_rest",
        ],
        "blurb": (
            "Pictaderm — MVP MedTech (pharmacien / patient / médecin), "
            "données de santé, NestJS+Prisma+PostgreSQL, 1er ship ~12 semaines"
        ),
        "url": f"{CASES_URL}pictaderm/",
        "role": "Développeur Fullstack MedTech",
        "client": "pictaderm",
    },
    {
        "id": "adostin_sante_connectee",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "medtech",
            "sante",
            "application_web",
            "mobile_app",
            "cybersecurite",
        ],
        "skills": [
            "react",
            "node_js",
            "typescript",
            "docker",
            "apis_rest",
        ],
        "blurb": (
            "Adostin — application web & mobile santé connectée, "
            "architecture sécurisée pour données de santé (témoignage CTO)"
        ),
        "url": SOURCE_URL,
        "role": "Développeur Fullstack",
        "client": "adostin",
    },
    {
        "id": "iterio_iot_flotte",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "iot",
            "automobile",
            "logistique",
            "cloud_souverain",
            "application_web",
            "saas_b2b",
        ],
        "skills": [
            "typescript",
            "next_js",
            "node_js",
            "nest_js",
            "react",
            "scaleway",
            "apis_rest",
        ],
        "blurb": (
            "ITERIO — plateforme IoT location/gestion de flotte (FMC150) "
            "Next.js/NestJS sur Scaleway"
        ),
        "url": SOURCE_URL,
        "role": "Architecte & Développeur Fullstack IoT",
        "client": "iterio",
    },
    {
        "id": "hodor_ai_gateway",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "intelligence_artificielle",
            "saas_b2b",
            "cloud_souverain",
            "cybersecurite",
            "systeme_information",
            "devops",
        ],
        "skills": [
            "typescript",
            "node_js",
            "nest_js",
            "react",
            "mcp",
            "postgresql",
            "terraform",
            "scaleway",
            "agents_ia",
        ],
        "blurb": (
            "Hodor.ai — gateway identité/policy/guardrails pour agents IA (MCP) "
            "+ migration SI Scaleway"
        ),
        "url": f"{CASES_URL}hodor/",
        "role": "Senior Software Engineer",
        "client": "hodor",
    },
    {
        "id": "sgw_paiement",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "paiement",
            "fintech",
            "finance",
            "saas_b2b",
            "devops",
        ],
        "skills": [
            "golang",
            "node_js",
            "nest_js",
            "typescript",
            "react",
            "redis",
            "postgresql",
            "dynamodb",
            "aws",
            "terraform",
        ],
        "blurb": (
            "SGW Payment — gateway multi-PSP, abonnements/retries/vault, "
            ">30k abo/mois, >2M€ transactions/mois"
        ),
        "url": f"{CASES_URL}sgw-payment/",
        "role": "Lead Software Engineer",
        "client": "sgw",
    },
    {
        "id": "scaleway_engineering_manager",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "cloud_souverain",
            "data",
            "management_tech",
            "devops",
            "systeme_information",
        ],
        "skills": [
            "management_equipe",
            "gestion_de_projet",
            "agile_scrum",
            "python",
            "docker",
            "k8s",
        ],
        "blurb": (
            "Scaleway — Engineering Manager (DataHub & BI), équipe ~7 ingénieurs, "
            "5+ projets software & data"
        ),
        "url": f"{CASES_URL}scaleway-engineering-manager/",
        "role": "Engineering Manager",
        "client": "scaleway",
    },
    {
        "id": "hiliup_cto",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "mobile_app",
            "application_web",
            "startup",
            "devops",
            "cloud_souverain",
        ],
        "skills": [
            "react_native",
            "typescript",
            "node_js",
            "gestion_de_projet",
        ],
        "blurb": (
            "Hili'UP — CTO part-time : roadmap, delivery fullstack, "
            "migration infra serverless"
        ),
        "url": f"{CASES_URL}hiliup/",
        "role": "CTO part-time",
        "client": "hiliup",
    },
    {
        "id": "olpo_cto",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "education",
            "mobile_app",
            "application_web",
            "saas_b2b",
            "startup",
        ],
        "skills": [
            "nest_js",
            "react_native",
            "typescript",
            "postgresql",
        ],
        "blurb": (
            "Olpo — CTO part-time sur plateforme d'aide aux devoirs "
            "(NestJS, React Native, infra sécurisée)"
        ),
        "url": f"{CASES_URL}olpo/",
        "role": "CTO part-time",
        "client": "olpo",
    },
    {
        "id": "trombinosnap",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "mobile_app",
            "education",
            "cybersecurite",
            "startup",
        ],
        "skills": [
            "react_native",
            "typescript",
        ],
        "blurb": (
            "Trombinosnap — app iOS trombinoscope local-first (écoles/clubs), "
            "privacy by design, données 100% appareil"
        ),
        "url": f"{CASES_URL}trombinosnap/",
        "role": "Développeur Mobile",
        "client": "trombinosnap",
    },
    {
        "id": "zot_si",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "systeme_information",
            "cloud_souverain",
            "pme",
            "devops",
            "cybersecurite",
        ],
        "skills": [
            "scaleway",
            "terraform",
            "docker",
            "k8s",
        ],
        "blurb": (
            "Zot SI — DSI externalisée PME (CockpIT, Scaleway, packs Member/Sentinel) : "
            "identité, cloud souverain, observabilité"
        ),
        "url": f"{CASES_URL}zot-si/",
        "role": "Architecte SI",
        "client": "zot_labs",
    },
    {
        "id": "zot_ai",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "intelligence_artificielle",
            "saas_b2b",
            "cybersecurite",
            "automatisation",
        ],
        "skills": [
            "mcp",
            "agents_ia",
            "llm",
            "typescript",
            "python",
        ],
        "blurb": (
            "Zot AI — plateforme run agentique (ADK, MCP, policies, sandbox) "
            "pour développer et opérer des agents sous gouvernance"
        ),
        "url": f"{CASES_URL}zot-ai/",
        "role": "Architecte IA",
        "client": "zot_labs",
    },
    {
        "id": "wasto_tri_selectif",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "mobile_app",
            "environnement",
            "collectivite",
            "startup",
        ],
        "skills": [
            "react_native",
            "typescript",
        ],
        "blurb": (
            "Wast'O — app mobile gamifiée tri sélectif "
            "(quiz, calendrier collecte, badges, géoloc)"
        ),
        "url": f"{CASES_URL}wast-o/",
        "role": "Développeur Mobile",
        "client": "wasto",
    },
    {
        "id": "iasset_methode",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "intelligence_artificielle",
            "automatisation",
            "devops",
            "product_management",
        ],
        "skills": [
            "agents_ia",
            "llm",
            "gestion_de_projet",
        ],
        "blurb": (
            "Méthode iASSET — industrialiser le développement assisté par IA "
            "(spec, agents, CI, revue)"
        ),
        "url": "https://www.jst6.fr/iasset/",
        "role": "Auteur / Architecte",
        "client": "jst6",
    },
    {
        "id": "oauth2_grpc_gateway",
        "sets": ["projet"],
        "org": "techer_digital",
        "themes": [
            "cybersecurite",
            "saas_b2b",
            "devops",
            "application_web",
        ],
        "skills": [
            "golang",
            "typescript",
            "apis_rest",
            "docker",
        ],
        "blurb": (
            "Blueprint iASSET — gateway OAuth2 & microservices gRPC "
            "(spec → agents Cursor → gates CI)"
        ),
        "url": f"{CASES_URL}gateway-oauth2-grpc-microservices/",
        "role": "Architecte",
        "client": "jst6",
    },
]


def register_catalog() -> int:
    """Enregistre le catalogue JST6 sans l'attribuer au portfolio Moïse.

    Les entrées restent taguées ``owner=JS``. Les projets déjà présents chez
    Moïse (marques partagées type zot/wasto) ne sont **pas** réécrits avec un
    client JST — évite Pictaderm & co. dans les mails / matching Moïse.
    """
    from world import portfolio_graph as pg

    existing = {p["id"]: i for i, p in enumerate(pg.PROJECTS)}
    added = 0
    _shared = {
        "zot_si",
        "zot_ai",
        "zot_web",
        "wasto",
        "wasto_tri_selectif",
        "sindia",
        "mi_koz",
    }
    for proj in JS_PROJECTS:
        pid = norm_symbol(proj["id"])
        entry = {
            "id": pid,
            "sets": list(proj.get("sets") or ["projet"]),
            "org": proj.get("org"),
            "themes": list(proj.get("themes") or []),
            "skills": list(proj.get("skills") or []),
            "blurb": proj.get("blurb"),
            "url": proj.get("url"),
            "owner": JS,
            "role": proj.get("role"),
            "client": proj.get("client"),
        }
        if pid not in existing:
            pg.PROJECTS.append(entry)
            existing[pid] = len(pg.PROJECTS) - 1
            added += 1
            continue
        cur = pg.PROJECTS[existing[pid]]
        # Marques partagées Techer : enrichir thèmes/skills, ne pas coller client JST
        if pid in _shared:
            cur["themes"] = list(
                dict.fromkeys((cur.get("themes") or []) + entry["themes"])
            )
            cur["skills"] = list(
                dict.fromkeys((cur.get("skills") or []) + entry["skills"])
            )
            continue
        cur["themes"] = list(dict.fromkeys((cur.get("themes") or []) + entry["themes"]))
        cur["skills"] = list(dict.fromkeys((cur.get("skills") or []) + entry["skills"]))
        cur["owner"] = JS
        if entry.get("blurb"):
            cur["blurb"] = entry["blurb"]
        if entry.get("url"):
            cur["url"] = entry["url"]
        if entry.get("role"):
            cur["role"] = entry["role"]
        if entry.get("client"):
            cur["client"] = entry["client"]
    return added


# Pas d'auto-register à l'import : évite de polluer le catalogue Moïse.
# Appeler ``register_catalog()`` / ``seed_jean_sebastien()`` explicitement si besoin.


def seed_jean_sebastien(
    user_id: str = "moise",
    *,
    also_seed_themes: bool = True,
) -> dict[str, Any]:
    """Crée JS Techer + projets JST6 dans le graphe métier."""
    from tools.inference_tools import (
        assert_instance,
        assert_pair,
        assert_relation,
        assert_subset,
    )
    from world import portfolio_graph as pg

    register_catalog()

    if also_seed_themes:
        seed_portfolio_graph(user_id, person="moise")

    pricing_seed: dict[str, Any] = {}
    try:
        from world.offer_classify import seed_offer_pricing_graph

        pricing_seed = seed_offer_pricing_graph(user_id)
    except Exception as exc:
        pricing_seed = {"ok": False, "error": str(exc)}

    persona_seed: dict[str, Any] = {}
    try:
        from world.persona_graph import seed_persona_graph

        persona_seed = seed_persona_graph(user_id)
    except Exception as exc:
        persona_seed = {"ok": False, "error": str(exc)}

    errors: list[str] = []
    n = {"instances": 0, "pairs": 0, "decls": 0}

    def _inst(el: str, st: str) -> None:
        r = assert_instance(user_id, norm_symbol(el), norm_symbol(st))
        if r.get("ok"):
            n["instances"] += 1
        else:
            errors.append(f"inst {el}∈{st}: {r.get('error')}")

    def _pair(rel: str, a: str, b: str) -> None:
        r = assert_pair(user_id, norm_symbol(rel), norm_symbol(a), norm_symbol(b))
        if r.get("ok"):
            n["pairs"] += 1
        else:
            errors.append(f"pair {rel}({a},{b}): {r.get('error')}")

    def _decl(rel: str, dom: str, cod: str) -> None:
        r = assert_relation(user_id, rel, dom, cod)
        if r.get("ok"):
            n["decls"] += 1

    for child, parent in (
        ("humain", "entite"),
        ("developpeur", "humain"),
        ("developpeur_fullstack", "developpeur"),
        ("cto", "humain"),
        ("founding_engineer_role", "humain"),
    ):
        assert_subset(user_id, child, parent)

    for rel, dom, cod in (
        ("construit", "humain", "projet"),
        ("travaille_pour", "humain", "organisation"),
        ("travaille_avec", "humain", "humain"),
        ("marque_de", "marque", "organisation"),
        ("role_chez", "humain", "organisation"),
        ("maitrise", "humain", "competence"),
        ("utilise", "humain", "competence"),
        ("utilise", "projet", "competence"),
        ("porte_sur", "projet", "theme"),
        ("appartient_a", "projet", "organisation"),
        ("client_de", "projet", "organisation"),
    ):
        _decl(rel, dom, cod)

    person = JS
    for st in (
        "humain",
        "developpeur",
        "developpeur_fullstack",
        "cto",
        "founding_engineer_role",
        "freelance",
    ):
        _inst(person, st)

    _inst("techer_digital", "organisation")
    _inst("jst6", "marque")
    _inst("jst6", "organisation")
    _inst("zot_labs", "organisation")
    _pair("marque_de", "jst6", "techer_digital")
    _pair("travaille_pour", person, "techer_digital")
    _pair("travaille_pour", person, "jst6")
    _pair("role_chez", person, "techer_digital")
    _pair("travaille_avec", person, "moise")
    _pair("travaille_avec", "moise", person)
    _pair("travaille_pour", "moise", "techer_digital")

    for sk, klass in JS_SKILLS:
        _inst(sk, klass)
        _inst(sk, "competence")
        _pair("maitrise", person, sk)
        _pair("utilise", person, sk)

    theme_set = {norm_symbol(t) for t in THEMES}
    existing = {p["id"] for p in pg.PROJECTS}
    for proj in JS_PROJECTS:
        pid = norm_symbol(proj["id"])
        for st in proj.get("sets") or ["projet"]:
            _inst(pid, st)
        _pair("construit", person, pid)
        if proj.get("org"):
            _inst(proj["org"], "organisation")
            _pair("appartient_a", pid, proj["org"])
        if proj.get("client"):
            _inst(proj["client"], "organisation")
            _pair("client_de", pid, proj["client"])
        for th in proj.get("themes") or []:
            nth = norm_symbol(th)
            if nth in theme_set or th in THEMES:
                _pair("porte_sur", pid, th)
        for sk in proj.get("skills") or []:
            _pair("utilise", pid, sk)
            _pair("maitrise", person, sk)
        entry = {
            "id": pid,
            "sets": proj.get("sets") or ["projet"],
            "org": proj.get("org"),
            "themes": list(proj.get("themes") or []),
            "skills": list(proj.get("skills") or []),
            "blurb": proj.get("blurb"),
            "url": proj.get("url"),
            "owner": person,
            "role": proj.get("role"),
            "client": proj.get("client"),
        }
        if pid not in existing:
            pg.PROJECTS.append(entry)
            existing.add(pid)
        else:
            for m in pg.PROJECTS:
                if m["id"] == pid:
                    m["themes"] = list(
                        dict.fromkeys((m.get("themes") or []) + entry["themes"])
                    )
                    m["skills"] = list(
                        dict.fromkeys((m.get("skills") or []) + entry["skills"])
                    )
                    m["owner"] = person
                    if entry.get("blurb"):
                        m["blurb"] = entry["blurb"]
                    break

    return {
        "ok": len(errors) == 0,
        "person": person,
        "label": "Jean-Sébastien Techer",
        "source": SOURCE_URL,
        "cases_source": CASES_URL,
        "n_projects": len(JS_PROJECTS),
        "n_skills": len(JS_SKILLS),
        "counts": n,
        "errors": errors[:20],
        "error_count": len(errors),
        "projects": [p["id"] for p in JS_PROJECTS],
        "pricing_seed": pricing_seed,
        "persona_seed": persona_seed,
    }
