"""Barèmes d'effort marché (jours) — prior d'estimation quand l'historique
livraison est trop mince pour une base statistique.

Ordres de grandeur freelance / ESN mid France (JH productifs), pas un devis.
Sources indicatives : pratiques Techer Digital + fourchettes marché courantes
(vitrine, SaaS MVP, medtech, etc.). Affiner plus tard avec jours_réels.
"""

from __future__ import annotations

import re
from typing import Any

from core.relations_store import norm_symbol

SOURCE_MARKET = "market:effort_jh_fr_mid"
SOURCE_TECHER = "techer_digital:barèmes_internes"
# Alias rétrocompat tests / imports
SOURCE_JST6 = SOURCE_TECHER

# Archetypes → jours min/max typiques (1 JH ≈ 1 jour senior productif)
# Clés = thèmes portfolio / signaux texte.
MARKET_EFFORT: dict[str, dict[str, Any]] = {
    "landing_page": {
        "label": "Landing / page unique",
        "days_min": 3,
        "days_max": 10,
        "themes": ("landing", "site_vitrine"),
        "note": "Intégration maquette → HTML/CMS simple",
    },
    "site_vitrine": {
        "label": "Site vitrine 3–8 pages",
        "days_min": 8,
        "days_max": 20,
        "themes": ("site_vitrine", "pme", "wordpress"),
        "note": "WP/Next vitrine + formulaires + SEO de base",
    },
    "e_commerce": {
        "label": "E-commerce catalogue",
        "days_min": 20,
        "days_max": 45,
        "themes": ("e_commerce",),
        "note": "Catalogue + panier + paiement (hors marketplace)",
    },
    "wordpress_elementor": {
        "label": "WordPress / Elementor",
        "days_min": 5,
        "days_max": 15,
        "themes": ("wordpress", "site_vitrine"),
        "note": "Intégration / refonte légère Elementor",
    },
    "mobile_app": {
        "label": "App mobile (MVP)",
        "days_min": 30,
        "days_max": 80,
        "themes": ("mobile_app",),
        "note": "React Native / Flutter MVP 1 plateforme",
    },
    "saas_b2b": {
        "label": "SaaS B2B / plateforme métier",
        "days_min": 40,
        "days_max": 120,
        "themes": ("saas_b2b", "application_web", "startup"),
        "note": "Auth, CRUD, rôles, 1–2 workflows métier, MVP cloud",
    },
    "crm_commercial": {
        "label": "CRM / gestion commerciale",
        "days_min": 35,
        "days_max": 90,
        "themes": ("saas_b2b", "application_web"),
        "note": "Pipeline, contacts, devis — périmètre MVP",
    },
    "api_backend": {
        "label": "API / backend seul",
        "days_min": 15,
        "days_max": 40,
        "themes": ("application_web", "devops"),
        "note": "API REST + auth + 1 datastore",
    },
    "data_etl": {
        "label": "Data / ETL / BI léger",
        "days_min": 15,
        "days_max": 45,
        "themes": ("data",),
        "note": "Pipelines + dashboards simples",
    },
    "devops_cloud": {
        "label": "DevOps / cloud / infra",
        "days_min": 10,
        "days_max": 35,
        "themes": ("devops", "cloud_souverain"),
        "note": "CI/CD, hébergement, observabilité de base",
    },
    "ia_llm": {
        "label": "Produit IA / LLM",
        "days_min": 25,
        "days_max": 70,
        "themes": ("intelligence_artificielle",),
        "note": "RAG / agents + UI + garde-fous (hors training modèle)",
    },
    "fintech": {
        "label": "Fintech / paiement",
        "days_min": 30,
        "days_max": 90,
        "themes": ("fintech", "paiement"),
        "note": "PCI-ish, PSP, conformité — buffer risque",
    },
    "medtech_hds": {
        "label": "MedTech / HDS",
        "days_min": 40,
        "days_max": 100,
        "themes": ("medtech", "sante", "pharmacie"),
        "note": "HDS, traçabilité, validation clinique — buffer conformité",
    },
    "cybersecurite": {
        "label": "Cybersécurité / audit tech",
        "days_min": 10,
        "days_max": 30,
        "themes": ("cybersecurite",),
        "note": "Audit / durcissement (pas un SOC complet)",
    },
    "iot": {
        "label": "IoT / edge",
        "days_min": 25,
        "days_max": 70,
        "themes": ("iot",),
        "note": "Firmware léger + cloud + dashboard",
    },
    "refonte_migration": {
        "label": "Refonte / migration",
        "days_min": 20,
        "days_max": 60,
        "themes": ("application_web", "site_vitrine"),
        "note": "Reprise stack + bascule données",
    },
    "mvp_startup": {
        "label": "MVP startup générique",
        "days_min": 20,
        "days_max": 50,
        "themes": ("startup", "mvp"),
        "note": "Produit mince pour valider un marché",
    },
}

