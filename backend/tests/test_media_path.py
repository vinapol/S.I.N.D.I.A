"""GET /media — confinement de chemin et propriétaire des factures.

Le contrôle historique ``str.startswith`` laisse passer un frère de préfixe
(``…/media_evil`` commence par ``…/media``). Les factures étaient servies
sans comparer le dossier ``{user}`` à l'identité du jeton.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from starlette.requests import Request

from api.handlers.media_io.media_file import media_file
from auth.middleware import AuthMiddleware
from auth.tokens import issue_token


def _request(user_id: str | None) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/media/x",
        "headers": [],
        "query_string": b"",
        "scheme": "http",
        "server": ("test", 80),
        "client": ("127.0.0.1", 1),
    }
    request = Request(scope)
    request.state.user_id = user_id
    return request


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.add_api_route("/media/{path:path}", media_file, methods=["GET"])
    return app


def _http(
    app: FastAPI,
    path: str,
    *,
    token: str | None = None,
    query: bytes = b"",
) -> tuple[int, bytes, dict[str, str]]:
    """Appel ASGI brut : httpx normalise ``..`` avant que la route ne le voie."""
    headers: list[tuple[bytes, bytes]] = []
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    events: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        events.append(message)

    scope = {
        "type": "http",
        # 2.5 : FileResponse envoie le corps sans relire « disconnect »
        # (le canal de test ne parle qu'une fois).
        "asgi": {"version": "3.0", "spec_version": "2.5"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query,
        "headers": headers,
        "client": ("127.0.0.1", 50000),
        "server": ("test", 80),
        "root_path": "",
    }
    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in events if m["type"] == "http.response.start")
    raw_headers = next(
        m["headers"] for m in events if m["type"] == "http.response.start"
    )
    body = b"".join(
        m.get("body", b"") for m in events if m["type"] == "http.response.body"
    )
    headers = {key.decode().lower(): value.decode() for key, value in raw_headers}
    return status, body, headers


@pytest.fixture
def roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    media = tmp_path / "media"
    invoices = tmp_path / "invoices"
    media.mkdir()
    invoices.mkdir()
    monkeypatch.setattr("perception.vision.MEDIA_ROOT", media)
    monkeypatch.setattr("tools.generate_invoice.INVOICE_ROOT", invoices)
    return media, invoices


@pytest.fixture
def auth_off(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", False)


@pytest.fixture
def auth_on(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.middleware.AUTH_ENABLED", True)


def test_traversal_dotdot_rejected(roots, auth_off):
    media, _ = roots
    secret = media.parent / "outside.txt"
    secret.write_text("OUTSIDE_SECRET", encoding="utf-8")
    app = _app()

    with pytest.raises(HTTPException) as direct:
        media_file("../outside.txt", _request("alice"))
    assert direct.value.status_code == 404

    status, body, _ = _http(app, "/media/../outside.txt")
    assert status == 404
    assert b"OUTSIDE_SECRET" not in body

    status, body, _ = _http(app, "/media/vision/../../outside.txt")
    assert status == 404
    assert b"OUTSIDE_SECRET" not in body


def test_prefix_sibling_rejected(roots, auth_off):
    """``…/media_evil`` passe un ``startswith(…/media)`` et doit être refusé."""
    media, _ = roots
    sibling = media.parent / "media_evil"
    sibling.mkdir()
    secret = sibling / "secret.txt"
    secret.write_text("PREFIX_SECRET", encoding="utf-8")
    resolved = (media / "../media_evil/secret.txt").resolve()
    assert str(resolved).startswith(str(media.resolve()))
    assert not resolved.is_relative_to(media.resolve())

    app = _app()
    with pytest.raises(HTTPException) as direct:
        media_file("../media_evil/secret.txt", _request(None))
    assert direct.value.status_code == 404

    status, body, _ = _http(app, "/media/../media_evil/secret.txt")
    assert status == 404
    assert b"PREFIX_SECRET" not in body


def test_symlink_escape_rejected(roots, auth_off):
    media, _ = roots
    outside = media.parent / "linked-secret.txt"
    outside.write_text("LINK_OUTSIDE", encoding="utf-8")
    (media / "leak").symlink_to(outside)

    sibling = media.parent / "media_evil"
    sibling.mkdir()
    sibling_secret = sibling / "secret.txt"
    sibling_secret.write_text("LINK_PREFIX", encoding="utf-8")
    (media / "alias").symlink_to(sibling_secret)
    alias_real = (media / "alias").resolve()
    assert str(alias_real).startswith(str(media.resolve()))
    assert not alias_real.is_relative_to(media.resolve())

    outside_dir = media.parent / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "nested.txt").write_text("LINK_DIR", encoding="utf-8")
    (media / "subdir").symlink_to(outside_dir)

    app = _app()
    for rel in ("leak", "alias", "subdir/nested.txt"):
        status, body, _ = _http(app, f"/media/{rel}")
        assert status == 404, rel
        assert b"LINK_OUTSIDE" not in body
        assert b"LINK_PREFIX" not in body
        assert b"LINK_DIR" not in body


def test_colocated_invoice_symlink_is_owner_checked(
    roots, auth_on, monkeypatch: pytest.MonkeyPatch
):
    media, _ = roots
    inv = media / "invoices"
    bob = inv / "bob" / "archive"
    bob.mkdir(parents=True)
    (bob / "b.pdf").write_bytes(b"%PDF bob-colocated")
    (media / "via-link.pdf").symlink_to(bob / "b.pdf")
    monkeypatch.setattr("tools.generate_invoice.INVOICE_ROOT", inv)

    app = _app()
    status, body, _ = _http(app, "/media/via-link.pdf", token=issue_token("alice"))
    assert status == 403
    assert b"bob-colocated" not in body

    status, body, _ = _http(
        app, "/media/invoices/bob/archive/b.pdf", token=issue_token("bob")
    )
    assert status == 200
    assert b"bob-colocated" in body


def test_absolute_path_rejected(roots, auth_off):
    media, _ = roots
    legit = media / "vision"
    legit.mkdir()
    f = legit / "ok.txt"
    f.write_text("LEGIT_MEDIA", encoding="utf-8")
    app = _app()

    with pytest.raises(HTTPException) as direct:
        media_file(str(f), _request(None))
    assert direct.value.status_code == 404

    status, body, _ = _http(app, "/media/" + str(f))
    assert status == 404
    assert b"LEGIT_MEDIA" not in body
    status, body, _ = _http(app, "/media/vision/ok.txt")
    assert status == 200
    assert body == b"LEGIT_MEDIA"


def test_invoice_cross_user_rejected(roots, auth_on):
    _, invoices = roots
    alice = invoices / "alice" / "archive"
    bob = invoices / "bob" / "archive"
    alice.mkdir(parents=True)
    bob.mkdir(parents=True)
    (alice / "a.pdf").write_bytes(b"%PDF alice-own")
    (bob / "b.pdf").write_bytes(b"%PDF bob-secret")
    (alice / "leak.pdf").symlink_to(bob / "b.pdf")
    app = _app()
    alice_token = issue_token("alice")

    status, body, _ = _http(
        app,
        "/media/invoices/bob/archive/b.pdf",
        token=alice_token,
        query=b"user_id=bob",
    )
    assert status == 403
    assert b"bob-secret" not in body

    status, body, _ = _http(
        app, "/media/invoices/alice/archive/leak.pdf", token=alice_token
    )
    assert status == 403
    assert b"bob-secret" not in body

    status, body, _ = _http(
        app, "/media/invoices/alice/../bob/archive/b.pdf", token=alice_token
    )
    assert status in {403, 404}
    assert b"bob-secret" not in body

    status, body, _ = _http(app, "/media/invoices/alice/archive/a.pdf")
    assert status == 401
    assert b"alice-own" not in body


def test_legit_media_and_own_invoice(roots, auth_on):
    media, invoices = roots
    vision = media / "vision"
    vision.mkdir()
    (vision / "ok.txt").write_text("LEGIT_MEDIA", encoding="utf-8")
    (vision / "link.txt").symlink_to(vision / "ok.txt")
    own = invoices / "alice" / "drafts"
    own.mkdir(parents=True)
    (own / "a.pdf").write_bytes(b"%PDF alice-own")
    app = _app()
    token = issue_token("alice")

    status, body, _ = _http(app, "/media/vision/ok.txt", token=token)
    assert status == 200
    assert body == b"LEGIT_MEDIA"

    status, body, _ = _http(app, "/media/vision/link.txt", token=token)
    assert status == 200
    assert body == b"LEGIT_MEDIA"

    status, body, headers = _http(
        app, "/media/invoices/alice/drafts/a.pdf", token=token
    )
    assert status == 200
    assert body == b"%PDF alice-own"
    assert "application/pdf" in headers.get("content-type", "")
    assert headers.get("content-length") == str(len(body))
    assert 'filename="a.pdf"' in headers.get("content-disposition", "")


def test_symlink_swapped_after_resolve(roots, auth_off, monkeypatch: pytest.MonkeyPatch):
    """Un lien posé après l'identité vérifiée ne doit pas être suivi."""
    media, _ = roots
    folder = media / "vision"
    folder.mkdir()
    legit = folder / "ok.txt"
    legit.write_text("LEGIT_MEDIA", encoding="utf-8")
    outside = media.parent / "swapped-secret.txt"
    outside.write_text("SWAPPED_SECRET", encoding="utf-8")

    import importlib

    handler = importlib.import_module("api.handlers.media_io.media_file")
    real_identity = handler._file_identity

    def identity_then_swap(path: Path):
        info = real_identity(path)
        if Path(path) == legit and not legit.is_symlink():
            legit.unlink()
            legit.symlink_to(outside)
        return info

    monkeypatch.setattr(handler, "_file_identity", identity_then_swap)
    status, body, _ = _http(_app(), "/media/vision/ok.txt")
    assert status == 404
    assert b"SWAPPED_SECRET" not in body
    assert b"LEGIT_MEDIA" not in body


def test_invoice_requires_identity_when_auth_disabled(roots, auth_off):
    _, invoices = roots
    folder = invoices / "alice" / "drafts"
    folder.mkdir(parents=True)
    (folder / "a.pdf").write_bytes(b"%PDF alice-own")
    status, body, _ = _http(_app(), "/media/invoices/alice/drafts/a.pdf")
    assert status == 401
    assert b"alice-own" not in body
