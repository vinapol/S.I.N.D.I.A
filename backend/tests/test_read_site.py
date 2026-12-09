"""Crawl same-origin read_site."""

from __future__ import annotations

import httpx

from tools.web_read import read_site

_HOME = """
<html><head><title>Acme AI</title></head>
<body>
<nav>
  <a href="/about">About</a>
  <a href="/product">Product</a>
  <a href="/privacy">Privacy</a>
  <a href="https://twitter.com/acme">Twitter</a>
</nav>
<h1>Acme AI</h1>
<p>We build evidence-grade medical Q&amp;A for regulated teams.</p>
</body></html>
"""

_ABOUT = """
<html><head><title>About Acme</title></head>
<body>
<p>Acme helps clinicians cite sources with traceable evidence pipelines.</p>
<p>Founded in Paris, focused on medtech compliance.</p>
</body></html>
"""

_PRODUCT = """
<html><head><title>Product — Traceable evidence</title></head>
<body>
<p>Our platform turns medical guidelines into asset-governed answers.</p>
<p>Integrations for EHR and audit trails.</p>
</body></html>
"""

_PRIVACY = """
<html><head><title>Privacy</title></head>
<body><p>We sell your data never — legal boilerplate cookies.</p></body></html>
"""


def test_read_site_follows_priority_paths_not_privacy():
    pages = {
        "https://acme.test/": _HOME,
        "https://acme.test/about": _ABOUT,
        "https://acme.test/product": _PRODUCT,
        "https://acme.test/privacy": _PRIVACY,
        "https://acme.test/about-us": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
        "https://acme.test/company": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
        "https://acme.test/products": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
        "https://acme.test/platform": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
        "https://acme.test/solutions": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
        "https://acme.test/pricing": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
        "https://acme.test/fr/about": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
        "https://acme.test/en/about": "<html><body><p>missing soft 404 page not useful enough xx</p></body></html>",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        # normalize trailing slash
        key = u.rstrip("/") + ("/" if u.endswith("/") and u.count("/") == 3 else "")
        html = pages.get(u) or pages.get(u.rstrip("/")) or pages.get(u + "/")
        if not html:
            # try path match
            for k, v in pages.items():
                if request.url.path.rstrip("/") == httpx.URL(k).path.rstrip("/"):
                    html = v
                    break
        if not html:
            return httpx.Response(404, text="nope")
        return httpx.Response(
            200, html=html, headers={"content-type": "text/html; charset=utf-8"}
        )

    out = read_site(
        "moise",
        "https://acme.test/",
        max_pages=4,
        transport=httpx.MockTransport(handler),
    )
    assert out["ok"], out
    assert out.get("site") is True
    assert out.get("pages_read", 0) >= 2
    blob = (out.get("text") or "") + "\n".join(
        str((r or {}).get("text") or "") for r in (out.get("data") or [])
    )
    assert "evidence-grade" in blob.casefold() or "traceable" in blob.casefold()
    assert "clinicians" in blob.casefold() or "medtech" in blob.casefold()
    assert "sell your data" not in blob.casefold()
    urls = [str((r or {}).get("url") or "") for r in (out.get("data") or [])]
    assert not any("privacy" in u.casefold() for u in urls)


def test_read_site_invalid_url():
    out = read_site("moise", "ftp://nope")
    assert out["ok"] is False
