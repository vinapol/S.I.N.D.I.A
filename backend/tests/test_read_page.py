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


def _pdf_bytes(text: str) -> bytes:
    from io import BytesIO

    from reportlab.pdfgen import canvas

    buf = BytesIO()
    pdf = canvas.Canvas(buf)
    pdf.drawString(72, 720, text)
    pdf.save()
    return buf.getvalue()


def test_read_page_pdf():
    payload = _pdf_bytes("Bulletin Meteo France tempete sur la facade atlantique")

    def handler(request: httpx.Request) -> httpx.Response:
        assert "SINDIA" not in request.headers.get("user-agent", "")
        assert "Mozilla" in request.headers.get("user-agent", "")
        return httpx.Response(
            200,
            content=payload,
            headers={"content-type": "application/pdf"},
        )

    out = read_page("moise", "https://exemple.fr/bulletin.pdf", transport=_mock(handler))
    assert out["ok"], out
    assert out.get("extractor") == "pdf"
    assert "Meteo" in out["data"][0]["text"]


def test_read_page_pdf_trop_volumineux(monkeypatch):
    monkeypatch.setenv("READ_PAGE_MAX_PDF_BYTES", "32")
    payload = _pdf_bytes("Bulletin beaucoup trop long pour la limite")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=payload,
            headers={"content-type": "application/pdf"},
        )

    out = read_page("moise", "https://exemple.fr/gros.pdf", transport=_mock(handler))
    assert not out["ok"]
    assert "volumineux" in out["error"]


def test_trafilatura_primary(monkeypatch):
    import trafilatura

    monkeypatch.setattr(
        trafilatura,
        "extract",
        lambda *a, **k: "Contenu principal extrait par trafilatura. " * 4,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            html="<html><body><p>BRUIT DE TETE inutile</p><p>pas ce texte</p></body></html>",
            headers={"content-type": "text/html"},
        )

    out = read_page("moise", "https://exemple.fr/article", transport=_mock(handler))
    assert out["ok"], out
    assert out.get("extractor") == "trafilatura"
    assert "trafilatura" in out["data"][0]["text"]
    assert "BRUIT" not in out["data"][0]["text"]


def test_trafilatura_fallback_lxml(monkeypatch):
    import trafilatura

    monkeypatch.setattr(trafilatura, "extract", lambda *a, **k: "")
    html = """<html><head><title>Météo</title></head>
    <body><nav>Menu lateral</nav>
    <article><p>Vigilance orange vent violent sur la Bretagne ce soir.</p></article>
    </body></html>"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, html=html, headers={"content-type": "text/html"})

    out = read_page("moise", "https://meteofrance.fr/vigilance", transport=_mock(handler))
    assert out["ok"], out
    assert out.get("extractor") == "lxml"
    assert "Bretagne" in out["data"][0]["text"]
    assert "lateral" not in out["data"][0]["text"].lower()


def test_read_page_retries_503(monkeypatch):
    monkeypatch.setattr("tools.web_read._sleep", lambda s: None)
    hits = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        hits["n"] += 1
        if hits["n"] == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(
            200, html=_HTML, headers={"content-type": "text/html; charset=utf-8"}
        )

    out = read_page("moise", "https://exemple.fr/article", transport=_mock(handler))
    assert out["ok"], out
    assert hits["n"] == 2


def test_read_page_user_agent_configurable(monkeypatch):
    monkeypatch.setenv("READ_PAGE_USER_AGENT", "NavigateurTest/9.0")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers.get("user-agent")
        return httpx.Response(
            200, html=_HTML, headers={"content-type": "text/html; charset=utf-8"}
        )

    out = read_page("moise", "https://exemple.fr/article", transport=_mock(handler))
    assert out["ok"]
    assert seen["ua"] == "NavigateurTest/9.0"


def test_pdf_url_planifiee(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_READ_PAGES", "1")
    steps = plan_next(
        "web_search",
        {"ok": True, "data": [{"url": "https://exemple.fr/bulletin.pdf"}]},
    )
    assert steps and steps[0]["args"]["url"].endswith(".pdf")


def test_read_page_url_invalide_et_binaire():
    assert not read_page("moise", "exemple.fr/article")["ok"]
    assert not read_page("moise", "https://exemple.fr/photo.png")["ok"]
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
