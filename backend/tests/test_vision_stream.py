"""Flux live : IoU stable + WebSocket, sans détecteur réel."""

from __future__ import annotations

import base64
import importlib.util
import sys
import threading
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from perception import vision as vision_mod
from perception.iou_tracker import IouTracker, iou


def _stream_handler():
    """Charge le handler sans le __init__ du package (qui tire toute l'API)."""
    name = "sindia_vision_stream_handler"
    if name in sys.modules:
        return sys.modules[name]
    path = (
        Path(__file__).resolve().parents[1]
        / "api/handlers/perception/perception_vision_stream.py"
    )
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_iou_basic():
    assert iou([0, 0, 1, 1], [0, 0, 1, 1]) == 1
    assert iou([0, 0, 0.2, 0.2], [0.8, 0.8, 1, 1]) == 0


def test_iou_tracker_keeps_id_and_splits_objects():
    tr = IouTracker()
    first = tr.update(
        [{"label": "tasse", "score": 0.9, "box": [0.1, 0.1, 0.4, 0.5]}]
    )
    second = tr.update(
        [{"label": "tasse", "score": 0.8, "box": [0.12, 0.11, 0.42, 0.52]}]
    )
    assert first[0]["track_id"] == second[0]["track_id"]
    assert first[0]["objet_id"] == second[0]["objet_id"]
    both = tr.update(
        [
            {"label": "tasse", "score": 0.8, "box": [0.13, 0.12, 0.43, 0.53]},
            {"label": "livre", "score": 0.7, "box": [0.6, 0.6, 0.95, 0.95]},
        ]
    )
    ids = {row["track_id"] for row in both}
    assert first[0]["track_id"] in ids
    assert len(ids) == 2


def test_stream_returns_stable_ids(monkeypatch):
    calls = {"n": 0}

    def fake(user_id, data, session_key=None):
        calls["n"] += 1
        shift = 0.01 * calls["n"]
        return {
            "ok": True,
            "labels": [
                {
                    "label": "tasse",
                    "score": 0.9,
                    "box": [0.1 + shift, 0.1, 0.45 + shift, 0.55],
                }
            ],
            "mode": "yolo",
            "warning": None,
        }

    monkeypatch.setattr("perception.vision.detect_frame", fake)
    perception_vision_stream = _stream_handler().perception_vision_stream

    router = APIRouter()
    router.add_websocket_route("/perception/vision/stream", perception_vision_stream)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    payload = {
        "type": "frame",
        "jpeg_b64": base64.b64encode(b"\xff\xd8jpeg").decode(),
        "session": "s1",
    }
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "moise"})
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["ok"] is True
        ws.send_json(payload)
        first = ws.receive_json()
        ws.send_json(payload)
        second = ws.receive_json()
    assert first["type"] == "detections"
    assert first["labels"][0]["track_id"] == second["labels"][0]["track_id"]
    assert first["labels"][0]["objet_id"] == second["labels"][0]["objet_id"]
    assert calls["n"] == 2


def _app(monkeypatch, fake):
    monkeypatch.setattr("perception.vision.detect_frame", fake)
    perception_vision_stream = _stream_handler().perception_vision_stream
    router = APIRouter()
    router.add_websocket_route("/perception/vision/stream", perception_vision_stream)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _frame(raw: bytes, session: str | None = None) -> dict:
    body: dict = {
        "type": "frame",
        "jpeg_b64": base64.b64encode(raw).decode(),
    }
    if session is not None:
        body["session"] = session
    return body


def _labels():
    return {
        "ok": True,
        "labels": [
            {"label": "tasse", "score": 0.9, "box": [0.1, 0.1, 0.4, 0.5]}
        ],
        "mode": "yolo",
        "warning": None,
    }


def test_stream_rejects_missing_token_when_auth_on(monkeypatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    monkeypatch.setattr("auth.tokens.verify_token", lambda token: None)
    perception_vision_stream = _stream_handler().perception_vision_stream

    router = APIRouter()
    router.add_websocket_route("/perception/vision/stream", perception_vision_stream)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "moise"})
        msg = ws.receive_json()
        assert msg["auth_required"] is True
        assert msg["ok"] is False


def test_stream_accepts_valid_token(monkeypatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    from auth.tokens import issue_token

    token = issue_token("moise")
    keys: list = []

    def fake(user_id, data, session_key=None):
        keys.append((user_id, session_key))
        return _labels()

    client = _app(monkeypatch, fake)
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "autre", "token": token})
        ready = ws.receive_json()
        assert ready["ok"] is True
        assert ready["user_id"] == "moise"
        ws.send_json(_frame(b"\xff\xd8ok", session="live-a"))
        out = ws.receive_json()
        assert out["type"] == "detections"
    assert keys == [("moise", None)]


def test_stream_rejects_heavy_and_bad_jpeg(monkeypatch):
    def fake(user_id, data, session_key=None):
        return _labels()

    client = _app(monkeypatch, fake)
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "moise"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "frame", "jpeg_b64": "A" * 3_000_001})
        heavy = ws.receive_json()
        assert heavy["ok"] is False
        assert "lourde" in heavy["error"]
        ws.send_json({"type": "frame", "jpeg_b64": "!!!!"})
        bad = ws.receive_json()
        assert bad["ok"] is False
        assert bad["error"] == "jpeg illisible"


def test_stream_bye_closes(monkeypatch):
    client = _app(monkeypatch, lambda *a, **k: _labels())
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "moise"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "bye"})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_stream_hides_detector_exception(monkeypatch):
    def boom(user_id, data, session_key=None):
        raise RuntimeError("secret stack detail")

    client = _app(monkeypatch, boom)
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "moise"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(_frame(b"\xff\xd8x"))
        msg = ws.receive_json()
        assert msg["ok"] is False
        assert msg["error"] == "détection indisponible"
        assert "secret" not in str(msg)


def test_stream_session_change_does_not_open_deepsort(monkeypatch):
    before = dict(vision_mod._deepsort_trackers)
    seen: list = []

    def fake(user_id, data, session_key=None):
        seen.append(session_key)
        return _labels()

    client = _app(monkeypatch, fake)
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "moise"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(_frame(b"\xff\xd8a", session="live-un"))
        assert ws.receive_json()["type"] == "detections"
        ws.send_json(_frame(b"\xff\xd8b", session="live-deux"))
        assert ws.receive_json()["type"] == "detections"
    assert seen == [None, None]
    assert vision_mod._deepsort_trackers == before


def test_stream_drops_frames_queued_during_infer(monkeypatch):
    started = threading.Event()
    release = threading.Event()
    seen: list[bytes] = []

    def fake(user_id, data, session_key=None):
        seen.append(data)
        if len(seen) == 1:
            started.set()
            assert release.wait(5)
        return _labels()

    client = _app(monkeypatch, fake)
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.send_json({"type": "hello", "user_id": "moise"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(_frame(b"\xff\xd8AAA"))
        assert started.wait(3)
        ws.send_json(_frame(b"\xff\xd8BBB"))
        ws.send_json(_frame(b"\xff\xd8CCC"))
        release.set()
        first = ws.receive_json()
        second = ws.receive_json()
    assert first["type"] == "detections"
    assert second["type"] == "detections"
    assert seen == [b"\xff\xd8AAA", b"\xff\xd8CCC"]


def test_stream_disconnect_before_hello(monkeypatch):
    client = _app(monkeypatch, lambda *a, **k: _labels())
    with client.websocket_connect("/perception/vision/stream") as ws:
        ws.close()
