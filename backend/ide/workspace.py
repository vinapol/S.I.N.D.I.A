"""CRUD workspaces IDE — isolés par user_id (delete sensible — HITL)."""

from __future__ import annotations

import shutil
import time
from typing import Any

from ide import config
from ide.paths import (
    PathError,
    assert_workspace_owner,
    ensure_workspace_dir,
    ide_root,
    resolve_user_id,
    validate_slug,
    workspace_dir,
)
from ide.quota import quota_snapshot
from ide.types import error_result, make_result


def create_workspace(slug: str, user_id: str | None = None) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        uid = resolve_user_id(user_id)
        safe = validate_slug(slug)
        path = ensure_workspace_dir(safe, user_id=uid)
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            files_changed=[],
            quota=quota_snapshot(path),
            slug=safe,
            user_id=uid,
            path=str(path),
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def list_workspaces(user_id: str | None = None) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        uid = resolve_user_id(user_id)
        root = ide_root() / "ws" / uid
        items: list[dict[str, Any]] = []
        if root.is_dir():
            for child in sorted(root.iterdir()):
                if not child.is_dir() or child.is_symlink():
                    continue
                try:
                    validate_slug(child.name)
                except PathError:
                    continue
                snap = quota_snapshot(child)
                items.append(
                    {
                        "slug": child.name,
                        "path": str(child),
                        "user_id": uid,
                        "used_bytes": snap.get("used_bytes", 0),
                    }
                )
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            workspaces=items,
            user_id=uid,
            quota={"host_free_bytes": quota_snapshot(config.SINDIA_IDE_ROOT).get("host_free_bytes")},
        )
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def delete_workspace(slug: str, *, confirm: bool = False, user_id: str | None = None) -> dict[str, Any]:
    """Suppression destructive. ``confirm=True`` requis ; HITL externe plus tard."""
    t0 = time.monotonic()
    try:
        if config.IDE_REQUIRE_HITL and not confirm:
            return error_result(
                "delete nécessite confirm=True (HITL)",
                duration_ms=_ms(t0),
            )
        uid = resolve_user_id(user_id)
        safe = validate_slug(slug)
        path = assert_workspace_owner(safe, user_id=uid)
        ws_root = (ide_root() / "ws" / uid).resolve()
        resolved = path.resolve()
        if resolved.parent != ws_root:
            return error_result("chemin workspace suspect", duration_ms=_ms(t0))
        shutil.rmtree(resolved)
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            files_changed=[safe],
            slug=safe,
            user_id=uid,
            deleted=True,
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
