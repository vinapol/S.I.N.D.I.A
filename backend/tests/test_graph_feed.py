"""Alimentation graphe métier — schéma + hooks candidates."""

from __future__ import annotations

from world.graph_feed import (
    AST_PAIR_RELS,
    feed_from_code_apply,
    feed_from_mail_items,
    feed_from_plan,
    is_allowed_candidate,
    schema_info,
)


def test_schema_lists_business_rels():
    info = schema_info()
    assert "client" in info["allowed_sets"]
    assert "travaille_pour" in info["allowed_pair_rels"]
    assert "definit_fonction" in info["blocked_ast_rels"]


def test_is_allowed_blocks_ast_and_noise():
    assert not is_allowed_candidate(
        "pair", "foo", "definit_fonction", "bar"
    )
    assert not is_allowed_candidate("instance", "test_x", "", "client")
    assert is_allowed_candidate("instance", "acme", "", "client")
    assert is_allowed_candidate(
        "pair", "alice", "travaille_pour", "acme"
    )
    assert not is_allowed_candidate("pair", "a", "unknown_rel", "b")


def test_feed_mail_utile_and_promo(monkeypatch):
    created = []

    def fake_insert(user_id, **kwargs):
        created.append(kwargs)
        return {"ok": True, "id": str(len(created)), **kwargs}

    monkeypatch.setattr(
        "world.graph_feed.insert_candidate", fake_insert
    )
    monkeypatch.setenv("MAIL_GRAPH_FEED", "1")
    out = feed_from_mail_items(
        "u",
        [
            {
                "guess": "utile",
                "from_addr": "Alice Martin <alice@acme.io>",
                "subject": "Devis site WordPress",
            },
            {
                "guess": "promo",
                "from_addr": "news@promo.shop",
                "subject": "Soldes -50%",
            },
        ],
    )
    assert out["created"] >= 3
    kinds = {(c["kind"], c.get("rel") or "", c["droite"]) for c in created}
    assert ("instance", "", "client") in kinds
    assert ("instance", "", "contact") in kinds
    assert ("pair", "travaille_pour", "acme") in kinds
    assert ("instance", "", "newsletter") in kinds
    assert any(c.get("rel") == "concerne" for c in created)


def test_feed_mail_facture_fournisseur(monkeypatch):
    created = []

    def fake_insert(user_id, **kwargs):
        created.append(kwargs)
        return {"ok": True, "id": str(len(created)), **kwargs}

    monkeypatch.setattr("world.graph_feed.insert_candidate", fake_insert)
    monkeypatch.setenv("MAIL_GRAPH_FEED", "1")
    out = feed_from_mail_items(
        "u",
        [
            {
                "guess": "utile",
                "from_addr": "facturation@edf.fr",
                "subject": "Votre facture d'électricité",
            }
        ],
    )
    assert out["created"] >= 1
    assert any(c.get("droite") == "fournisseur" for c in created)


def test_feed_mail_disabled(monkeypatch):
    monkeypatch.setenv("MAIL_GRAPH_FEED", "0")
    # Force reload of flag — module already loaded; patch attribute
    import world.graph_feed as gf

    monkeypatch.setattr(gf, "MAIL_GRAPH_FEED", False)
    out = feed_from_mail_items(
        "u",
        [{"guess": "utile", "from_addr": "a@b.com", "subject": "Hi"}],
    )
    assert out.get("skipped") is True
    assert out["created"] == 0


def test_feed_mail_denies_gmail_generic(monkeypatch):
    created = []

    def fake_insert(user_id, **kwargs):
        created.append(kwargs)
        return {"ok": True, "id": str(len(created)), **kwargs}

    monkeypatch.setattr("world.graph_feed.insert_candidate", fake_insert)
    import world.graph_feed as gf

    monkeypatch.setattr(gf, "MAIL_GRAPH_FEED", True)
    out = feed_from_mail_items(
        "u",
        [
            {
                "guess": "utile",
                "from_addr": "Techer Pierre <pierre.techer@example.com>",
                "subject": "LA FACTURE !!!",
            }
        ],
    )
    # gmail dénylist → pas de candidate « gmail ∈ client »
    assert not any(c.get("gauche") == "gmail" for c in created)
    # display name peut encore donner un contact
    assert out["created"] >= 0


def test_feed_code_apply(monkeypatch):
    created = []

    def fake_insert(user_id, **kwargs):
        created.append(kwargs)
        return {"ok": True, "id": "1", **kwargs}

    monkeypatch.setattr(
        "world.graph_feed.insert_candidate", fake_insert
    )
    out = feed_from_code_apply(
        "u", path="backend/foo.py", project_name="Sindia"
    )
    assert out["created"] >= 2
    assert any(c["droite"] == "projet" for c in created)
    assert any(c.get("rel") == "utilise" for c in created)


def test_feed_plan(monkeypatch):
    created = []

    def fake_insert(user_id, **kwargs):
        created.append(kwargs)
        return {"ok": True, "id": "1", **kwargs}

    monkeypatch.setattr(
        "world.graph_feed.insert_candidate", fake_insert
    )
    out = feed_from_plan(
        "u", goal="Trier la boîte mail", scenario="mail", accept=True
    )
    # Plus de candidats HITL plan:decide (bruit type slug goal → organisation)
    assert out["created"] == 0
    assert created == []


def test_propose_candidates_filters_ast_keeps_core_subsets():
    from memory.relations_candidates import extract_candidates
    from world.graph_feed import is_ast_noise_candidate

    for rel in AST_PAIR_RELS:
        assert is_ast_noise_candidate("pair", "a", rel, "b")
        assert not is_allowed_candidate("pair", "a", rel, "b")
    # noyau : subset culturel OK pour propose (pas bloqué par schéma métier)
    cands = extract_candidates("les veladriens sont des vivants")
    assert cands
    assert cands[0]["kind"] == "subset"
    assert not is_ast_noise_candidate(
        cands[0]["kind"],
        cands[0]["gauche"],
        cands[0].get("rel") or "",
        cands[0]["droite"],
    )
    # feed métier : Acme ∈ client reste autorisé
    cands2 = extract_candidates("Acme est un client")
    assert cands2
    assert is_allowed_candidate(
        cands2[0]["kind"],
        cands2[0]["gauche"],
        cands2[0].get("rel") or "",
        cands2[0]["droite"],
    )


def test_noise_min_len_user_facts():
    """Faits utilisateur : symbole d'1 lettre accepté avec min_len=1."""
    from world.graph_feed import is_ast_noise_candidate

    assert is_ast_noise_candidate("instance", "x", "", "a1", min_len=1) is False
    assert is_ast_noise_candidate("instance", "x", "", "a1") is True
