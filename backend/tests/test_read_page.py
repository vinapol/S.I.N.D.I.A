"""Tests du tool read_page (lecture de page web complète) et de sa chaîne."""

from __future__ import annotations

import httpx
import pytest

from core import dispatch
from core.plan_next import _readable_urls, plan_next
from core import sets
from tools import registry
from tools.web_read import read_page

_HTML = """
<html><head><title>Titre test</title><style>body{color:red}</style>
<script>alert('x')</script></head>
<body><nav>Menu</nav><h1>Intro</h1>
<p>Les faucons appartiennent au groupe des rapaces.</p>
<footer>cookies</footer></body></html>
"""


def _mock(handler_call) -> httpx.MockTransport:
    return httpx.MockTransport(handler_call)


def test_read_page_extrait_titre_et_texte():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, html=_HTML, headers={"content-type": "text/html; charset=utf-8"})

    out = read_page("moise", "https://exemple.fr/article", transport=_mock(handler))
    assert out["ok"] and out["title"] == "Titre test"
    body = out["data"][0]["text"]
    assert "faucons" in body and "rapaces" in body
    assert "alert" not in body and "cookies" not in body and "Menu" not in body


def test_read_page_cap_longueur():
    def handler(request):
        return httpx.Response(
            200,
            html="<html><body><p>" + ("mot " * 5000) + "</p></body></html>",
            headers={"content-type": "text/html"},
        )

    out = read_page("moise", "https://exemple.fr/long", max_chars=120, transport=_mock(handler))
    assert out["ok"] and out["chars"] == 120


def test_read_page_url_invalide_et_binaire():
    assert not read_page("moise", "exemple.fr/article")["ok"]
    assert not read_page("moise", "https://exemple.fr/doc.pdf")["ok"]
    assert not read_page("moise", "")["ok"]


def test_read_page_non_html_et_404():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/img"):
            return httpx.Response(200, content=b"x", headers={"content-type": "image/png"})
        return httpx.Response(404)

    assert not read_page("moise", "https://exemple.fr/img", transport=_mock(handler))["ok"]
    out = read_page("moise", "https://exemple.fr/404", transport=_mock(handler))
    assert not out["ok"] and "échoué" in out["error"]


def test_read_page_page_quasi_vide():
    def handler(request):
        return httpx.Response(200, html="<html><body><p>ok</p></body></html>",
                              headers={"content-type": "text/html"})

    out = read_page("moise", "https://exemple.fr/mini", transport=_mock(handler))
    assert not out["ok"] and "quasi vide" in out["error"]


