"""web_search — Serper / Brave primary + DDG fallback + rewrite."""

from __future__ import annotations

from tools import web_search as ws


class _FakeResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, resp: _FakeResp):
        self._resp = resp

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, *a, **k):
        return self._resp

    def post(self, *a, **k):
        return self._resp


def test_serper_primary(monkeypatch):
    monkeypatch.setenv("SERPER_API_KEY", "serper-key")
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    payload = {
        "organic": [
            {
                "title": "Malt",
                "link": "https://www.malt.fr",
                "snippet": "Freelance IT",
            }
        ]
    }
    monkeypatch.setattr(
        ws.httpx,
        "Client",
        lambda **k: _FakeClient(_FakeResp(200, payload)),
    )

    def boom(*a, **k):
        raise AssertionError("DDG/Brave ne doivent pas être appelés")

    monkeypatch.setattr(ws, "_search_ddgs", boom)
    monkeypatch.setattr(ws, "_search_brave", boom)
    out = ws.web_search("moise", "plateformes freelance", skip_rewrite=True)
    assert out["ok"]
    assert out["provider"] == "serper"
    assert out["data"][0]["url"] == "https://www.malt.fr"


def test_brave_primary(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("BRAVE_API_KEY", "test-key")
    payload = {
        "web": {
            "results": [
                {
                    "title": "Malt",
                    "url": "https://www.malt.fr",
                    "description": "Freelance IT",
                }
            ]
        }
    }
    monkeypatch.setattr(
        ws.httpx,
        "Client",
        lambda **k: _FakeClient(_FakeResp(200, payload)),
    )

    def boom(*a, **k):
        raise AssertionError("DDG ne doit pas être appelé")

    monkeypatch.setattr(ws, "_search_ddgs", boom)
    out = ws.web_search("moise", "plateformes freelance", skip_rewrite=True)
    assert out["ok"]
    assert out["provider"] == "brave"
    assert out["data"][0]["url"] == "https://www.malt.fr"
    assert out["query_raw"] == "plateformes freelance"


def test_brave_fail_falls_back_ddgs(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("BRAVE_API_KEY", "test-key")

    def fail_brave(q, n):
        return None, "http_429"

    monkeypatch.setattr(ws, "_search_brave", fail_brave)
    monkeypatch.setattr(
        ws,
        "_search_ddgs",
        lambda q, n: [
            {"title": "DDG", "url": "https://ddg.example", "snippet": "ok"}
        ],
    )
    out = ws.web_search("moise", "news ollama", skip_rewrite=True)
    assert out["ok"]
    assert out["provider"] == "ddgs"
    assert out.get("brave_error") == "http_429"


def test_no_key_uses_ddgs(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setattr(
        ws,
        "_search_ddgs",
        lambda q, n: [
            {"title": "A", "url": "https://a.example", "snippet": "x"}
        ],
    )
    out = ws.web_search("moise", "test", skip_rewrite=True)
    assert out["ok"]
    assert out["provider"] == "ddgs"


def test_ddgs_tries_backends_until_hit(monkeypatch):
    calls: list[str] = []

    class FakeDDGS:
        def text(self, query, max_results=5, backend=None, **kwargs):
            calls.append(backend or "default")
            if backend == "yahoo":
                raise RuntimeError("No results found.")
            if backend == "bing":
                return [
                    {
                        "title": "OK",
                        "href": "https://example.com",
                        "body": "hit",
                    }
                ]
            return []

    monkeypatch.setattr(ws, "DDGS", FakeDDGS)
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo,bing")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "1")
    rows = ws._search_ddgs("freelance France", 3)
    # « No results found » est transitoire : un essai, puis le backend suivant.
    assert calls == ["yahoo", "yahoo", "bing"]
    assert rows[0]["url"] == "https://example.com"


def test_ddgs_no_results_is_soft_empty(monkeypatch):
    class FakeDDGS:
        def text(self, query, max_results=5, backend=None, **kwargs):
            raise RuntimeError("No results found.")

    monkeypatch.setattr(ws, "DDGS", FakeDDGS)
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo,bing")
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    out = ws.web_search("moise", "zzzz-unlikely-xyz", skip_rewrite=True)
    assert out["ok"] is True
    assert out.get("empty") is True
    assert out["count"] == 0
    assert out["data"] == []


def test_simplify_strips_year_and_retries(monkeypatch):
    seen: list[str] = []

    def fake_ddgs(q, n):
        seen.append(q)
        if "2024" in q or "after:" in q.lower():
            return []
        return [{"title": "Hit", "url": "https://h.example", "snippet": "ok"}]

    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setattr(ws, "_search_ddgs", fake_ddgs)
    out = ws.web_search(
        "moise",
        "Ollama local LLM after:2024",
        skip_rewrite=True,
    )
    assert out["ok"]
    assert out["count"] == 1
    assert len(seen) >= 2
    assert "2024" not in seen[-1]


def test_rewrite_called_by_default(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    called: dict = {}

    def fake_rewrite(message, query=None):
        called["message"] = message
        called["query"] = query
        return "sites prospection freelance IT"

    def fake_ddgs(q, n):
        called["sent"] = q
        return [{"title": "t", "url": "https://t", "snippet": "s"}]

    monkeypatch.setattr(
        "input.search_query.rewrite_search_query", fake_rewrite
    )
    monkeypatch.setattr(ws, "_search_ddgs", fake_ddgs)
    out = ws.web_search(
        "moise",
        "des sites",
        content="Tu peux me chercher des sites de prospection ?",
    )
    assert out["ok"]
    assert called["sent"] == "sites prospection freelance IT"
    assert out["query"] == "sites prospection freelance IT"
    assert "prospection" in (out.get("query_raw") or "")
