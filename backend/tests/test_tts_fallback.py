"""TTS : xtts sans TTS_VOICE_REF → piper local ou erreur propre (jamais edge)."""

from __future__ import annotations

from pathlib import Path

import pytest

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
        # Pas de chemin absolu / TTS_VOICE_REF côté client
        assert str(missing) not in err
        assert "/tmp" not in err and "no_such_ref" not in err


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


@pytest.mark.parametrize(
    "bad",
    [
        "../etc/passwd",
        "..",
        "fr_FR/../siwis",
        "-evil",
        "--help",
        "a/b",
        "voix avec espaces",
        "fr_FR.siwis",
        "",
    ],
)
def test_piper_voice_basename_rejects_unsafe(bad):
    with pytest.raises(ValueError, match="voix piper invalide"):
        t._piper_voice_basename(bad)


@pytest.mark.parametrize(
    "good",
    ["fr_FR-siwis-medium", "fr_FR-tom-medium", "en_US-lessac-medium", "ok_voice-1"],
)
def test_piper_voice_basename_accepts_safe(good):
    assert t._piper_voice_basename(good) == good
    assert t._piper_voice_basename(f"{good}.onnx") == good


def test_piper_model_path_confined(monkeypatch, tmp_path):
    models = tmp_path / "piper"
    models.mkdir()
    monkeypatch.setattr(t, "PIPER_MODELS_DIR", models)
    path = t._piper_model_path("fr_FR-siwis-medium")
    assert path.is_relative_to(models.resolve())
    assert path.name == "fr_FR-siwis-medium.onnx"


def test_ensure_piper_model_never_downloads_unsafe_voice(monkeypatch, tmp_path):
    models = tmp_path / "piper"
    models.mkdir()
    monkeypatch.setattr(t, "PIPER_MODELS_DIR", models)
    calls: list = []

    def _fake_run(*_a, **_k):
        calls.append(_a)
        raise AssertionError("download_voices ne doit pas être appelé")

    monkeypatch.setattr(t.subprocess, "run", _fake_run)

    with pytest.raises(ValueError, match="voix piper invalide"):
        t._ensure_piper_model("../escape")
    with pytest.raises(ValueError, match="voix piper invalide"):
        t._ensure_piper_model("-flag")
    assert calls == []


def test_speak_rejects_traversal_voice_without_download(monkeypatch, tmp_path):
    monkeypatch.setattr(t, "TTS_ENABLED", True)
    monkeypatch.setattr(t, "TTS_ENGINE", "piper")
    monkeypatch.setattr(t, "PIPER_MODELS_DIR", tmp_path / "piper")
    (tmp_path / "piper").mkdir()

    def _boom(*_a, **_k):
        raise AssertionError("ne doit pas appeler download / isolated avec voix sale")

    monkeypatch.setattr(t.subprocess, "run", _boom)
    monkeypatch.setattr(t, "_speak_isolated", _boom)

    out = t.speak("Bonjour", voice="../../evil")
    assert out["ok"] is False
    assert out.get("error") == "voix piper invalide"


def test_client_error_hides_tts_voice_ref_path(monkeypatch, tmp_path, capsys):
    secret = tmp_path / "secret_voices" / "friday_ref_20s.wav"
    secret.parent.mkdir(parents=True)
    piper_dir = tmp_path / "piper_empty"
    piper_dir.mkdir()

    monkeypatch.setattr(t, "TTS_ENABLED", True)
    monkeypatch.setattr(t, "TTS_ENGINE", "xtts")
    monkeypatch.setattr(t, "TTS_VOICE_REF", secret)
    monkeypatch.setattr(t, "TTS_VOICE", "friday_clone")
    monkeypatch.setattr(t, "PIPER_MODELS_DIR", piper_dir)
    monkeypatch.setattr(t, "_xtts_missing_ref_warned", False)
    monkeypatch.setattr(t, "_PROF", {**t._PROF, "voice_piper": "fr_FR-siwis-medium"})

    out = t.speak("Bonjour")
    assert out["ok"] is False
    err = out.get("error") or ""
    assert err == t._CLIENT_ERR_XTTS_PIPER
    assert str(secret) not in err
    assert "secret_voices" not in err
    assert "friday_ref_20s" not in err
    # Chemin journalisé côté serveur uniquement
    logged = capsys.readouterr().err
    assert "TTS_VOICE_REF" in logged or str(secret) in logged
