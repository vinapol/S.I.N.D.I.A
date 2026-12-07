"""#22 — SSRF : read_page refuse loopback / privé / metadata, y compris redirects."""

from __future__ import annotations

import httpx
import pytest

from tools import web_read
from tools.web_read import read_page


def _mock(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.0.0.1:8765/docs",
        "http://localhost/secret",
        "http://[::1]/",
        "http://10.0.0.5/admin",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/internal",
    ],
)
def test_read_page_blocks_private_literal_urls(url: str):
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["n"] += 1
        return httpx.Response(200, text="<html><body><p>secret leak page content here</p></body></html>")

    out = read_page("moise", url, transport=_mock(handler))
    assert out["ok"] is False
    assert called["n"] == 0
    assert "non autorisé" in (out.get("error") or "") or "invalide" in (out.get("error") or "")


def test_read_page_blocks_redirect_to_loopback():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "exemple.fr":
            return httpx.Response(
                302,
                headers={"location": "http://127.0.0.1:9/secret"},
            )
        return httpx.Response(200, text="leaked")

    out = read_page("moise", "https://exemple.fr/article", transport=_mock(handler))
    assert out["ok"] is False
    assert "127.0.0.1" not in (out.get("data") or [{}])[0].get("text", "") if out.get("data") else True


def test_validate_url_target_dns_blocks_private(monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(None, None, None, None, ("10.1.2.3", port))]

    monkeypatch.setattr(web_read.socket, "getaddrinfo", fake_getaddrinfo)
    err = web_read._validate_url_target("https://evil.example/x", resolve_dns=True)
    assert err == "hôte non autorisé"


def test_validate_url_target_allows_public_ip(monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(None, None, None, None, ("93.184.216.34", port))]

    monkeypatch.setattr(web_read.socket, "getaddrinfo", fake_getaddrinfo)
    assert web_read._validate_url_target("https://example.com/", resolve_dns=True) is None