# Signaux texte → archetype (ordre = priorité haute d'abord).
# CRM / SaaS métier AVANT fintech : un « module de paiement » dans un CRM
# ne doit pas basculer en Fintech/PCI.
_ARCHETYPE_SIGNALS: list[tuple[str, re.Pattern[str]]] = [
    ("medtech_hds", re.compile(r"(?i)\b(?:hds|medtech|donn[eé]es?\s+de\s+sant[eé]|e-?sant[eé])\b")),
    ("crm_commercial", re.compile(
        r"(?i)\b(?:crm|gestion\s+commerciale|pipeline\s+commercial|force\s+de\s+vente|"
        r"plateforme\s+saas\s+de\s+gestion\s+commerciale)\b"
    )),
    ("saas_b2b", re.compile(r"(?i)\b(?:saas|plateforme\s+(?:saas|m[eé]tier|b2b)|multi[- ]tenant)\b")),
    ("fintech", re.compile(
        r"(?i)\b(?:fintech|n[eé]obanque|psp\b|stripe|sepa|kyc|pci[- ]?dss|"
        r"passerelle\s+de\s+paiement|solution\s+de\s+paiement|"
        r"plateforme\s+de\s+paiement)\b"
    )),
    ("ia_llm", re.compile(r"(?i)\b(?:\bia\b|llm|rag|chatgpt|openai|agent\s+ia|machine\s+learning)\b")),
    ("cybersecurite", re.compile(
        r"(?i)\b(?:cyber\w*|pentest|s[eé]curit[eé]\s+(?:applicative|si)|audit\s+(?:s[eé]curit|tech))\b"
    )),
    ("iot", re.compile(r"(?i)\b(?:iot|objets?\s+connect|firmware|capteurs?)\b")),
    ("e_commerce", re.compile(r"(?i)\b(?:e-?commerce|boutique\s+en\s+ligne|shopify|woocommerce)\b")),
    ("mobile_app", re.compile(r"(?i)\b(?:app(?:lication)?\s+mobile|react\s+native|flutter|ios|android)\b")),
    ("data_etl", re.compile(r"(?i)\b(?:etl|data\s+pipeline|entrep[oô]t\s+de\s+donn|bi\b|tableau|metabase)\b")),
    ("devops_cloud", re.compile(r"(?i)\b(?:devops|kubernetes|terraform|ci/?cd|infra\s+as\s+code)\b")),
    ("refonte_migration", re.compile(r"(?i)\b(?:refonte|migration|reprise\s+de\s+(?:code|stack))\b")),
    ("wordpress_elementor", re.compile(r"(?i)\b(?:wordpress|elementor|woocommerce)\b")),
    ("landing_page", re.compile(r"(?i)\b(?:landing|page\s+d['’]?atterrissage|one[- ]page)\b")),
    ("site_vitrine", re.compile(r"(?i)\b(?:vitrine|site\s+(?:vitrine|corporate|institutionnel))\b")),
    ("api_backend", re.compile(r"(?i)\b(?:api\s+rest|backend\s+seul|microservices?)\b")),
    ("mvp_startup", re.compile(r"(?i)\b(?:mvp|startup|proof\s+of\s+concept|poc)\b")),
]


def resolve_market_archetype(
    message: str,
    *,
    themes: list[str] | None = None,
) -> dict[str, Any]:
    """Choisit l'archetype marché dominant (texte + thèmes)."""
    msg = message or ""
    themes_n = {norm_symbol(t) for t in (themes or [])}

    for key, rx in _ARCHETYPE_SIGNALS:
        if rx.search(msg):
            row = MARKET_EFFORT[key]
            return {
                "ok": True,
                "archetype": key,
                "via": "text",
                **{k: row[k] for k in ("label", "days_min", "days_max", "note")},
            }

    # Thèmes portfolio
    best: tuple[int, str] | None = None
    for key, row in MARKET_EFFORT.items():
        hit = len(themes_n & {norm_symbol(t) for t in row.get("themes") or ()})
        if hit and (best is None or hit > best[0]):
            best = (hit, key)
    if best:
        key = best[1]
        row = MARKET_EFFORT[key]
        return {
            "ok": True,
            "archetype": key,
            "via": "themes",
            **{k: row[k] for k in ("label", "days_min", "days_max", "note")},
        }

    return {
        "ok": False,
        "archetype": None,
        "via": "none",
        "label": "générique",
        "days_min": 15,
        "days_max": 40,
        "note": "Peu de signaux type — fourchette régie mid générique",
    }


