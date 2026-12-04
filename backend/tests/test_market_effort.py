"""Priors d'effort marché (JH) + soft adjust portfolio."""

from world.market_effort import (
    MARKET_EFFORT,
    market_effort_estimate,
    portfolio_soft_adjust,
    resolve_market_archetype,
)
from world.offer_classify import classify_and_estimate, estimate_from_classification


def test_resolve_medtech_from_text():
    out = resolve_market_archetype("App santé HDS avec dossiers patients")
    assert out["ok"] is True
    assert out["archetype"] == "medtech_hds"
    assert out["days_min"] >= 40
    assert out["days_max"] >= out["days_min"]


def test_resolve_saas_and_landing():
    saas = resolve_market_archetype("Plateforme SaaS B2B multi-tenant CRM")
    assert saas["archetype"] in {"saas_b2b", "crm_commercial"}
    land = resolve_market_archetype("Landing page one-page pour lancement produit")
    assert land["archetype"] == "landing_page"
    assert land["days_max"] <= 12


def test_resolve_from_themes():
    out = resolve_market_archetype("", themes=["medtech", "sante"])
    assert out["via"] == "themes"
    assert out["archetype"] == "medtech_hds"


def test_portfolio_soft_adjust_strong_match_narrows():
    lo, hi, note = portfolio_soft_adjust(40, 100, matches=[{"score": 8}])
    assert lo <= 40
    assert hi < 100
    assert "fort" in note


def test_market_effort_estimate_high_difficulty_pushes_up():
    base = market_effort_estimate("MVP startup générique", difficulty="mid")
    high = market_effort_estimate("MVP startup générique", difficulty="high")
    assert high["days_min"] >= base["days_min"]
    assert high["days_max"] >= base["days_max"]


def test_estimate_uses_market_archetype_for_regie():
    clf = {
        "commercial_path": "regie",
        "delivery_mode": "custom",
        "difficulty": "high",
        "verdict": "go",
    }
    est = estimate_from_classification(
        clf,
        matches=[{"score": 4}],
        message="Application web santé HDS avec IA",
        themes=["medtech"],
    )
    assert est["ok"] is True
    assert est["model"] == "regie"
    assert est["market"]["archetype"] == "medtech_hds"
    assert est["days_min"] >= 40
    assert est["price_min_eur"] == est["days_min"] * est["tjm_eur"]
    assert "market:effort" in " ".join(est.get("sources") or [])


def test_classify_and_estimate_includes_market_block():
    out = classify_and_estimate(
        "Refonte API REST backend seul pour data pipeline ETL",
        themes=["data"],
        matches=[],
    )
    est = out["estimate"]
    assert "market" in est
    assert est["days_min"] >= 10
    assert est["days_max"] > est["days_min"]


def test_market_archetype_avoids_false_pedago():
    """Sans thèmes portfolio, le texte marché ouvre quand même un chiffrage."""
    out = classify_and_estimate(
        "Plateforme SaaS B2B multi-tenant pour gestion de stock",
        themes=[],
        matches=[],
    )
    clf, est = out["classification"], out["estimate"]
    assert clf["verdict"] == "go"
    assert clf["commercial_path"] == "regie"
    assert clf["market_archetype"] == "saas_b2b"
    assert est["model"] == "regie"
    assert est["market"]["archetype"] == "saas_b2b"
    assert est["days_min"] >= 30


def test_mobile_mvp_is_custom_not_zot_kit():
    out = classify_and_estimate(
        "App mobile React Native MVP iOS Android",
        themes=[],
        matches=[],
    )
    clf, est = out["classification"], out["estimate"]
    assert clf["delivery_mode"] == "custom"
    assert est["model"] == "regie"
    assert est["market"]["archetype"] == "mobile_app"
    assert est["days_min"] >= 25


def test_saas_gestion_commerciale_not_fintech():
    """Module de paiement dans un CRM ≠ archétype Fintech / TJM 750."""
    msg = (
        "Développement d'une plateforme SaaS de gestion commerciale. "
        "CRM, devis, factures, module de paiement en ligne, pipeline commercial."
    )
    out = classify_and_estimate(msg, themes=["paiement", "saas_b2b"], matches=[{"score": 17}])
    clf, est = out["classification"], out["estimate"]
    assert clf["market_archetype"] == "crm_commercial"
    assert clf["difficulty"] == "mid"
    assert est["market"]["archetype"] == "crm_commercial"
    assert est["tjm_eur"] == 450
    assert "Fintech" not in (est.get("note") or "")
    assert "PCI" not in (est.get("note") or "")


def test_true_fintech_still_high():
    out = classify_and_estimate(
        "Fintech néobanque PSP Stripe SEPA KYC plateforme de paiement",
        themes=["fintech"],
        matches=[],
    )
    assert out["classification"]["market_archetype"] == "fintech"
    assert out["classification"]["difficulty"] == "high"
    assert out["estimate"]["tjm_eur"] == 750


def test_market_effort_table_consistent():
    assert len(MARKET_EFFORT) >= 12
    for key, row in MARKET_EFFORT.items():
        assert row["days_min"] < row["days_max"], key
        assert row["days_min"] >= 1
