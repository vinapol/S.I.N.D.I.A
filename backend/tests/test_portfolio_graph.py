"""Portfolio : thèmes = secteurs d'offres, reliés projets + compétences."""

from __future__ import annotations

from world import portfolio_graph as pg


def test_catalog_has_offer_sectors():
    cat = pg.portfolio_catalog()
    theme_ids = {t["id"] for t in cat["themes"]}
    for tid in (
        "finance",
        "aeronautique",
        "aerospatial",
        "paleontologie",
        "sante",
        "environnement",
        "collectivite",
        "intelligence_artificielle",
    ):
        assert tid in theme_ids


def test_match_ia_offer_to_sindia():
    out = pg.match_offer_to_projects(
        skills=["python", "react"],
        themes=["intelligence_artificielle", "saas", "automatisation"],
    )
    assert out["ok"]
    assert out["matches"][0]["project"] == "sindia"
    assert "intelligence_artificielle" in out["matches"][0]["matched_themes"]
    assert "saas_b2b" in out["matches"][0]["matched_themes"]


def test_match_collectivite_environnement_to_wasto():
    out = pg.match_offer_to_projects(
        skills=["react"],
        themes=["collectivite", "environnement", "dechet"],
    )
    assert out["matches"][0]["project"] == "wasto"


def test_match_alias_fintech():
    out = pg.match_offer_to_projects(
        skills=["react", "typescript"],
        themes=["fintech", "banking"],
    )
    # fintech est dans THEMES ; banking → banque (pas encore sur un projet)
    # react sert_a fintech via skill map mais match projet via themes du projet
    # sindia/zot n'ont pas fintech en porte_sur — score via skills seulement
    assert out["ok"]
    assert any(m["project"] in {"sindia", "zot_si", "wasto"} for m in out["matches"])


def test_seed_writes_sector_themes_and_cross_links(monkeypatch):
    pairs: list[tuple[str, str, str]] = []
    instances: list[tuple[str, str]] = []

    def fake_subset(uid, child, parent):
        return {"ok": True}

    def fake_rel(uid, name, dom, cod):
        return {"ok": True}

    def fake_inst(uid, el, st):
        instances.append((el, st))
        return {"ok": True}

    def fake_pair(uid, rel, a, b):
        pairs.append((rel, a, b))
        return {"ok": True}

    import tools.inference_tools as it

    monkeypatch.setattr(it, "assert_subset", fake_subset)
    monkeypatch.setattr(it, "assert_relation", fake_rel)
    monkeypatch.setattr(it, "assert_instance", fake_inst)
    monkeypatch.setattr(it, "assert_pair", fake_pair)

    out = pg.seed_portfolio_graph("moise", person="moise")
    assert out["ok"]
    theme_inst = {el for el, st in instances if st == "theme"}
    assert "finance" in theme_inst
    assert "aerospatial" in theme_inst
    assert "paleontologie" in theme_inst
    assert ("porte_sur", "sindia", "intelligence_artificielle") in pairs
    assert ("porte_sur", "wasto", "collectivite") in pairs
    assert ("sert_a", "python", "intelligence_artificielle") in pairs
    assert ("construit", "moise", "sindia") in pairs
    assert ("releve_de", "finance", "domaine_business") in pairs
    non_moise = [p for p in pairs if p[1] != "moise" and p[2] != "moise"]
    assert len(non_moise) >= 30