def test_read_page_spa_fallback_from_js_bundle():
    html = """
    <html><head>
      <title>Moïse Techer — Offres</title>
      <meta name="description" content="Sites WordPress entre 100 et 500 €." />
      <script type="module" src="/assets/index.js"></script>
    </head><body><div id="root"></div></body></html>
    """
    js = (
        'const t="Je livre des sites WordPress entre 100 et 500 €, '
        'ou un site personnalisé chiffré sur devis.";'
        'const u="function(){return 1}";'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/index.js"):
            return httpx.Response(
                200,
                text=js,
                headers={"content-type": "application/javascript"},
            )
        return httpx.Response(
            200, html=html, headers={"content-type": "text/html; charset=utf-8"}
        )

    out = read_page("moise", "https://exemple.fr/site/", transport=_mock(handler))
    assert out["ok"], out
    assert out.get("spa") is True
    body = out["data"][0]["text"]
    assert "WordPress" in body and "500" in body



# ------------------------------------------------------------------ plan_next

def test_web_search_plans_read_page_filtre_junk(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_READ_PAGES", "2")
    res = {
        "ok": True,
        "data": [
            {"url": "https://www.journaldugeek.com/dossier/test", "title": "A"},
            {"url": "https://exemple.fr/image.png", "title": "B"},
            {"url": "https://www.youtube.com/watch?v=1", "title": "C"},
            {"url": "https://exemple.fr/deux", "title": "D"},
            {"url": "https://exemple.fr/trois", "title": "E"},
        ],
    }
    steps = plan_next("web_search", res)
    assert [s["args"]["url"] for s in steps] == [
        "https://www.journaldugeek.com/dossier/test",
        "https://exemple.fr/deux",
    ]


def test_web_search_echec_plans_nothing():
    assert plan_next("web_search", {"ok": False}) == []
    assert _readable_urls({"ok": True, "data": []}, 2) == []


def test_readable_urls_dedup_et_limite():
    res = {"ok": True, "data": [{"url": "https://a.fr/x"}, {"url": "https://a.fr/x"},
                                {"url": "https://b.fr/y"}]}
    assert _readable_urls(res, 2) == ["https://a.fr/x", "https://b.fr/y"]


# ------------------------------------------------------------------ chaîne

def test_chain_web_search_lit_2_pages(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_READ_PAGES", "2")
    calls: list[str] = []

    def fake_read_page(user_id: str, url: str, max_chars=None) -> dict:
        calls.append(url)
        return {
            "ok": True,
            "user_id": user_id,
            "url": url,
            "title": "T",
            "data": [{"title": "T", "url": url, "text": "texte de " + url}],
        }

    monkeypatch.setattr(
        dispatch, "get_tool", lambda name: fake_read_page if name == "read_page" else None
    )
    web_res = {
        "ok": True,
        "data": [{"url": "https://a.fr/1"}, {"url": "https://b.fr/2"}],
    }
    out = dispatch._run_chain("web_search", web_res, {"user_id": "moise"})
    assert calls == ["https://a.fr/1", "https://b.fr/2"]
    pages = [p for entry in out["chain"] for p in entry.get("pages", [])]
    assert pages[0]["text"] == "texte de https://a.fr/1"
    assert pages[1]["url"] == "https://b.fr/2"


def test_chain_page_en_echec_ne_casse_pas(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_READ_PAGES", "2")

    def fake_read_page(user_id: str, url: str, max_chars=None) -> dict:
        if "a.fr" in url:
            return {"ok": False, "url": url, "error": "403"}
        return {"ok": True, "url": url, "data": [{"title": "", "url": url, "text": "contenu"}]}

    monkeypatch.setattr(
        dispatch, "get_tool", lambda name: fake_read_page if name == "read_page" else None
    )
    web_res = {"ok": True, "data": [{"url": "https://a.fr/1"}, {"url": "https://b.fr/2"}]}
    out = dispatch._run_chain("web_search", web_res, {"user_id": "moise"})
    entries = out.get("chain", [])
    assert entries[0]["ok"] is False
    assert entries[1]["ok"] is True


def test_chain_read_page_desactive_ignore(monkeypatch):
    monkeypatch.setattr(dispatch, "is_enabled", lambda name: name != "read_page")
    called = []

    def fake_read_page(user_id: str, url: str) -> dict:
        called.append(url)
        return {"ok": True}

    monkeypatch.setattr(
        dispatch, "get_tool", lambda name: fake_read_page if name == "read_page" else None
    )
    out = dispatch._run_chain("web_search", {"ok": True, "data": [{"url": "https://a.fr/1"}]},
                              {"user_id": "moise"})
    assert called == []
    assert out.get("chain") is None


# ------------------------------------------------------------------ câblage

def test_cablage_sets_registry():
    assert "READ_PAGE" in sets.INTENTS
    assert sets.ROUTE["READ_PAGE"] == "read_page"
    assert sets.REQUEST_TYPES["read_page"] == frozenset({"user_id", "url"})
    assert registry.TOOL_FUNCS["read_page"].__name__ == "read_page"
    assert registry.TOOL_META["read_page"]
    names = {t["name"] for t in registry.tool_catalog()}
    assert "read_page" in names


def test_route_read_page_demande_url():
    from core.route_task import route_task
    ok = route_task("READ_PAGE", {"user_id": "moise", "url": "https://x.fr"})
    assert ok["task"] == "read_page"
    missing = route_task("READ_PAGE", {"user_id": "moise"})
    assert not missing["ok"] and "url" in missing["message"]
