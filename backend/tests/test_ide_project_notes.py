"""Notes de workspace : relues en session, mémoire en source=user."""

from __future__ import annotations

from ide import config
from ide.backend_fake import FakeBackend
from ide.paths import set_active_user_id, reset_active_user_id
from ide.project_notes import save_notes, read_for_session
from ide.service import IdeService, reset_ide_service_for_tests

UID = "moise"


def test_notes_saved_as_user_and_reread(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    config.reload_from_env()
    reset_ide_service_for_tests()
    captured: dict = {}

    def fake_create(content, tags, user_id, source="user", confiance=1.0, **kwargs):
        captured["content"] = content
        captured["tags"] = tags
        captured["user_id"] = user_id
        captured["channel"] = kwargs.get("channel")
        captured["claimed_source"] = source
        return {"ok": True, "source": "user", "id": "fact-1"}

    monkeypatch.setattr("memory.create_memory.create_memory", fake_create)
    svc = IdeService(backend=FakeBackend(root=root), force_enabled=True)
    svc.create_workspace("portfolio", user_id=UID)
    token = set_active_user_id(UID)
    try:
        out = save_notes(
            "portfolio",
            UID,
            {
                "stack": "React, TypeScript, Vite",
                "conventions": "composants en PascalCase",
                "do_not_touch": "fichiers générés dans dist/",
                "portfolio_projects": "site vitrine",
                "positioning": "freelance front",
            },
        )
    finally:
        reset_active_user_id(token)
    assert out["ok"] is True
    assert out["channel"] == "user"
    assert out["source"] == "user"
    assert captured["channel"] == "user"
    assert "React" in captured["content"]

    token = set_active_user_id(UID)
    try:
        again = read_for_session("portfolio", UID)
    finally:
        reset_active_user_id(token)
    assert again["present"] is True
    assert again["notes"]["do_not_touch"].startswith("fichiers")
    assert "Positionnement" in again["text"]
    reset_ide_service_for_tests()
    config.reload_from_env()
