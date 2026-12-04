"""MVP-2 vision — observe, analyze (stub/ollama), track, priors."""

from __future__ import annotations

from pathlib import Path

import perception.vision as vision


def test_observe_writes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(vision, "STATE_PATH", tmp_path / "vision_state.json")
    monkeypatch.setattr(
        "memory.events.create_event",
        lambda **kw: {"ok": True, "data": {"id": "ev1"}},
    )
    out = vision.observe(
        "moise",
        b"\xff\xd8fakejpeg",
        filename="tasse-bureau.jpg",
        track_id="trk1",
    )
    assert out["ok"] is True
    assert out["media_uri"].startswith("/media/vision/")
    path = Path(tmp_path) / out["media_uri"].removeprefix("/media/")
    assert path.is_file()
    listed = vision.list_observations("moise")
    assert listed["count"] >= 1


def test_analyze_stub_labels_from_filename(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(vision, "STATE_PATH", tmp_path / "vision_state.json")
    monkeypatch.setattr(vision, "VISION_BACKEND", "stub")
    monkeypatch.setattr(vision, "ANALYZE_CONF_HIGH", 0.99)  # force candidates path
    monkeypatch.setattr(
        "memory.create_memory.create_memory",
        lambda *a, **k: {"ok": True, "candidats": ["c1"]},
    )
    out = vision.analyze_image(
        "moise",
        filename="photo-tasse-sur-table.jpg",
        propose=True,
    )
    assert out["ok"] is True
    assert out["mode"] == "stub"
    labels = {l["label"] for l in out["labels"]}
    assert "tasse" in labels
    assert "table" in labels
    assert any(a.get("kind") == "pair_candidate" for a in out["asserts"])


def test_analyze_ollama_json(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(vision, "STATE_PATH", tmp_path / "vision_state.json")
    monkeypatch.setattr(vision, "VISION_BACKEND", "ollama")
    monkeypatch.setattr(vision, "ANALYZE_CONF_HIGH", 0.99)
    monkeypatch.setenv("LLM_MODEL_VISION", "moondream")
    monkeypatch.setattr(
        "memory.create_memory.create_memory",
        lambda *a, **k: {"ok": True, "candidats": ["c1"]},
    )
    monkeypatch.setattr(
        "memory.events.create_event",
        lambda **kw: {"ok": True, "data": {"id": "ev1"}},
    )

    obs = vision.observe("moise", b"\xff\xd8fakejpeg", filename="capture.jpg")
    assert obs["ok"]

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "message": {
                    "content": (
                        '{"labels":[{"label":"cup","score":0.9},'
                        '{"label":"table","score":0.8}],'
                        '"spatial":[{"sujet":"cup","relation":"sur","objet":"table"}]}'
                    )
                }
            }

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            return FakeResp()

    monkeypatch.setattr("httpx.Client", FakeClient)

    out = vision.analyze_image("moise", obs_id=obs["obs_id"], propose=True)
    assert out["ok"] is True
    assert out["mode"] == "ollama"
    labels = {l["label"] for l in out["labels"]}
    assert "tasse" in labels  # cup → tasse
    assert "table" in labels
    assert out["spatial"]


def test_analyze_reuses_track_objet_id(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(vision, "STATE_PATH", tmp_path / "vision_state.json")
    monkeypatch.setattr(vision, "VISION_BACKEND", "stub")
    vision.upsert_track(
        "moise",
        "trk-photo-1",
        label="livre",
        score=0.8,
        objet_id="objet_keepme",
    )
    obs = vision.observe(
        "moise",
        b"\xff\xd8fakejpeg",
        filename="photo-tasse.jpg",
        track_id="trk-photo-1",
    )
    out = vision.analyze_image("moise", obs_id=obs["obs_id"], propose=False)
    assert out["objet_id"] == "objet_keepme"
    obs2 = vision.observe(
        "moise",
        b"\xff\xd8fakejpeg",
        filename="photo-tasse.jpg",
        track_id="trk-photo-1",
    )
    out2 = vision.analyze_image("moise", obs_id=obs2["obs_id"], propose=False)
    assert out2["objet_id"] == "objet_keepme"
    assert out["objet_id"] != f"objet_{obs['obs_id'][:8]}"


def test_analyze_stable_objet_id_from_track(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(vision, "STATE_PATH", tmp_path / "vision_state.json")
    monkeypatch.setattr(vision, "VISION_BACKEND", "stub")
    obs = vision.observe(
        "moise",
        b"\xff\xd8fakejpeg",
        filename="photo-verre.jpg",
        track_id="trk-same",
    )
    out = vision.analyze_image("moise", obs_id=obs["obs_id"], propose=False)
    obs2 = vision.observe(
        "moise",
        b"\xff\xd8fakejpeg",
        filename="photo-verre.jpg",
        track_id="trk-same",
    )
    out2 = vision.analyze_image("moise", obs_id=obs2["obs_id"], propose=False)
    assert out["objet_id"] == out2["objet_id"]
    assert out["objet_id"].startswith("objet_")
    assert obs["obs_id"][:8] not in out["objet_id"]


def test_ollama_bare_bbox_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "MEDIA_ROOT", tmp_path)
    monkeypatch.setattr(vision, "STATE_PATH", tmp_path / "vision_state.json")
    monkeypatch.setattr(vision, "VISION_BACKEND", "ollama")

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "[0.10, 0.20, 0.50, 0.70]"}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            return FakeResp()

    monkeypatch.setattr("httpx.Client", FakeClient)
    obs = vision.observe("moise", b"\xff\xd8fakejpeg", filename="capture.jpg")
    out = vision.analyze_image("moise", obs_id=obs["obs_id"], propose=False)
    assert out["ok"] is True
    assert out["mode"] == "ollama"
    assert out["labels"][0]["label"] == "objet"
    assert out["labels"][0]["box"] == [0.1, 0.2, 0.5, 0.7]


def test_detect_frame_does_not_request_deepsort(monkeypatch):
    seen: dict = {}

    def fake_infer(*_a, **kw):
        seen.update(kw)
        return [], [], "stub", None

    monkeypatch.setattr(vision, "_infer_labels", fake_infer)
    vision.detect_frame("moise", b"\xff\xd8x", session_key="live-abc")
    assert seen["use_deepsort"] is False
    assert seen["session_key"] is None


def test_deepsort_cache_evicts_oldest(monkeypatch):
    monkeypatch.setattr(vision, "_DEEPSORT_MAX", 2)
    vision._deepsort_trackers.clear()
    try:
        vision._bind_deepsort("a", "ta")
        vision._bind_deepsort("b", "tb")
        vision._bind_deepsort("c", "tc")
        assert list(vision._deepsort_trackers) == ["b", "c"]
    finally:
        vision._deepsort_trackers.clear()


def test_detect_frame_skips_invented_stub(monkeypatch):
    monkeypatch.setattr(vision, "VISION_BACKEND", "stub")
    out = vision.detect_frame("moise", b"\xff\xd8fakejpeg")
    assert out["labels"] == []
    assert out["mode"] == "stub"


def test_canonicalize_aliases():
    assert vision._canonicalize_label("mug") == ("tasse", "vaisselle")
    assert vision._canonicalize_label("laptop")[0] == "ordinateur"


def test_track_and_priors(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "STATE_PATH", tmp_path / "vision_state.json")

    class Boom:
        def execute(self, *a, **k):
            raise RuntimeError("no db")

        def close(self):
            pass

    monkeypatch.setattr(vision, "get_connection", lambda: Boom())

    tr = vision.upsert_track("moise", "trk-a", label="tasse", score=0.7)
    assert tr["ok"] is True
    assert tr["track"]["objet_id"]
    tracks = vision.list_tracks("moise")
    assert any(t["track_id"] == "trk-a" for t in tracks["tracks"])

    gone = vision.upsert_track("moise", "trk-a", gone=True)
    assert gone["track"]["active"] is False

    priors = vision.scene_priors("moise", contexte="bureau")
    assert priors["ok"] is True
    assert "ordinateur" in priors["priors"]
    assert "verre" in priors["priors"]
    assert "instances" in priors


def test_propose_symbolic_tags_media(monkeypatch):
    captured = {}

    def fake_mem(content, tags, user_id, source="user", confiance=1.0):
        captured["tags"] = tags
        captured["source"] = source
        return {"ok": True, "candidats": ["c-media"]}

    monkeypatch.setattr("memory.create_memory.create_memory", fake_mem)
    monkeypatch.setattr(vision, "ANALYZE_CONF_HIGH", 0.99)
    cands, asserts = vision._propose_symbolic(
        "moise",
        objet_id="objet_deadbeef",
        labels=[{"label": "verre", "parent": "vaisselle", "score": 0.5}],
        spatial=[],
        media_ref="/media/vision/moise/x.jpg",
        obs_id="deadbeef",
    )
    assert "c-media" in cands
    assert "media:/media/vision/moise/x.jpg" in captured["tags"]
    assert "obs:deadbeef" in captured["tags"]
