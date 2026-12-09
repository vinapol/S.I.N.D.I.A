"""Personnalité d'écriture générique ancrée au graphe."""

from world.persona_graph import (
    JS,
    ME,
    SINDIA,
    load_sindia_persona,
    load_writing_persona,
    persona_prompt_block,
    resolve_writing_person,
    seed_persona_graph,
    sindia_persona_prompt_block,
)


def test_resolve_writing_person():
    assert resolve_writing_person("écris une réponse profil techer") == ME
    assert resolve_writing_person("écris une réponse jean sébastien") == JS
    assert resolve_writing_person("écris une réponse à mon nom") == ME
    assert resolve_writing_person("écris une réponse profil moïse") == ME
    assert resolve_writing_person("écris une réponse") == ME


def test_seed_and_load_persona(monkeypatch):
    pairs: set[tuple] = set()
    instances: set[tuple] = set()

    def fake_subset(uid, a, b):
        return {"ok": True}

    def fake_relation(uid, rel, dom, cod):
        return {"ok": True}

    def fake_instance(uid, el, st):
        instances.add((el, st))
        return {"ok": True}

    def fake_pair(uid, rel, a, b):
        pairs.add((rel, a, b))
        return {"ok": True}

    monkeypatch.setattr("tools.inference_tools.assert_subset", fake_subset)
    monkeypatch.setattr("tools.inference_tools.assert_relation", fake_relation)
    monkeypatch.setattr("tools.inference_tools.assert_instance", fake_instance)
    monkeypatch.setattr("tools.inference_tools.assert_pair", fake_pair)

    out = seed_persona_graph("moise")
    assert out["ok"]
    assert JS not in out["persons"]
    assert not any(p[1] == JS for p in pairs)
    assert ("a_pour_trait", ME, "clair") in pairs
    assert ("a_pour_trait", SINDIA, "oral_jarvis") in pairs
    assert ("a_pour_trait", SINDIA, "tutoiement") in pairs
    assert ("assiste", SINDIA, ME) in pairs
    assert (SINDIA, "assistant") in instances

    def fake_get_graph(uid):
        return {"pairs": pairs, "instances": instances}

    monkeypatch.setattr("core.relations_store.get_graph", fake_get_graph)
    persona = load_writing_persona("moise", ME)
    assert persona["source"] == "graph"
    assert "clair" in persona["traits"]
    block = persona_prompt_block(persona)
    assert "Jean-Sébastien" not in block
    assert "PERSONNALITÉ" in block
    assert persona["tone_lines"]

    sindia = load_sindia_persona("moise")
    assert sindia["source"] == "graph"
    assert "oral_jarvis" in sindia["traits"]
    assert "tutoiement" in sindia["traits"]
    sblock = sindia_persona_prompt_block(sindia)
    assert "PERSONNALITÉ SINDIA" in sblock
    assert "JARVIS" in sblock or "tutoyer" in sblock.casefold()
