"""CORS : origines explicites des clients, pas le LAN privé.

Reproduction du constat M3 : une page sur http://192.168.1.66:1234 ne doit
plus recevoir Access-Control-Allow-Origin ni Access-Control-Allow-Credentials.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.cors import (
    DEFAULT_CORS_ORIGINS,
    DEV_CORS_ORIGINS,
    cors_allow_origins,
    install_cors,
    validate_cors_origin,
)

_LAN_REPRO = "http://192.168.1.66:1234"
_ALLOWED = (
    "http://localhost:5175",
    "http://127.0.0.1:5175",
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
)
_DEV_ONLY = (
    "http://localhost:5176",
    "http://127.0.0.1:5176",
    "http://localhost:8081",
    "http://127.0.0.1:8081",
)


def _build_app() -> FastAPI:
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"ok": True}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        await websocket.send_text("pong")

    install_cors(app)
    return app


def _client() -> TestClient:
    return TestClient(_build_app())


def _preflight(client: TestClient, origin: str) -> object:
    return client.options(
        "/ping",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv("BACKEND_CORS_ORIGINS", raising=False)
    monkeypatch.delenv("BACKEND_CORS_DEV", raising=False)
    return _client()


def test_defaults_cover_project_clients():
    assert set(DEFAULT_CORS_ORIGINS) == set(_ALLOWED)
    assert not set(DEFAULT_CORS_ORIGINS) & set(_DEV_ONLY)
    for origin in (*DEFAULT_CORS_ORIGINS, *DEV_CORS_ORIGINS):
        assert validate_cors_origin(origin) == origin


def test_defaults_do_not_list_private_lan():
    for origin in DEFAULT_CORS_ORIGINS:
        host = origin.split("://", 1)[-1].split(":", 1)[0]
        assert not host.startswith("10.")
        assert not host.startswith("192.168.")
        assert not host.startswith("172.")


def test_factory_does_not_install_lan_regex():
    src = (Path(__file__).resolve().parents[1] / "app" / "factory.py").read_text(
        encoding="utf-8"
    )
    assert "allow_origin_regex" not in src
    assert "192\\.168" not in src
    assert "install_cors" in src


def test_middleware_has_no_origin_regex(client: TestClient):
    cors = [m for m in client.app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors) == 1
    assert "allow_origin_regex" not in cors[0].kwargs
    assert cors[0].kwargs["allow_credentials"] is True
    assert _LAN_REPRO not in cors[0].kwargs["allow_origins"]


@pytest.mark.parametrize("origin", _ALLOWED)
def test_allowed_origin_gets_credentialed_cors_headers(client: TestClient, origin: str):
    response = client.get("/ping", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"


@pytest.mark.parametrize("origin", _ALLOWED)
def test_preflight_allowed_origin(client: TestClient, origin: str):
    response = _preflight(client, origin)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"
    allowed_headers = response.headers["access-control-allow-headers"].lower()
    assert "authorization" in allowed_headers
    assert "content-type" in allowed_headers


@pytest.mark.parametrize(
    "origin",
    [
        _LAN_REPRO,
        "http://10.0.0.5:8081",
        "http://10.0.2.2:8081",
        "http://172.16.5.5:5175",
        "http://172.31.255.255:80",
        "http://192.168.0.1",
        "https://evil.example",
        "http://localhost:5175.evil.example",
        "http://localhost:9999",
        "http://localhost:5176",
        "http://127.0.0.1:5176",
        "http://localhost:8081",
        "http://127.0.0.1:8081",
        "http://tauri.localhost:1234",
        "https://tauri.localhost.evil.example",
    ],
)
def test_disallowed_origin_has_no_cors_headers(client: TestClient, origin: str):
    """Sans Access-Control-Allow-Origin, le navigateur n'expose pas la réponse.

    Starlette ajoute quand même Allow-Credentials sur toute réponse qui
    porte un Origin : ce n'est pas une autorisation tant que l'origine
    n'est pas renvoyée telle quelle.
    """
    response = client.get("/ping", headers={"Origin": origin})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
    assert response.headers.get("access-control-allow-origin") != origin


@pytest.mark.parametrize(
    "origin",
    [_LAN_REPRO, "http://10.1.2.3:5175", "http://172.20.1.1:19000"],
)
def test_preflight_disallowed_lan_origin(client: TestClient, origin: str):
    response = _preflight(client, origin)
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
    assert response.headers.get("access-control-allow-origin") != origin


def test_native_fetch_without_origin_still_works(client: TestClient):
    """Expo / React Native : pas d'en-tête Origin, la requête n'est pas CORS."""
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert "access-control-allow-origin" not in response.headers


def test_websocket_without_origin(client: TestClient):
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_text() == "pong"


def test_websocket_from_allowed_origin(client: TestClient):
    with client.websocket_connect("/ws", headers={"Origin": "tauri://localhost"}) as ws:
        assert ws.receive_text() == "pong"
    with client.websocket_connect(
        "/ws", headers={"Origin": "http://localhost:5175"}
    ) as ws:
        assert ws.receive_text() == "pong"


def test_env_adds_one_explicit_origin_not_the_whole_lan(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("BACKEND_CORS_DEV", raising=False)
    monkeypatch.setenv(
        "BACKEND_CORS_ORIGINS",
        "http://192.168.1.20:8081, http://localhost:5175",
    )
    assert cors_allow_origins().count("http://localhost:5175") == 1
    client = _client()
    allowed = client.get("/ping", headers={"Origin": "http://192.168.1.20:8081"})
    assert allowed.headers["access-control-allow-origin"] == "http://192.168.1.20:8081"
    assert allowed.headers["access-control-allow-credentials"] == "true"
    other = client.get("/ping", headers={"Origin": _LAN_REPRO})
    assert "access-control-allow-origin" not in other.headers
    preflight = _preflight(client, "http://192.168.1.20:8081")
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://192.168.1.20:8081"


def test_wildcard_origin_is_rejected(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("BACKEND_CORS_DEV", raising=False)
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", "*")
    with pytest.raises(ValueError, match="BACKEND_CORS_ORIGINS"):
        cors_allow_origins()


def test_default_does_not_allow_dev_ports(client: TestClient):
    origins = cors_allow_origins()
    for origin in _DEV_ONLY:
        assert origin not in origins
        assert origin not in DEFAULT_CORS_ORIGINS
        response = client.get("/ping", headers={"Origin": origin})
        assert response.status_code == 200
        assert "access-control-allow-origin" not in response.headers
        preflight = _preflight(client, origin)
        assert preflight.status_code == 400
        assert "access-control-allow-origin" not in preflight.headers


@pytest.mark.parametrize("flag", ["1", "true", "TRUE", "yes", "on"])
def test_dev_flag_enables_5176_and_8081(monkeypatch: pytest.MonkeyPatch, flag: str):
    monkeypatch.delenv("BACKEND_CORS_ORIGINS", raising=False)
    monkeypatch.setenv("BACKEND_CORS_DEV", flag)
    origins = cors_allow_origins()
    for origin in _DEV_ONLY:
        assert origin in origins
        assert origin in DEV_CORS_ORIGINS
    client = _client()
    for origin in _DEV_ONLY:
        response = client.get("/ping", headers={"Origin": origin})
        assert response.headers["access-control-allow-origin"] == origin
        assert response.headers["access-control-allow-credentials"] == "true"
        preflight = _preflight(client, origin)
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize("flag", ["", "0", "false", "no", "off"])
def test_dev_flag_off_values_keep_dev_ports_out(monkeypatch: pytest.MonkeyPatch, flag: str):
    monkeypatch.delenv("BACKEND_CORS_ORIGINS", raising=False)
    monkeypatch.setenv("BACKEND_CORS_DEV", flag)
    origins = cors_allow_origins()
    for origin in _DEV_ONLY:
        assert origin not in origins


@pytest.mark.parametrize(
    "bad",
    [
        "null",
        "NULL",
        "Null",
        "*",
        "http://*.lan",
        "http://*",
        "localhost:3000",
        "http://x.com/",
        "http://x.com/path",
        "http://x.com?q=1",
        "http://x.com#frag",
        "http://user:pass@x.com",
        "http://user@x.com",
        "ftp://x.com",
        "http://x.com:65536",
        "http://x.com:0",
    ],
)
def test_invalid_backend_cors_origins_raise(monkeypatch: pytest.MonkeyPatch, bad: str):
    monkeypatch.delenv("BACKEND_CORS_DEV", raising=False)
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", bad)
    with pytest.raises(ValueError, match="BACKEND_CORS_ORIGINS"):
        cors_allow_origins()
    with pytest.raises(ValueError, match="BACKEND_CORS_ORIGINS"):
        install_cors(FastAPI())


def test_one_invalid_entry_rejects_the_whole_list(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("BACKEND_CORS_DEV", raising=False)
    monkeypatch.setenv(
        "BACKEND_CORS_ORIGINS",
        "http://192.168.1.20:5175, null",
    )
    with pytest.raises(ValueError, match="null"):
        cors_allow_origins()


def test_explicit_origin_without_port_is_accepted(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("BACKEND_CORS_DEV", raising=False)
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", "https://app.example")
    assert "https://app.example" in cors_allow_origins()


@pytest.mark.parametrize("origin", ["null", "Null", "NULL"])
def test_acao_is_never_null(client: TestClient, origin: str):
    response = client.get("/ping", headers={"Origin": origin})
    assert response.headers.get("access-control-allow-origin", "").lower() != "null"
    preflight = _preflight(client, origin)
    assert preflight.headers.get("access-control-allow-origin", "").lower() != "null"
    cors = [m for m in client.app.user_middleware if m.cls is CORSMiddleware]
    assert "null" not in {item.lower() for item in cors[0].kwargs["allow_origins"]}