def portfolio_soft_adjust(
    days_min: int,
    days_max: int,
    *,
    matches: list[dict[str, Any]] | None = None,
) -> tuple[int, int, str]:
    """Ajuste légèrement la fourchette selon force du match portfolio.

    Historique sans jours_réels → soft prior seulement (±15 %).
    """
    hits = list(matches or [])
    if not hits:
        # Élargir un peu : inconnu
        lo = max(1, int(days_min * 0.95))
        hi = int(days_max * 1.15)
        return lo, hi, "sans match portfolio → fourchette élargie"

    score = int(hits[0].get("score") or 0)
    if score >= 6:
        # Expérience proche → resserrer vers le bas
        mid = (days_min + days_max) / 2
        lo = max(1, int(days_min * 0.9))
        hi = max(lo + 1, int(mid + (days_max - mid) * 0.7))
        return lo, hi, f"match portfolio fort (score={score}) → fourchette resserrée"
    if score >= 3:
        return days_min, days_max, f"match portfolio moyen (score={score})"
    lo = max(1, int(days_min * 0.95))
    hi = int(days_max * 1.1)
    return lo, hi, f"match portfolio faible (score={score})"


def market_effort_estimate(
    message: str,
    *,
    themes: list[str] | None = None,
    matches: list[dict[str, Any]] | None = None,
    difficulty: str = "mid",
) -> dict[str, Any]:
    """Fourchette JH marché + ajustement portfolio."""
    arch = resolve_market_archetype(message, themes=themes)
    dmin = int(arch["days_min"])
    dmax = int(arch["days_max"])

    # Difficulté haute → pousser vers le haut de bande / élargir
    if difficulty == "high":
        span = dmax - dmin
        dmin = max(dmin, int(dmin + span * 0.25))
        dmax = int(dmax * 1.15)
    elif difficulty == "low":
        dmax = max(dmin + 1, int(dmin + (dmax - dmin) * 0.75))

    dmin, dmax, adj_note = portfolio_soft_adjust(dmin, dmax, matches=matches)
    return {
        "ok": True,
        "archetype": arch.get("archetype"),
        "label": arch.get("label"),
        "days_min": dmin,
        "days_max": dmax,
        "via": arch.get("via"),
        "note": f"{arch.get('note')} — {adj_note}",
        "source": SOURCE_MARKET,
        "sources": [SOURCE_MARKET, SOURCE_JST6],
    }


def seed_market_effort_graph(user_id: str = "moise") -> dict[str, Any]:
    """Seed archetypes + durées JH dans le graphe (idempotent)."""
    from tools.inference_tools import assert_instance, assert_pair, assert_relation, assert_subset

    errors: list[str] = []
    n = {"inst": 0, "pairs": 0}

    def _sub(a: str, b: str) -> None:
        r = assert_subset(user_id, a, b)
        if not r.get("ok"):
            errors.append(str(r.get("error")))

    def _decl(rel: str, dom: str, cod: str) -> None:
        assert_relation(user_id, rel, dom, cod)

    def _inst(el: str, st: str) -> None:
        r = assert_instance(user_id, norm_symbol(el), norm_symbol(st))
        if r.get("ok"):
            n["inst"] += 1

    def _pair(rel: str, a: str, b: str) -> None:
        r = assert_pair(user_id, norm_symbol(rel), norm_symbol(a), norm_symbol(b))
        if r.get("ok"):
            n["pairs"] += 1

    _sub("archetype_marche", "concept_systeme")
    _sub("nombre", "entite")
    _decl("duree_jh_min", "archetype_marche", "nombre")
    _decl("duree_jh_max", "archetype_marche", "nombre")

    for key, row in MARKET_EFFORT.items():
        _inst(key, "archetype_marche")
        _inst(str(row["days_min"]), "nombre")
        _inst(str(row["days_max"]), "nombre")
        _pair("duree_jh_min", key, str(row["days_min"]))
        _pair("duree_jh_max", key, str(row["days_max"]))

    return {"ok": len(errors) == 0, "counts": n, "errors": errors[:10], "n_archetypes": len(MARKET_EFFORT)}
