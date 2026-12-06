"""Quota disque soft (du) + garde espace libre hôte."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from ide import config


def workspace_usage_bytes(ws: Path) -> int:
    """Somme des tailles de fichiers sous ``ws`` (suit les dirs, ignore erreurs)."""
    total = 0
    root = Path(ws)
    if not root.exists():
        return 0
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            fp = Path(dirpath) / name
            try:
                if fp.is_symlink():
                    continue
                total += fp.stat().st_size
            except OSError:
                continue
    return total


def host_free_bytes(path: Path | None = None) -> int:
    target = path or config.SINDIA_IDE_ROOT
    try:
        target.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(str(target))
        return int(usage.free)
    except OSError:
        return 0


def quota_snapshot(ws: Path | None = None) -> dict[str, Any]:
    used = workspace_usage_bytes(ws) if ws is not None else 0
    limit = int(config.IDE_DISK_MB) * 1024 * 1024
    free_host = host_free_bytes(ws or config.SINDIA_IDE_ROOT)
    min_host = int(config.IDE_HOST_FREE_MIN_MB) * 1024 * 1024
    return {
        "used_bytes": used,
        "limit_bytes": limit,
        "limit_mb": int(config.IDE_DISK_MB),
        "over_soft": used > limit,
        "host_free_bytes": free_host,
        "host_free_min_bytes": min_host,
        "host_low": free_host < min_host,
    }


def check_write_allowed(
    ws: Path,
    *,
    additional_bytes: int = 0,
) -> tuple[bool, dict[str, Any], str | None]:
    """Bloque si soft quota dépassé ou espace hôte trop bas.

    ``additional_bytes`` estime la taille d'une écriture imminente.
    """
    snap = quota_snapshot(ws)
    projected = int(snap["used_bytes"]) + max(0, int(additional_bytes))
    snap["projected_bytes"] = projected
    if snap["host_low"]:
        return False, snap, "espace disque hôte insuffisant"
    limit = int(snap["limit_bytes"])
    if projected > limit:
        return False, snap, (
            f"quota soft dépassé ({projected} > {limit} bytes, "
            f"IDE_DISK_MB={config.IDE_DISK_MB})"
        )
    return True, snap, None
