"""TTS : xtts sans TTS_VOICE_REF → piper local ou erreur propre (jamais edge)."""

from __future__ import annotations

from pathlib import Path

import voice.tts as t


def test_xtts_missing_ref_falls_back_or_clean_error(monkeypatch, tmp_path):
    missing = tmp_path / "no_such_ref.wav"
    assert not missing.exists()

    monkeypatch.setattr(t, "TTS_ENABLED", True)
    monkeypatch.setattr(t, "TTS_ENGINE", "xtts")
    monkeypatch.setattr(t, "TTS_VOICE_REF", missing)
    monkeypatch.setattr(t, "TTS_VOICE", "friday_clone")
    monkeypatch.setattr(t, "_xtts_missing_ref_warned", False)
    # Forcer un répertoire piper vide → pas de modèle local
    monkeypatch.setattr(t, "PIPER_MODELS_DIR", tmp_path / "piper_empty")
    (tmp_path / "piper_empty").mkdir()

    # Ne doit jamais lever ni tenter edge
    called = {"edge": False, "isolated": []}

    def _no_edge(*_a, **_k):
        called["edge"] = True
        raise AssertionError("ne doit pas tomber sur edge")

    def _capture_isolated(engine, text, voice):
        called["isolated"].append(engine)
        return {"ok": True, "engine": engine, "voice": voice, "audio": "x.wav"}

    monkeypatch.setattr(t, "_generate_edge", _no_edge)
    monkeypatch.setattr(t, "_speak_isolated", _capture_isolated)

    out = t.speak("Bonjour")
    assert isinstance(out, dict)
    assert called["edge"] is False
    assert "edge" not in (out.get("engine") or "")

    if out.get("ok"):
        assert out.get("engine") == "piper"
        assert called["isolated"] == ["piper"]
    else:
        err = out.get("error") or ""
        err_l = err.lower()
        assert "piper" in err_l or "référence" in err_l or "reference" in err_l
        # Ne doit pas avoir *utilisé* edge (le libellé « pas de fallback edge » est OK)
        assert out.get("engine") != "edge"
        assert called["isolated"] == []


def test_xtts_missing_ref_with_piper_model_uses_piper(monkeypatch, tmp_path):
    missing = tmp_path / "no_ref.wav"
    piper_dir = tmp_path / "piper"
    piper_dir.mkdir()
    voice = "fr_FR-siwis-medium"
    (piper_dir / f"{voice}.onnx").write_bytes(b"fake")
    (piper_dir / f"{voice}.onnx.json").write_text("{}")

    monkeypatch.setattr(t, "TTS_ENABLED", True)
    monkeypatch.setattr(t, "TTS_ENGINE", "xtts")
    monkeypatch.setattr(t, "TTS_VOICE_REF", missing)
    monkeypatch.setattr(t, "TTS_VOICE", "friday_clone")
    monkeypatch.setattr(t, "PIPER_MODELS_DIR", piper_dir)
    monkeypatch.setattr(t, "_xtts_missing_ref_warned", False)
    monkeypatch.setattr(t, "_PROF", {**t._PROF, "voice_piper": voice})

    isolated = []

    def _capture(engine, text, voice_arg):
        isolated.append((engine, voice_arg))
        return {
            "ok": True,
            "engine": engine,
            "voice": voice_arg,
            "audio": "ok.wav",
            "audio_url": "/tts/audio/ok.wav",
        }

    monkeypatch.setattr(t, "_speak_isolated", _capture)
    monkeypatch.setattr(
        t, "_generate_edge", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no edge"))
    )

    out = t.speak("Test fallback")
    assert out["ok"] is True
    assert out["engine"] == "piper"
    assert isolated == [("piper", voice)]


def test_effective_engine_never_edge_on_missing_ref(monkeypatch, tmp_path):
    monkeypatch.setattr(t, "TTS_ENGINE", "xtts")
    monkeypatch.setattr(t, "TTS_VOICE_REF", Path(tmp_path / "gone.wav"))
    monkeypatch.setattr(t, "_xtts_missing_ref_warned", False)
    assert t._effective_tts_engine() == "piper"
    assert t._effective_tts_engine() == "piper"  # warning once, always piper
