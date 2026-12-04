"""Flux live : IoU stable + WebSocket, sans détecteur réel."""

from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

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
