"""Rédaction d'offre — LLM ancré sur le graphe (profil Moïse)."""

from world.offer_reply import compose_offer_reply, gather_offer_evidence, is_write_reply


def test_is_write_reply():
    assert is_write_reply("écris une réponse profil moïse")
    assert is_write_reply(
        "génère une réponse pour cette offre en tant que moïse"
    )
    assert not is_write_reply("salut ça va")


def test_voice_ok_rejects_sindia_and_wrong_greeting():
    from world.offer_reply import _fallback_client_reply, _voice_ok

    assert _voice_ok(
        "Bonjour,\n\nJe suis Moïse.\nCordialement,\nMoïse",
        "Moïse",
    )
    assert not _voice_ok(
        "Bonjour Moïse,\n\nJ'ai trouvé un projet.\nCordialement,\nS.I.N.D.I.A.",
        "Moïse",
    )
    assert not _voice_ok(
        "Moïse sur Codeur.com : intégration d'une landing page. "
        "Votre expertise serait utile. SINDIA",
        "Moïse",
    )
    fb = _fallback_client_reply(
        {
            "name": "Moïse",
            "org": "Techer Digital",
            "tarifs_url": None,
        },
        {"tjm_eur": 400, "model": "regie"},
        offer_hint="intégration landing page react",
    )
    assert fb.startswith("Bonjour,")
    assert "Je suis Moïse" in fb
    assert "landing" in fb.casefold()
    assert "jst6" not in fb.casefold()
    assert "S.I.N.D.I.A" not in fb


def test_gather_evidence_has_graph_or_matches():
    msg = (
        "Création d'une application web santé avec IA – hébergement HDS\n"
        "écris une réponse qui correspond au profile de moïse"
    )
    ev = gather_offer_evidence(msg, user_id="moise")
    assert ev.get("person") == "moise"
    assert "jean_sebastien" not in str(ev.get("person") or "")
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
    blob = "\n".join(str(x) for x in (ev.get("matches") or []))
    assert "pictaderm" not in blob.casefold()


def test_compose_calls_llm_with_graph(monkeypatch):
    msg = (
        "Création d'une application web santé avec IA – hébergement HDS\n"
        "écris une réponse qui correspond au profile de moïse"
    )
    captured: dict = {}

    def fake_ollama(messages, **kwargs):
        captured["messages"] = messages
        captured["kwargs"] = kwargs
        user_blob = "\n".join(
            m["content"] for m in messages if m.get("role") == "user"
        )
        assert "FAITS GRAPHE" in user_blob
        assert "ESTIMATION" in user_blob
        assert "Jean-Sébastien" not in user_blob
        assert "pictaderm" not in user_blob.casefold()
        assert "jst6.fr" not in user_blob.casefold()
        return (
            "Bonjour,\n\nJe suis Moïse. Projet Wasto "
            "(vérifié). Régie TJM 750 €/j, étude ~5 j.\n\n"
            "Cordialement,\nMoïse"
        )

    monkeypatch.setattr("input.ollama_chat.ollama_chat", fake_ollama)
    out = compose_offer_reply(msg, user_id="moise")
    assert out and out["ok"] and out.get("graph_grounded")
    assert out.get("deterministic") is False
    assert out.get("person") == "moise"
    assert out.get("estimate", {}).get("tjm_eur") == 750
    assert "Moïse" in out["reply"]
    assert "Jean-Sébastien" not in out["reply"]
    assert captured.get("messages")
