"""Configuration IDE — tout désactivé par défaut (fail-closed)."""

from __future__ import annotations

import os
from pathlib import Path


def _truthy(raw: str | None, default: str = "0") -> bool:
    return (raw if raw is not None else default).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


def _csv_hosts(name: str) -> tuple[str, ...]:
    raw = os.getenv(name) or ""
    return tuple(
        h.strip().lower().rstrip(".")
        for h in raw.split(",")
        if h.strip()
    )


# Master switch — off by default.
IDE_ENABLED: bool = _truthy(os.getenv("IDE_ENABLED"), "0")

# Backend sélection : podman | bwrap | none | auto
_IDE_BACKEND_RAW = (os.getenv("IDE_BACKEND") or "none").strip().lower()
IDE_BACKEND: str = _IDE_BACKEND_RAW if _IDE_BACKEND_RAW else "none"

_DEFAULT_ROOT = Path.home() / ".local" / "share" / "sindia-ide"
SINDIA_IDE_ROOT: Path = Path(
    os.getenv("SINDIA_IDE_ROOT") or str(_DEFAULT_ROOT)
).expanduser().resolve()

# Soft per-workspace (du). Hard root: loop device (voir scripts/ide-setup-loop.sh).
IDE_DISK_MB: int = max(1, _int_env("IDE_DISK_MB", 2048))
IDE_MEMORY_MB: int = max(64, _int_env("IDE_MEMORY_MB", 2048))
IDE_CPUS: float = max(0.1, _float_env("IDE_CPUS", 2.0))
IDE_PIDS: int = max(16, _int_env("IDE_PIDS", 256))

IDE_EXEC_TIMEOUT_S: float = max(1.0, _float_env("IDE_EXEC_TIMEOUT_S", 120.0))
IDE_OUTPUT_MAX_BYTES: int = max(16, _int_env("IDE_OUTPUT_MAX_BYTES", 65536))

# Image locale qualifiée uniquement (pas de short-name → registry).
DEFAULT_IDE_IMAGE: str = "localhost/sindia-ide-base:0.1.0"
IDE_IMAGE: str = (os.getenv("IDE_IMAGE") or DEFAULT_IDE_IMAGE).strip() or DEFAULT_IDE_IMAGE

# HITL obligatoire pour actions sensibles (delete, install, etc.).
IDE_REQUIRE_HITL: bool = _truthy(os.getenv("IDE_REQUIRE_HITL"), "1")

# Portée HITL : all = toute op gated ; sensitive = install/export/clone/delete/…
# + proc_start avec port / nouvelle image. Défaut sensitive (P3 mergée).
# Fail-closed : si la sonde ne confirme pas network none + cgroups v2, → all.
_IDE_HITL_SCOPE_RAW = (os.getenv("IDE_HITL_SCOPE") or "sensitive").strip().lower()
IDE_HITL_SCOPE: str = (
    _IDE_HITL_SCOPE_RAW if _IDE_HITL_SCOPE_RAW in {"all", "sensitive"} else "sensitive"
)

# Hôtes supplémentaires pour le proxy d'install (CSV), union avec la liste par défaut.
IDE_INSTALL_ALLOWLIST: tuple[str, ...] = _csv_hosts("IDE_INSTALL_ALLOWLIST")

# Versions exactes obligatoires pour ide.install (refus des plages ^ ~ >= *).
IDE_REQUIRE_PACKAGE_PINS: bool = _truthy(os.getenv("IDE_REQUIRE_PACKAGE_PINS"), "1")

# Garde espace libre hôte (MiB) avant écriture.
IDE_HOST_FREE_MIN_MB: int = max(64, _int_env("IDE_HOST_FREE_MIN_MB", 512))

# Processus longs (ide.proc_*) — lifetime / idle / max concurrent par workspace.
IDE_PROC_MAX_S: float = max(1.0, _float_env("IDE_PROC_MAX_S", 3600.0))
IDE_PROC_IDLE_S: float = max(1.0, _float_env("IDE_PROC_IDLE_S", 600.0))
IDE_PROC_MAX: int = max(1, _int_env("IDE_PROC_MAX", 3))
IDE_PROC_LOG_BYTES: int = max(1024, _int_env("IDE_PROC_LOG_BYTES", 65536))


