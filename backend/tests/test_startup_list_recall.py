"""Recall graphe : membres d'un ensemble + sites, sans pollution sert_a."""

from world.graph_prior import recall_lines, seed_recall_message, walk_profile_for_message


def test_recall_lines_set_members_and_sites(monkeypatch):
    fake = {
        "instances": {
            ("biolevate", "startup"),
            ("dust", "startup"),
            ("typescript", "competence"),
        },
        "pairs": {
            ("a pour site web", "biolevate", "https://www.biolevate.com/"),
            ("a pour site web", "dust", "https://dust.tt/"),
            ("sert_a", "typescript", "startup"),
        },
        "subsets": set(),
        "rules": set(),
        "negatives": set(),
    }
    monkeypatch.setattr("world.graph_prior.get_graph", lambda _uid: fake)
    monkeypatch.setattr(
        "world.graph_prior.walk_profile_for_message",
        lambda *_a, **_k: [],
    )

    rows = recall_lines(
        "moise",
        "Liste les startups et leur site web",
        limit=20,
    )
    texts = " | ".join(r["content"] for r in rows)
    assert "biolevate ∈ startup" in texts.casefold() or "biolevate" in texts.casefold()
    assert "biolevate.com" in texts.casefold()
    # skill→thème exclu si la compétence n'est pas dans la requête
    assert "typescript —sert_a" not in texts.casefold()
    first = " ".join(r["content"] for r in rows[:6]).casefold()
    assert "biolevate" in first or "dust" in first


def test_walk_profile_no_reverse_sert_a(monkeypatch):
    fake = {
        "instances": {("biolevate", "startup")},
        "pairs": {
            ("sert_a", "typescript", "startup"),
            ("porte_sur", "sindia", "startup"),
            ("construit", "moise", "sindia"),
        },
        "subsets": set(),
        "rules": set(),
        "negatives": set(),
    }
    monkeypatch.setattr("world.graph_prior.get_graph", lambda _uid: fake)
    monkeypatch.setattr(
        "world.graph_prior.themes_from_text",
        lambda _m: ["startup"],
        raising=False,
    )
    # themes_from_text is imported inside walk — patch portfolio module
    import world.portfolio_graph as pg

    monkeypatch.setattr(pg, "themes_from_text", lambda _m: ["startup"])

    rows = walk_profile_for_message(
        "moise",
        "quelles startups tu connais",
        limit=12,
    )
    blob = " | ".join(r["content"] for r in rows).casefold()
    assert "typescript —sert_a→ startup" not in blob


def test_recall_lines_products_expand_to_startups(monkeypatch):
    fake = {
        "instances": {
            ("dydu", "startup"),
            ("dust", "startup"),
        },
        "pairs": {
            ("a_pour_produit", "dydu", "callbot_chatbot"),
            ("a pour site web", "dydu", "https://www.dydu.ai/"),
            ("sert_a", "typescript", "startup"),
        },
        "subsets": set(),
        "rules": set(),
        "negatives": set(),
    }
    monkeypatch.setattr("world.graph_prior.get_graph", lambda _uid: fake)
    monkeypatch.setattr(
        "world.graph_prior.walk_profile_for_message",
        lambda *_a, **_k: [],
    )

    rows = recall_lines("moise", "parles moi de leur produits", limit=20)
    texts = " | ".join(r["content"] for r in rows).casefold()
    assert "dydu" in texts
    assert "a_pour_produit" in texts or "callbot" in texts
    assert "typescript —sert_a" not in texts


def test_seed_recall_message_anaphora_history():
    seeded = seed_recall_message(
        "parles moi de leur produits",
        history=[
            {"role": "user", "content": "parles moi des startups"},
            {
                "role": "assistant",
                "content": "Je connais dydu ∈ startup et dust ∈ startup.",
            },
        ],
    )
    low = seeded.casefold()
    assert "startup" in low
    assert "dydu" in low or "produit" in low


def test_seed_recall_skips_denial_turns():
    seeded = seed_recall_message(
        "parles moi de leur produits",
        history=[
            {
                "role": "assistant",
                "content": "biolevate ∈ startup — a pour site web → https://www.biolevate.com/",
            },
            {
                "role": "assistant",
                "content": "Je ne sais rien de leurs produits. Si tu veux, je peux aller voir sur leurs sites.",
            },
        ],
    )
    low = seeded.casefold()
    assert "biolevate" in low
    assert "je ne sais rien" not in low
