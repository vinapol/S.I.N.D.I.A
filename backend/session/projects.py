"""Registre multi-projets pour assistance code (prépare GitHub/GitLab)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _ensure(conn: Any) -> None:
    from exploration.code_challenges import ensure_schema

    ensure_schema(conn)


def _row(r: Any) -> dict[str, Any]:
    if not isinstance(r, dict):
        return {}
    targets = r.get("targets") or []
    ignore = r.get("ignore_globs") or []
    return {
        "id": str(r["id"]),
        "user_id": r["user_id"],
        "name": r["name"],
        "root_path": r["root_path"],
        "stack": r.get("stack") or "fullstack",
        "targets": list(targets) if not isinstance(targets, list) else targets,
        "test_cmd": r.get("test_cmd"),
        "lint_cmd": r.get("lint_cmd"),
        "ignore_globs": list(ignore) if not isinstance(ignore, list) else ignore,
        "active": bool(r.get("active")),
        "remote_provider": r.get("remote_provider"),
        "remote_url": r.get("remote_url"),
        "default_branch": r.get("default_branch") or "main",
        "clone_path": r.get("clone_path"),
        "created_at": r["created_at"].isoformat()
        if r.get("created_at") and hasattr(r["created_at"], "isoformat")
        else r.get("created_at"),
    }


def list_projects(user_id: str = "moise") -> dict[str, Any]:
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        rows = conn.execute(
            """
            SELECT id::text AS id, user_id, name, root_path, stack, targets,
                   test_cmd, lint_cmd, ignore_globs, active, remote_provider,
                   remote_url, default_branch, clone_path, created_at
            FROM code_projects
            WHERE user_id = %s
            ORDER BY active DESC, name ASC
            """,
            (user_id,),
        ).fetchall()
        return {"ok": True, "projects": [_row(r) for r in rows]}
    except Exception as exc:
        return {"ok": False, "projects": [], "error": str(exc)}
    finally:
        conn.close()


def get_active_project(user_id: str = "moise") -> dict[str, Any] | None:
    out = list_projects(user_id)
    for p in out.get("projects") or []:
        if p.get("active"):
            return p
    return None


def create_project(
    *,
    user_id: str,
    name: str,
    root_path: str,
    stack: str = "fullstack",
    targets: list[str] | None = None,
    test_cmd: str | None = None,
    lint_cmd: str | None = None,
    ignore_globs: list[str] | None = None,
    remote_provider: str | None = None,
    remote_url: str | None = None,
    default_branch: str = "main",
    clone_path: str | None = None,
    activate: bool = False,
) -> dict[str, Any]:
    root = str(Path(root_path).expanduser().resolve())
    if not Path(root).is_dir():
        return {"ok": False, "error": f"root_path introuvable : {root}"}
    if stack not in ("python", "react", "fullstack"):
        return {"ok": False, "error": "stack invalide"}
    if remote_provider and remote_provider not in ("github", "gitlab"):
        return {"ok": False, "error": "remote_provider invalide"}

    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        if activate:
            conn.execute(
                "UPDATE code_projects SET active = FALSE WHERE user_id = %s",
                (user_id,),
            )
        row = conn.execute(
            """
            INSERT INTO code_projects
                (user_id, name, root_path, stack, targets, test_cmd, lint_cmd,
                 ignore_globs, active, remote_provider, remote_url,
                 default_branch, clone_path)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id::text AS id, user_id, name, root_path, stack, targets,
                      test_cmd, lint_cmd, ignore_globs, active, remote_provider,
                      remote_url, default_branch, clone_path, created_at
            """,
            (
                user_id,
                name.strip(),
                root,
                stack,
                targets or [],
                test_cmd,
                lint_cmd,
                ignore_globs or [],
                activate,
                remote_provider,
                remote_url,
                default_branch or "main",
                clone_path,
            ),
        ).fetchone()
        conn.commit()
        return {"ok": True, "project": _row(row)}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def activate_project(user_id: str, project_id: str) -> dict[str, Any]:
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        conn.execute(
            "UPDATE code_projects SET active = FALSE WHERE user_id = %s",
            (user_id,),
        )
        row = conn.execute(
            """
            UPDATE code_projects
            SET active = TRUE, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND id::text = %s
            RETURNING id::text AS id, user_id, name, root_path, stack, targets,
                      test_cmd, lint_cmd, ignore_globs, active, remote_provider,
                      remote_url, default_branch, clone_path, created_at
            """,
            (user_id, project_id),
        ).fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": "projet introuvable"}
        conn.commit()
        return {"ok": True, "project": _row(row)}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def update_project(user_id: str, project_id: str, **fields: Any) -> dict[str, Any]:
    allowed = {
        "name", "root_path", "stack", "targets", "test_cmd", "lint_cmd",
        "ignore_globs", "remote_provider", "remote_url", "default_branch", "clone_path",
    }
    sets = []
    params: list[Any] = []
    for k, v in fields.items():
        if k not in allowed or v is None:
            continue
        if k == "root_path":
            v = str(Path(v).expanduser().resolve())
        sets.append(f"{k} = %s")
        params.append(v)
    if not sets:
        return {"ok": False, "error": "aucun champ à mettre à jour"}
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        params.extend([user_id, project_id])
        row = conn.execute(
            f"""
            UPDATE code_projects SET {', '.join(sets)}, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND id::text = %s
            RETURNING id::text AS id, user_id, name, root_path, stack, targets,
                      test_cmd, lint_cmd, ignore_globs, active, remote_provider,
                      remote_url, default_branch, clone_path, created_at
            """,
            params,
        ).fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": "projet introuvable"}
        conn.commit()
        return {"ok": True, "project": _row(row)}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def delete_project(user_id: str, project_id: str) -> dict[str, Any]:
    from db import get_connection

    conn = get_connection()
    try:
        _ensure(conn)
        row = conn.execute(
            "DELETE FROM code_projects WHERE user_id = %s AND id::text = %s RETURNING id",
            (user_id, project_id),
        ).fetchone()
        conn.commit()
        if not row:
            return {"ok": False, "error": "projet introuvable"}
        return {"ok": True}
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        conn.close()


def default_sindia_project(user_id: str = "moise") -> dict[str, Any]:
    """Enregistre le repo SINDIA s'il n'existe pas encore."""
    backend = Path(__file__).resolve().parent.parent
    root = backend.parent  # sindia/
    existing = list_projects(user_id)
    for p in existing.get("projects") or []:
        if Path(p["root_path"]).resolve() == root.resolve():
            return {"ok": True, "project": p, "created": False}
    return create_project(
        user_id=user_id,
        name="SINDIA",
        root_path=str(root),
        stack="fullstack",
        targets=["backend", "frontend/src"],
        test_cmd="cd backend && ../.venv/bin/python -m pytest -q",
        activate=not any(p.get("active") for p in (existing.get("projects") or [])),
    )


def exploration_targets_for_user(user_id: str = "moise") -> tuple[str | None, list[str], Path | None]:
    """Retourne (project_id, targets relatifs, root Path) pour N1."""
    proj = get_active_project(user_id)
    if not proj:
        return None, ["backend", "frontend/src"], None
    root = Path(proj["root_path"])
    targets = proj.get("targets") or []
    if not targets:
        # heuristique
        for cand in ("backend", "frontend/src", "src", "app"):
            if (root / cand).exists():
                targets.append(cand)
        if not targets:
            targets = ["."]
    return proj["id"], targets, root
