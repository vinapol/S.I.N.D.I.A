"""#22 — SSRF : read_page refuse loopback / privé / metadata, y compris redirects."""

from __future__ import annotations

import socket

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
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port))]

    monkeypatch.setattr(web_read, "_ORIG_GETADDRINFO", fake_getaddrinfo)
    err = web_read._validate_url_target("https://evil.example/x", resolve_dns=True)
    assert err == "hôte non autorisé"


def test_validate_url_target_allows_public_ip(monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(web_read, "_ORIG_GETADDRINFO", fake_getaddrinfo)
    with web_read._dns_pin_scope():
        assert web_read._validate_url_target("https://example.com/", resolve_dns=True) is None
        pinned = web_read._pin_map().get("example.com")
        assert pinned == ("93.184.216.34",)


def test_dns_rebinding_uses_pinned_public_ip(monkeypatch):
    """1re résolution publique, 2e privée → connexion reste sur l'IP pinnée."""
    public = "93.184.216.34"
    private = "10.0.0.1"
    calls = {"n": 0}

    def rebinding_getaddrinfo(host, port, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (public, port))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (private, port))]

    monkeypatch.setattr(web_read, "_ORIG_GETADDRINFO", rebinding_getaddrinfo)

    with web_read._dns_pin_scope():
        err = web_read._validate_url_target("https://rebind.example/", resolve_dns=True)
        assert err is None
        assert web_read._pin_map().get("rebind.example") == (public,)

        # Après pin : getaddrinfo (patché) ne renvoie que l'IP publique,
        # même si une nouvelle résolution DNS renverrait du privé.
        again = socket.getaddrinfo("rebind.example", 443, type=socket.SOCK_STREAM)
        assert again[0][4][0] == public
        assert all(info[4][0] == public for info in again)

        # Preuve que sans pin, le DNS « rebinderait » vers du privé.
        raw = web_read._ORIG_GETADDRINFO("rebind.example", 443, type=socket.SOCK_STREAM)
        assert raw[0][4][0] == private
        assert calls["n"] >= 2


def test_dns_rejects_if_any_resolved_ip_is_private(monkeypatch):
    def mixed_getaddrinfo(host, port, *args, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.9", port)),
        ]

    monkeypatch.setattr(web_read, "_ORIG_GETADDRINFO", mixed_getaddrinfo)
    with web_read._dns_pin_scope():
        err = web_read._validate_url_target("https://mixed.example/", resolve_dns=True)
        assert err == "hôte non autorisé"
        assert "mixed.example" not in web_read._pin_map()