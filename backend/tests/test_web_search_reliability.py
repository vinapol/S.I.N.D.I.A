"""Robustesse web_search : cache, budget, rate-limit, disjoncteur, région.

Aucun appel réseau : backends et horloge sont simulés.
"""

from __future__ import annotations

from tools import web_search as ws


class _FakeResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _Clock:
    def __init__(self, start: float = 1_000.0):
        self.t = start

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += max(0.0, seconds)


def _install_clock(monkeypatch, clock: _Clock | None = None) -> _Clock:
    clock = clock or _Clock()
    monkeypatch.setattr(ws.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(ws, "_sleep", clock.sleep)
    return clock


class _ScriptedDDGS:
    def __init__(self, calls: list, rows=None, error: Exception | None = None):
        self._calls = calls
        self._rows = rows if rows is not None else [
            {"title": "A", "href": "https://a.example", "body": "x"}
        ]
        self._error = error
        self.regions: list[str] = []

    def text(self, query, max_results=5, backend=None, **kwargs):
        self._calls.append(backend or "default")
        self.regions.append(kwargs.get("region"))
        if self._error is not None:
            raise self._error
        return list(self._rows)


def test_cache_hits_normalized_query(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_CACHE_TTL", "60")
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    calls: list[str] = []
    monkeypatch.setattr(ws, "DDGS", lambda: _ScriptedDDGS(calls))
    ws.reset_runtime_state()

    first = ws.web_search("moise", "Cache Query Alpha", skip_rewrite=True)
    second = ws.web_search("moise", "  cache   query alpha ", skip_rewrite=True)
    assert first["ok"] and second["ok"]
    assert first["data"][0]["url"] == "https://a.example"
    assert calls == ["yahoo"]
    assert second.get("cached") is True
    assert second["backend"] == "yahoo"


def test_cache_expires(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_CACHE_TTL", "30")
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    clock = _install_clock(monkeypatch)
    calls: list[str] = []
    monkeypatch.setattr(ws, "DDGS", lambda: _ScriptedDDGS(calls))
    ws.reset_runtime_state()

    ws.web_search("moise", "cache-expire-probe", skip_rewrite=True)
    clock.t += 31
    ws.web_search("moise", "cache-expire-probe", skip_rewrite=True)
    assert calls == ["yahoo", "yahoo"]


def test_min_interval_waits(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_CACHE_TTL", "0")
    monkeypatch.setenv("WEB_SEARCH_MIN_INTERVAL_S", "2")
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    clock = _install_clock(monkeypatch)
    calls: list[str] = []
    monkeypatch.setattr(ws, "DDGS", lambda: _ScriptedDDGS(calls))
    ws.reset_runtime_state()
    before = clock.t
    ws.web_search("moise", "interval-a", skip_rewrite=True)
    ws.web_search("moise", "interval-b", skip_rewrite=True)
    assert calls == ["yahoo", "yahoo"]
    assert clock.t - before >= 2


def test_budget_stops_fallback_chain(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_BUDGET_S", "1")
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo,bing,mojeek")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    monkeypatch.setenv("WEB_SEARCH_CACHE_TTL", "0")
    clock = _install_clock(monkeypatch)
    calls: list[str] = []

    class Slow:
        def text(self, query, max_results=5, backend=None, **kwargs):
            calls.append(backend)
            clock.sleep(0.6)
            return []

    monkeypatch.setattr(ws, "DDGS", Slow)
    ws.reset_runtime_state()
    out = ws.web_search("moise", "budget-probe-unique-token", skip_rewrite=True)
    assert calls == ["yahoo", "bing"]
    assert "mojeek" not in calls
    assert out["ok"] is True
    assert out["empty"] is True
    assert out["empty_reason"] == "budget"
    assert any(item["reason"] == "budget" for item in out.get("skipped") or [])


def test_rate_limit_distinct_from_genuine_empty(monkeypatch):
    monkeypatch.setenv("SERPER_API_KEY", "serper-key")
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "1")
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo")
    monkeypatch.setenv("WEB_SEARCH_CACHE_TTL", "0")
    posts = {"n": 0}

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            posts["n"] += 1
            return _FakeResp(429, {})

        def get(self, *a, **k):
            return _FakeResp(429, {})

    monkeypatch.setattr(ws.httpx, "Client", lambda **k: Client())
    calls: list[str] = []
    monkeypatch.setattr(
        ws,
        "DDGS",
        lambda: _ScriptedDDGS(calls, error=RuntimeError("No results found.")),
    )
    ws.reset_runtime_state()
    transient = ws.web_search("moise", "transient-probe-xyz", skip_rewrite=True)
    assert transient["ok"] is True
    assert transient["empty"] is True
    assert transient["empty_reason"] == "transient"
    assert transient.get("can_retry") is True
    assert "429" in (transient.get("provider_errors") or {}).get("serper", "")
    assert posts["n"] >= 2  # 429 retenté, pas confondu avec un vide
    assert calls  # on enchaîne quand même le backend suivant

    class EmptyClient(Client):
        def post(self, *a, **k):
            posts["empty"] = posts.get("empty", 0) + 1
            return _FakeResp(200, {"organic": []})

    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    monkeypatch.setattr(ws.httpx, "Client", lambda **k: EmptyClient())
    monkeypatch.setattr(ws, "_search_ddgs", lambda q, n: [])
    ws.reset_runtime_state()
    genuine = ws.web_search("moise", "genuine-empty-probe", skip_rewrite=True)
    assert genuine["ok"] is True
    assert genuine["empty_reason"] == "no_hits"
    assert posts["empty"] == 1  # vide authentique : pas de nouvel essai


def test_circuit_breaker_skips_backend(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_BREAKER_FAILS", "2")
    monkeypatch.setenv("WEB_SEARCH_BREAKER_COOLDOWN_S", "60")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    monkeypatch.setenv("WEB_SEARCH_CACHE_TTL", "0")
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo")
    calls: list[str] = []
    monkeypatch.setattr(
        ws,
        "DDGS",
        lambda: _ScriptedDDGS(calls, error=RuntimeError("No results found.")),
    )
    ws.reset_runtime_state()
    ws.web_search("moise", "circuit-probe-1", skip_rewrite=True)
    ws.web_search("moise", "circuit-probe-2", skip_rewrite=True)
    skipped = ws.web_search("moise", "circuit-probe-3", skip_rewrite=True)
    assert calls == ["yahoo", "yahoo"]
    assert skipped["empty_reason"] == "transient"
    assert any(
        item["backend"] == "yahoo" and item["reason"] == "circuit_ouvert"
        for item in skipped.get("skipped") or []
    )


def test_backoff_exponential_with_jitter(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_RETRY_BASE_S", "0.2")
    monkeypatch.setenv("WEB_SEARCH_RETRY_MAX_S", "2")
    monkeypatch.setattr(ws.random, "uniform", lambda a, b: 0.0)
    assert ws._backoff(0) == 0.2
    assert ws._backoff(1) == 0.4
    monkeypatch.setattr(ws.random, "uniform", lambda a, b: 0.25)
    assert abs(ws._backoff(0) - 0.25) < 1e-9


def test_year_entity_kept_operator_stripped():
    kept = ws._query_variants("élections législatives 2027")
    assert kept and all("2027" in variant for variant in kept)
    stripped = ws._query_variants("Ollama local LLM after:2024")
    assert "2024" in stripped[0]
    assert any("2024" not in variant for variant in stripped[1:])


def test_english_query_uses_us_region(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    monkeypatch.delenv("WEB_SEARCH_REGION", raising=False)
    monkeypatch.delenv("WEB_SEARCH_REGION_EN", raising=False)
    monkeypatch.delenv("WEB_SEARCH_REGION_FROM_LANG", raising=False)
    calls: list[str] = []
    engine = _ScriptedDDGS(calls)
    monkeypatch.setattr(ws, "DDGS", lambda: engine)
    ws.reset_runtime_state()
    out = ws.web_search(
        "moise",
        "where to find the latest ollama release",
        skip_rewrite=True,
    )
    assert out["ok"]
    assert out["language"] == "en"
    assert out["region"] == "us-en"
    assert engine.regions == ["us-en"]


def test_log_names_backend_and_skips(monkeypatch, caplog):
    import logging

    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("WEB_SEARCH_DDGS_BACKENDS", "yahoo")
    monkeypatch.setenv("WEB_SEARCH_RETRIES", "0")
    calls: list[str] = []
    monkeypatch.setattr(ws, "DDGS", lambda: _ScriptedDDGS(calls))
    ws.reset_runtime_state()
    with caplog.at_level(logging.INFO, logger="sindia.web_search"):
        out = ws.web_search("moise", "log-probe-ollama", skip_rewrite=True)
    assert out["backend"] == "yahoo"
    text = caplog.text
    assert "yahoo" in text
    assert "ignor" in text
