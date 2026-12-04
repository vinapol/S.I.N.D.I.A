"""Classification + estimation offre (barèmes JST6 / Texer)."""

from world.offer_classify import (
    TJM_BY_DIFFICULTY,
    ZOT_WEB_PACKAGES,
    classify_and_estimate,
    classify_offer,
    estimate_from_classification,
)


def test_hds_offer_is_custom_regie_high():
    msg = (
        "Création d'une application web santé avec IA – hébergement HDS. "
        "Étude du prototype puis devis. écris une réponse profil techer"
    )
    from world.portfolio_graph import themes_from_text
    from world.portfolio_jst6 import JS, register_catalog
    from world.portfolio_graph import match_offer_to_projects

    register_catalog()
    themes = themes_from_text(msg)
    hits = match_offer_to_projects([], themes, owner=JS, limit=3)["matches"]
    clf = classify_offer(msg, themes=themes, matches=hits)
    assert clf["verdict"] == "go"
    assert clf["delivery_mode"] == "custom"
    assert clf["commercial_path"] == "regie"
    assert clf["difficulty"] == "high"
    est = estimate_from_classification(
        clf, matches=hits, message=msg, themes=themes
    )
    assert est["tjm_eur"] == TJM_BY_DIFFICULTY["high"] == 750
    assert est["price_min_eur"] >= 20 * 750
    assert est["days_min"] >= 20
    assert est["market"]["archetype"] == "medtech_hds"
    assert est["days_min"] >= 40


def test_vitrine_mvp_maps_to_zot_web_kit():
    msg = "Besoin d'un MVP site vitrine WordPress / landing startup, forfait."
    from world.portfolio_graph import themes_from_text

    themes = themes_from_text(msg)
    out = classify_and_estimate(msg, themes=themes, matches=[])
    clf, est = out["classification"], out["estimate"]
    assert clf["commercial_path"] in {"zot_web", "forfait", "pedago"}
    assert clf["delivery_mode"] == "packaging"
    if clf["commercial_path"] == "zot_web":
        assert est["model"] == "forfait_zot_web"
        assert est["price_min_eur"] >= ZOT_WEB_PACKAGES["kit_entry"]["price_min_eur"]
        assert est["price_max_eur"] <= ZOT_WEB_PACKAGES["kit_mid"]["price_max_eur"]


def test_logo_is_pedago():
    clf = classify_offer("Création logo et charte graphique pour DJ")
    assert clf["verdict"] == "pedago"
    assert clf["commercial_path"] == "pedago"


def test_tjm_tiers_exist():
    assert TJM_BY_DIFFICULTY["low"] < TJM_BY_DIFFICULTY["mid"] < TJM_BY_DIFFICULTY["high"]
    assert ZOT_WEB_PACKAGES["kit_mid"]["price_max_eur"] == 10000
