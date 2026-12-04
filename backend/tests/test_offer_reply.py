"""Rédaction d'offre — LLM ancré sur le graphe."""

from world.offer_reply import compose_offer_reply, gather_offer_evidence, is_write_reply


def test_is_write_reply():
    assert is_write_reply("écris une réponse profil techer")
    assert is_write_reply(
        "génère une réponse pour cette offre en tant que techer jean sébastien"
    )
    assert not is_write_reply("salut ça va")


def test_voice_ok_rejects_sindia_and_wrong_greeting():
    from world.offer_reply import _fallback_client_reply, _voice_ok

    assert _voice_ok(
        "Bonjour,\n\nJe suis Jean-Sébastien.\nCordialement,\nJean-Sébastien Techer",
        "Jean-Sébastien Techer",
    )
    assert not _voice_ok(
        "Bonjour Jean Sébastien,\n\nJ'ai trouvé un projet.\nCordialement,\nS.I.N.D.I.A.",
        "Jean-Sébastien Techer",
    )
    assert not _voice_ok(
        "Jean Sébastien sur Codeur.com : intégration d'une landing page. "
        "Votre expertise serait utile. JeanSébTecher",
        "Jean-Sébastien Techer",
    )
    fb = _fallback_client_reply(
        {
            "name": "Jean-Sébastien Techer",
            "org": "JST6",
            "tarifs_url": "https://www.jst6.fr/tarifs/",
        },
        {"tjm_eur": 750, "model": "regie"},
        offer_hint="intégration landing page lovable wordpress",
    )
    assert fb.startswith("Bonjour,")
    assert "Je suis Jean-Sébastien Techer" in fb
    assert "landing" in fb.casefold()
    assert "S.I.N.D.I.A" not in fb


def test_gather_evidence_has_graph_or_matches():
    msg = (
        "Création d'une application web santé avec IA – hébergement HDS\n"
        "écris une réponse qui correspond au profile de techer jean sébastien"
    )
    ev = gather_offer_evidence(msg, user_id="moise")
    assert ev.get("person") == "jean_sebastien_techer"
    assert ev.get("profile", {}).get("name")
    assert ev.get("persona", {}).get("tone_lines")
    assert ev.get("matches") or ev.get("graph_facts")
    clf = ev.get("classification") or {}
    est = ev.get("estimate") or {}
    assert clf.get("commercial_path") == "regie"
    assert clf.get("difficulty") == "high"
    assert est.get("tjm_eur") == 750
    assert est.get("price_min_eur") >= 15000
    assert any("TJM" in g or "estimation" in g for g in (ev.get("graph_facts") or []))


def test_compose_calls_llm_with_graph(monkeypatch):
    msg = (
        "Création d'une application web santé avec IA – hébergement HDS\n"
        "écris une réponse qui correspond au profile de techer jean sébastien"
    )
    captured: dict = {}

    def fake_ollama(messages, **kwargs):
        captured["messages"] = messages
        captured["kwargs"] = kwargs
        blob = "\n".join(m["content"] for m in messages)
        assert "vérifié par le graphe" in blob or "MATCHES" in blob
        assert "FAITS GRAPHE" in blob
        assert "ESTIMATION" in blob
        assert "750" in blob
        assert "PERSONNALITÉ" in blob
        return (
            "Bonjour,\n\nJe suis Jean-Sébastien Techer. Projet Parallel HDS "
            "(vérifié). Portfolio jst6.fr. Régie TJM 750 €/j, étude ~5 j.\n\n"
            "Cordialement,\nJean-Sébastien Techer"
        )

    monkeypatch.setattr("input.ollama_chat.ollama_chat", fake_ollama)
    out = compose_offer_reply(msg, user_id="moise")
    assert out and out["ok"] and out.get("graph_grounded")
    assert out.get("deterministic") is False
    assert out.get("person") == "jean_sebastien_techer"
    assert out.get("estimate", {}).get("tjm_eur") == 750
    assert "Techer" in out["reply"]
    assert captured.get("messages")