def is_qualified_ide_image(image: str | None) -> bool:
    """True si l'image a un préfixe registre/namespace (ex. ``localhost/...``)."""
    img = (image or "").strip()
    if not img:
        return False
    name = img.split("@", 1)[0]
    # strip tag : registry/repo:tag → registry/repo
    if name.startswith("sha256:"):
        return True
    # Unqualified short name (alpine, sindia-ide-base) : pas de slash.
    return "/" in name


def resolve_ide_image(image: str | None = None) -> str:
    """Retourne une image qualifiée ou lève ``ValueError`` si short-name."""
    img = (image if image is not None else IDE_IMAGE) or DEFAULT_IDE_IMAGE
    img = str(img).strip() or DEFAULT_IDE_IMAGE
    if not is_qualified_ide_image(img):
        raise ValueError(
            f"IDE_IMAGE non qualifiée refusée: {img!r} "
            f"(attendu ex. {DEFAULT_IDE_IMAGE!r}, pas de short-name registry)"
        )
    return img


def reload_from_env() -> None:
    """Recharge les globals depuis l'environnement (tests)."""
    global IDE_ENABLED, IDE_BACKEND, SINDIA_IDE_ROOT
    global IDE_DISK_MB, IDE_MEMORY_MB, IDE_CPUS, IDE_PIDS
    global IDE_EXEC_TIMEOUT_S, IDE_OUTPUT_MAX_BYTES, IDE_IMAGE
    global IDE_REQUIRE_HITL, IDE_HITL_SCOPE, IDE_INSTALL_ALLOWLIST, IDE_REQUIRE_PACKAGE_PINS
    global IDE_HOST_FREE_MIN_MB
    global IDE_PROC_MAX_S, IDE_PROC_IDLE_S, IDE_PROC_MAX, IDE_PROC_LOG_BYTES

    IDE_ENABLED = _truthy(os.getenv("IDE_ENABLED"), "0")
    raw = (os.getenv("IDE_BACKEND") or "none").strip().lower()
    IDE_BACKEND = raw if raw else "none"
    SINDIA_IDE_ROOT = Path(
        os.getenv("SINDIA_IDE_ROOT") or str(_DEFAULT_ROOT)
    ).expanduser().resolve()
    IDE_DISK_MB = max(1, _int_env("IDE_DISK_MB", 2048))
    IDE_MEMORY_MB = max(64, _int_env("IDE_MEMORY_MB", 2048))
    IDE_CPUS = max(0.1, _float_env("IDE_CPUS", 2.0))
    IDE_PIDS = max(16, _int_env("IDE_PIDS", 256))
    IDE_EXEC_TIMEOUT_S = max(1.0, _float_env("IDE_EXEC_TIMEOUT_S", 120.0))
    IDE_OUTPUT_MAX_BYTES = max(16, _int_env("IDE_OUTPUT_MAX_BYTES", 65536))
    IDE_IMAGE = (os.getenv("IDE_IMAGE") or DEFAULT_IDE_IMAGE).strip() or DEFAULT_IDE_IMAGE
    IDE_REQUIRE_HITL = _truthy(os.getenv("IDE_REQUIRE_HITL"), "1")
    scope_raw = (os.getenv("IDE_HITL_SCOPE") or "sensitive").strip().lower()
    IDE_HITL_SCOPE = scope_raw if scope_raw in {"all", "sensitive"} else "sensitive"
    IDE_INSTALL_ALLOWLIST = _csv_hosts("IDE_INSTALL_ALLOWLIST")
    IDE_REQUIRE_PACKAGE_PINS = _truthy(os.getenv("IDE_REQUIRE_PACKAGE_PINS"), "1")
    IDE_HOST_FREE_MIN_MB = max(64, _int_env("IDE_HOST_FREE_MIN_MB", 512))
    IDE_PROC_MAX_S = max(1.0, _float_env("IDE_PROC_MAX_S", 3600.0))
    IDE_PROC_IDLE_S = max(1.0, _float_env("IDE_PROC_IDLE_S", 600.0))
    IDE_PROC_MAX = max(1, _int_env("IDE_PROC_MAX", 3))
    IDE_PROC_LOG_BYTES = max(1024, _int_env("IDE_PROC_LOG_BYTES", 65536))
