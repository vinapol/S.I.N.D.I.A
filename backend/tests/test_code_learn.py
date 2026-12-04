"""Apprentissage code — extract symboles + poids ∈ outil/module/projet/pattern."""

from __future__ import annotations

from world import code_learn as cl


def test_extract_from_path_and_message():
    items = cl.extract_important(
        message="Ajoute un handler FastAPI pour auth JWT",
        path="backend/session/auth_jwt.py",
        project_name="sindia",
    )
    by_set = {(i["symbol"], i["set_name"]) for i in items}
    assert ("sindia", "projet") in by_set
    assert ("python", "outil") in by_set
    assert ("auth_jwt", "module") in by_set
    # patterns from message
    assert any(i["set_name"] == "pattern" and "fastapi" in i["symbol"] for i in items)
    assert all(i["set_name"] in cl.CODE_SETS for i in items)
    assert len(items) <= cl.MAX_SYMBOLS
    # stopwords / noise
    assert not any(i["symbol"] in ("ajoute", "pour", "def") for i in items)


def test_is_noise_symbol():
    assert cl.is_noise_symbol("def")
    assert cl.is_noise_symbol("import")
    assert cl.is_noise_symbol("src")
    assert cl.is_noise_symbol("123")
    assert not cl.is_noise_symbol("fastapi")
    assert not cl.is_noise_symbol("neo4j")


def test_learn_success_and_failure(monkeypatch):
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

    monkeypatch.setattr(cl, "bump_instance", fake_bump)

    items = [
        {"symbol": "python", "set_name": "outil"},
        {"symbol": "auth_jwt", "set_name": "module"},
    ]
    out = cl.learn_from_success("u", items)
    assert out["ok"]
    assert ("python", "outil", cl.DELTA_SUCCESS) in bumps
    assert ("auth_jwt", "module", cl.DELTA_SUCCESS) in bumps

    bumps.clear()
    out = cl.learn_from_failure("u", items)
    assert out["ok"]
    assert ("python", "outil", cl.DELTA_ERROR) in bumps
    assert ("auth_jwt", "module", cl.DELTA_ERROR) in bumps


def test_learn_from_context(monkeypatch):
    bumps: list[tuple] = []

    def fake_bump(user_id, element, set_name, delta):
        bumps.append((element, set_name, delta))
        return {"ok": True, "element": element, "set_name": set_name, "delta": delta}

    monkeypatch.setattr(cl, "CODE_LEARN_ACTIVE", True)
    monkeypatch.setattr(cl, "bump_instance", fake_bump)

    out = cl.learn_from_context(
        "u",
        ok=True,
        message="wire Redis cache",
        path="backend/cache/redis_client.py",
        project_name="sindia",
    )
    assert out["ok"]
    assert out["items"]
    assert any(b[2] == cl.DELTA_SUCCESS for b in bumps)
    assert any(b[0] == "python" and b[1] == "outil" for b in bumps)

    bumps.clear()
    out = cl.learn_from_context(
        "u",
        ok=False,
        message="wire Redis cache",
        path="backend/cache/redis_client.py",
        project_name="sindia",
    )
    assert any(b[2] == cl.DELTA_ERROR for b in bumps)


def test_score_from_weights(monkeypatch):
    weights = {
        ("python", "outil"): 2.0,
        ("jwt", "pattern"): 1.5,
    }

    def fake_get(user_id, element, set_name):
        return weights.get((element, set_name))

    monkeypatch.setattr(cl, "get_instance_poids", fake_get)
    items = [
        {"symbol": "python", "set_name": "outil"},
        {"symbol": "jwt", "set_name": "pattern"},
        {"symbol": "unknown", "set_name": "module"},
    ]
    sw = cl.score_from_weights("u", items)
    assert sw["total"] == 3.5
    assert sw["by_set"]["outil"] == 2.0
    assert sw["by_set"]["pattern"] == 1.5
    assert any("python∈outil" in r for r in sw["reasons"])
    assert sw["lines"]
