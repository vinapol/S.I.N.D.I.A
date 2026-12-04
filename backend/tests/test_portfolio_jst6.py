"""Jean-Sébastien Techer / JST6 portfolio seed."""

from __future__ import annotations

from world.portfolio_graph import match_offer_to_projects, themes_from_text
from world.portfolio_jst6 import JS, JS_PROJECTS, register_catalog, seed_jean_sebastien


def test_jst6_projects_cover_medtech_fintech_iot():
    themes = {t for p in JS_PROJECTS for t in p["themes"]}
    assert "medtech" in themes or "sante" in themes
    assert "paiement" in themes or "fintech" in themes
    assert "iot" in themes
    assert "intelligence_artificielle" in themes


def test_catalog_has_cas_usage_breadth():
    register_catalog()
    ids = {p["id"] for p in JS_PROJECTS}
    assert len(JS_PROJECTS) >= 12
    for need in (
        "parallel_hds_rpa",
        "pictaderm_medtech",
        "adostin_sante_connectee",
        "hodor_ai_gateway",
        "sgw_paiement",
        "scaleway_engineering_manager",
        "zot_ai",
    ):
        assert need in ids


def test_register_catalog_matches_hds_to_health_projects():
    register_catalog()
    themes = themes_from_text(
        "application web santé avec IA – hébergement HDS données de santé"
    )
    assert "medtech" in themes or "sante" in themes
    assert "intelligence_artificielle" in themes
    out = match_offer_to_projects([], themes, owner=JS, limit=5)
    ids = [m["project"] for m in out["matches"]]
    # Parallel (HDS+IA) et Pictaderm (MedTech) doivent sortir avant Hodor seul
    assert "parallel_hds_rpa" in ids
    assert "pictaderm_medtech" in ids
    if "hodor_ai_gateway" in ids and "parallel_hds_rpa" in ids:
        assert ids.index("parallel_hds_rpa") < ids.index("hodor_ai_gateway")


def test_seed_jean_sebastien_writes_person_and_links(monkeypatch):
    pairs: list[tuple[str, str, str]] = []
    inst: list[tuple[str, str]] = []

    def ok(*a, **k):
        return {"ok": True}

    def fake_inst(uid, el, st):
        inst.append((el, st))
        return {"ok": True}

    def fake_pair(uid, rel, a, b):
        pairs.append((rel, a, b))
        return {"ok": True}

    import tools.inference_tools as it
    import world.portfolio_jst6 as mod

    monkeypatch.setattr(it, "assert_subset", ok)
    monkeypatch.setattr(it, "assert_relation", ok)
    monkeypatch.setattr(it, "assert_instance", fake_inst)
    monkeypatch.setattr(it, "assert_pair", fake_pair)
    monkeypatch.setattr(mod, "seed_portfolio_graph", lambda *a, **k: {"ok": True})

    out = seed_jean_sebastien("moise", also_seed_themes=True)
    assert out["ok"]
    assert out["person"] == JS
    assert out["n_projects"] >= 12
    assert (JS, "humain") in inst
    assert ("construit", JS, "parallel_hds_rpa") in pairs
    assert ("construit", JS, "pictaderm_medtech") in pairs
    assert ("construit", JS, "sgw_paiement") in pairs
    assert ("travaille_avec", JS, "moise") in pairs
    assert ("porte_sur", "iterio_iot_flotte", "iot") in pairs
    assert ("porte_sur", "pictaderm_medtech", "medtech") in pairs
    assert ("porte_sur", "sgw_paiement", "paiement") in pairs
