"""Lot C — F23 F24 F25 F34 F35."""

from __future__ import annotations

from pathlib import Path

import pytest

from ide.clone_ops import _public_git_host, _validate_commit


ROOT = Path(__file__).resolve().parents[2]


def test_f23_workflow_permissions_and_sha_pins():
    text = (ROOT / ".github/workflows/ide-image.yml").read_text(encoding="utf-8")
    assert "permissions:" in text
    assert "contents: read" in text
    assert "actions/checkout@" in text
    assert "@v4" not in text.split("actions/checkout@")[1][:20]
    assert "11bd71901bbe5b1630ceea73d27597364c9af683" in text
    assert "0b93645e9fea7318ecaed2b359559ac225c90a2b" in text


def test_f24_no_password_in_expo_public_client():
    client = (ROOT / "mobile/lib/client.ts").read_text(encoding="utf-8")
    assert "EXPO_PUBLIC_AUTH_PASSWORD" not in client or "jamais" in client.casefold()
    assert "setAuthCredentials" in client
    assert "LoginGate" in (ROOT / "mobile/src/app/_layout.tsx").read_text(encoding="utf-8")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "expo start --localhost" in makefile


def test_f25_voice_name_safe():
    from voice.tts import _safe_piper_voice_name

    assert _safe_piper_voice_name("fr_FR-siwis-medium") == "fr_FR-siwis-medium"
    with pytest.raises(ValueError):
        _safe_piper_voice_name("../etc/passwd")
    with pytest.raises(ValueError):
        _safe_piper_voice_name("-c evil")


def test_f25_worker_errors_generic(monkeypatch):
    import voice.tts as tts

    class FakeProc:
        returncode = 1
        stdout = ""
        stderr = "/home/secret/piper failed with path"

    monkeypatch.setattr(
        tts.subprocess,
        "run",
        lambda *a, **k: FakeProc(),
    )
    out = tts._speak_isolated("piper", "bonjour", "fr_FR-siwis-medium")
    assert out["ok"] is False
    assert out["error"] == "tts_worker_failed"
    assert "/home/" not in str(out)


def test_f34_rg_uses_double_dash():
    src = (ROOT / "backend/ide/backend_podman.py").read_text(encoding="utf-8")
    assert '"--",' in src or "'--'," in src
    assert "leading dash" in src


def test_f34_commit_rejects_leading_dash():
    with pytest.raises(ValueError):
        _validate_commit("-m")
    assert _validate_commit("abc1234") == "abc1234"


def test_f35_clone_blocks_private_hosts():
    assert _public_git_host("https://github.com/org/repo.git") is True
    assert _public_git_host("https://127.0.0.1/repo.git") is False
    assert _public_git_host("https://localhost/repo.git") is False
    assert _public_git_host("https://192.168.1.10/repo.git") is False
    assert _public_git_host("https://10.0.0.5/repo.git") is False
    assert _public_git_host("git@github.com:org/repo.git") is True


def test_f35_fake_backend_test_only():
    src = (ROOT / "backend/ide/service.py").read_text(encoding="utf-8")
    assert "PYTEST_CURRENT_TEST" in src
    assert "fake interdit hors tests" in src or "Fail-closed" in src
