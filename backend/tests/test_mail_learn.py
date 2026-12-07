"""Apprentissage mail — extraction keywords + poids ∈ promo/utile/incertain."""

from __future__ import annotations

from world import mail_learn as ml


def test_extract_important_prioritizes_domain():
    kws = ml.extract_important(
        from_addr="Bob <bob@client-demo.fr>",
        subject="Devis site WordPress urgent",
        snippet="Bonjour, voici le devis",
    )
    assert "client_demo" in kws or "client-demo" in kws or any(
        "demo" in k for k in kws
    )
    assert "bonjour" not in kws  # stopword-ish / weak
    assert len(kws) <= ml.MAX_KEYWORDS
    # set names must not appear as keywords from subject alone
    assert "utile" not in kws


def test_extract_skips_noreply_local():
    kws = ml.extract_important(
        from_addr="News <noreply@newsletter.shop>",
        subject="Soldes -50% cette semaine",
        snippet="",
    )
    assert not any(k.startswith("noreply") for k in kws)
    # domaine newsletter + soldes ; « semaine » est stopword
    assert "newsletter" in kws or any("soldes" in k for k in kws)
    assert "semaine" not in kws
    assert "chez" not in kws
    assert "com" not in kws


def test_is_noise_and_confident():
    assert ml.is_noise_keyword("chez")
    assert ml.is_noise_keyword("avez")
    assert ml.is_noise_keyword("com")
    assert ml.is_noise_keyword("2026")
    assert not ml.is_noise_keyword("linkedin")
    assert not ml.is_noise_keyword("nickel")
    assert ml.is_confident_guess("promo", -0.7)
    assert ml.is_confident_guess("utile", 0.6)
    assert not ml.is_confident_guess("promo", -0.2)
    assert not ml.is_confident_guess("incertain", 0.9)


def test_learn_success_and_correction(monkeypatch):
    bumps: list[tuple] = []

    def fake_bump(user_id, element, set_name, delta):
        bumps.append((element, set_name, delta))
        return {
            "ok": True,
            "element": element,
            "set_name": set_name,
            "poids": 1.0 + delta,
            "delta": delta,
        }

    monkeypatch.setattr(ml, "bump_instance", fake_bump)

    out = ml.learn_from_success("u", ["nickel", "facture"], "utile")
    assert out["ok"]
    assert ("nickel", "utile", ml.DELTA_SUCCESS) in bumps
    assert ("facture", "utile", ml.DELTA_SUCCESS) in bumps

    bumps.clear()
    out = ml.learn_from_correction("u", ["aliexpress"], "utile", "promo")
    assert out["ok"]
    assert ("aliexpress", "utile", ml.DELTA_ERROR) in bumps
    assert ("aliexpress", "promo", ml.DELTA_CORRECTION) in bumps


def test_score_from_weights(monkeypatch):
    weights = {
        ("nickel", "utile"): 2.5,
        ("linkedin", "promo"): 3.0,
    }

    def fake_get(user_id, element, set_name):
        return weights.get((element, set_name))

    monkeypatch.setattr(ml, "get_instance_poids", fake_get)
    sw = ml.score_from_weights("u", ["nickel", "linkedin"])
    # utile 2.5 - promo 3.0 → negative delta
    assert sw["delta"] < 0
    assert any("nickel∈utile" in r for r in sw["reasons"])
    assert any("linkedin∈promo" in r for r in sw["reasons"])


def test_classify_uses_keywords(monkeypatch):
    from session import mail_triage as mt

    monkeypatch.setattr(
        mt,
        "load_triage_prior",
        lambda uid: {"user_id": uid, "promo_domains": set(), "utile_domains": set()},
    )

    # Heavy promo weight on domain → guess promo
    def fake_score(user_id, keywords):
        return {
            "delta": -0.5,
            "reasons": ["poids: deals∈promo ×3.00"],
            "force_incertain": False,
            "w_promo": 3.0,
            "w_utile": 0.0,
            "w_incertain": 0.0,
            "details": [],
        }

    monkeypatch.setattr(
        "world.mail_learn.score_from_weights", fake_score
    )
    monkeypatch.setattr(
        "world.mail_learn.extract_important",
        lambda **kw: ["deals", "soldes"],
    )
    monkeypatch.setattr(
        "world.graph_prior.mail_entity_hints",
        lambda *a, **k: {"utile_boost": 0, "promo_boost": 0, "reasons": []},
    )

    out = mt.classify_row(
        {
            "from": "x@deals.aliexpress.com",
            "subject": "Soldes",
            "snippet": "",
            "label_ids": [],
        },
        prior={"user_id": "u"},
    )
    assert out["guess"] == "promo"
    assert out["keywords"] == ["deals", "soldes"]
    assert any("poids:" in r for r in out["reasons"])


def test_mail_entity_hints_no_set_name_false_positive(monkeypatch):
    from world import graph_prior as gp

    monkeypatch.setattr(
        gp,
        "get_graph",
        lambda uid: {
            "instances": {("bob_dupont", "contact")},
            "pairs": set(),
        },
    )
    # Subject contains "contact" but not bob_dupont → no boost
    gh = gp.mail_entity_hints(
        "u",
        from_addr="me@example.com",
        subject="Prise de contact",
        snippet="",
    )
    assert gh["utile_boost"] == 0.0
    assert gh["reasons"] == []

    # Local-part bob_dupont matches element → boost
    gh2 = gp.mail_entity_hints(
        "u",
        from_addr="bob_dupont@acme.io",
        subject="Hi",
        snippet="",
    )
    assert gh2["utile_boost"] > 0
    assert any("bob_dupont" in r for r in gh2["reasons"])
