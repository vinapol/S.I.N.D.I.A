"""Projets unifiés pro/code + filtrage conversations.project_id."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from session import store
from session import projects as proj


def test_create_pro_without_path_ok():
    uid = f"test-proj-{uuid4().hex[:8]}"
    out = proj.create_project(
        user_id=uid,
        name="Client Demo",
        kind="pro",
        description="offre + suivi",
        activate=True,
    )
    assert out.get("ok") is True, out
    p = out["project"]
    assert p["kind"] == "pro"
    assert p["root_path"] is None
    assert p["active"] is True
    assert p["description"] == "offre + suivi"

    listed = proj.list_projects(uid)
    assert any(x["id"] == p["id"] for x in listed["projects"])

    cleared = proj.clear_active_project(uid)
    assert cleared.get("ok") is True
    assert proj.get_active_project(uid) is None

    proj.delete_project(uid, p["id"])


def test_create_code_without_path_bootstraps_workspace():
    """Sans root_path : bootstrap d'un workspace + README de démarrage."""
    import pytest

    try:
        from db import get_connection

        conn = get_connection()
        conn.close()
    except Exception as exc:  # noqa: BLE001 — skip si stack PG absente
        pytest.skip(f"Postgres indisponible: {exc}")

    uid = f"test-proj-{uuid4().hex[:8]}"
    out = proj.create_project(
        user_id=uid,
        name="Repo X",
        kind="code",
        activate=False,
    )
    assert out.get("ok") is True, out
    p = out["project"]
    assert p["kind"] == "code"
    assert p["root_path"]
    assert Path(p["root_path"]).is_dir()
    assert out.get("starter")
    proj.delete_project(uid, p["id"])


def test_create_code_with_valid_path_ok():
    uid = f"test-proj-{uuid4().hex[:8]}"
    root = Path(__file__).resolve().parent  # dossier existant
    out = proj.create_project(
        user_id=uid,
        name="Repo Test",
        kind="code",
        root_path=str(root),
        stack="python",
        activate=True,
    )
    assert out.get("ok") is True, out
    p = out["project"]
    assert p["kind"] == "code"
    assert p["root_path"]
    assert Path(p["root_path"]).is_dir()

    act = proj.activate_project(uid, p["id"])
    assert act.get("ok") is True
    active = proj.get_active_project(uid)
    assert active and active["id"] == p["id"]

    proj.delete_project(uid, p["id"])


def test_conversations_scoped_by_project_id():
    uid = f"test-conv-scope-{uuid4().hex[:8]}"
    created = proj.create_project(
        user_id=uid,
        name="Scope Pro",
        kind="pro",
        activate=False,
    )
    assert created.get("ok") is True, created
    pid = created["project"]["id"]

    base_id = str(uuid4())
    store.ensure(base_id, user_id=uid, title="base", project_id=None)
    store.save(base_id, [{"role": "user", "content": "hors projet"}], user_id=uid)

    proj_id = str(uuid4())
    store.ensure(proj_id, user_id=uid, title="projet", project_id=pid)
    store.save(
        proj_id,
        [{"role": "user", "content": "dans projet"}],
        user_id=uid,
        project_id=pid,
    )

    base_list = store.list_for_user(uid, scope="base")
    base_ids = {c["id"] for c in base_list}
    assert base_id in base_ids
    assert proj_id not in base_ids

    proj_list = store.list_for_user(uid, project_id=pid, scope="project")
    proj_ids = {c["id"] for c in proj_list}
    assert proj_id in proj_ids
    assert base_id not in proj_ids

    # cleanup
    store.delete(base_id)
    store.delete(proj_id)
    proj.delete_project(uid, pid)
