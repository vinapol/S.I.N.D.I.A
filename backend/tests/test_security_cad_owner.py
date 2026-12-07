"""#42 / #43 — cad_delete_mesh confiné + contrôle propriétaire sessions/cad."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.cad_tools import cad_delete_mesh, cad_list_meshes


def test_cad_delete_refuses_raw_path_and_traversal(tmp_path: Path, monkeypatch):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep\n", encoding="utf-8")
    meshes = tmp_path / "meshes"
    meshes.mkdir()
    monkeypatch.setattr("tools.cad_tools._meshes_dir", lambda: meshes)

    out = cad_delete_mesh("alice", path=str(victim))
    assert not out["ok"]
    assert victim.read_text(encoding="utf-8").startswith("keep")

    bad = cad_delete_mesh("alice", mesh_id="../victim")
    assert not bad["ok"]
    assert victim.exists()

    bad_uuidish = cad_delete_mesh("alice", mesh_id="../../etc/passwd")
    assert not bad_uuidish["ok"]


def test_cad_delete_and_list_respect_owner(tmp_path: Path, monkeypatch):
    meshes = tmp_path / "meshes"
    meshes.mkdir()
    monkeypatch.setattr("tools.cad_tools._meshes_dir", lambda: meshes)

    mid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    meta = {
        "id": mid,
        "name": "box.stl",
        "path": str(meshes / f"{mid}.stl"),
        "user_id": "alice",
    }
    (meshes / f"{mid}.json").write_text(json.dumps(meta), encoding="utf-8")
    (meshes / f"{mid}.stl").write_bytes(b"solid x\nendsolid x\n")

    listed_bob = cad_list_meshes("bob")
    assert all(m.get("id") != mid for m in listed_bob.get("meshes") or [])

    listed_alice = cad_list_meshes("alice")
    assert any(m.get("id") == mid for m in listed_alice.get("meshes") or [])

    denied = cad_delete_mesh("bob", mesh_id=mid)
    assert denied.get("forbidden") is True
    assert (meshes / f"{mid}.stl").exists()

    ok = cad_delete_mesh("alice", mesh_id=mid)
    assert ok.get("ok") is True
    assert not (meshes / f"{mid}.stl").exists()


def test_sessions_handlers_forbid_foreign_owner(monkeypatch):
    import importlib

    from fastapi import HTTPException

    sessions_get = importlib.import_module("api.handlers.sessions.sessions_get")
    sessions_delete = importlib.import_module("api.handlers.sessions.sessions_delete")
    sessions_update = importlib.import_module("api.handlers.sessions.sessions_update")
    from api.schemas import SessionUpdate

    monkeypatch.setattr(
        sessions_get,
        "get_conversation",
        lambda sid, user_id=None: {
            "ok": False,
            "error": "accès refusé",
            "forbidden": True,
        },
    )
    with pytest.raises(HTTPException) as exc:
        sessions_get.sessions_get("victim-sess", user_id="attacker")
    assert exc.value.status_code == 403

    monkeypatch.setattr(
        sessions_delete,
        "delete_conversation",
        lambda sid, user_id=None: {
            "ok": False,
            "error": "accès refusé",
            "forbidden": True,
        },
    )
    with pytest.raises(HTTPException) as exc2:
        sessions_delete.sessions_delete("victim-sess", user_id="attacker")
    assert exc2.value.status_code == 403

    monkeypatch.setattr(
        "session.history.update_conversation",
        lambda *a, **k: {"ok": False, "forbidden": True},
    )
    body = SessionUpdate(user_id="attacker", title="hack")
    with pytest.raises(HTTPException) as exc3:
        sessions_update.sessions_update("victim-sess", body)
    assert exc3.value.status_code == 403
