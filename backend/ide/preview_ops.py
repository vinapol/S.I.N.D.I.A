"""Build statique + lecture seule de ``dist/`` — pas de serveur de dev.

SINDIA lance ``npm run build`` dans le conteneur (réseau none).
Le backend sert ensuite les fichiers sous ``/ide/preview/<slug>/``.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ide.backend_base import ExecBackend
from ide.paths import PathError, resolve_in_workspace, workspace_dir
from ide.types import error_result

# CSP stricte : le preview ne parle à rien d'autre que lui-même.
PREVIEW_CSP = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'none'"
)

_BUILD_ARGV = ["npm", "run", "build"]


def build_preview(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """``npm run build`` uniquement. Aucun ``vite`` / serveur de dev."""
    t0 = time.monotonic()
    try:
        ws = workspace_dir(slug)
        if not ws.is_dir():
            return error_result(f"workspace absent: {slug}", duration_ms=_ms(t0))
        result = backend.exec(slug, list(_BUILD_ARGV), cwd=".", timeout_s=timeout_s)
        out = dict(result) if isinstance(result, dict) else error_result("exec invalide")
        out["argv"] = list(_BUILD_ARGV)
        out["dev_server"] = False
        out["network"] = "none"
        out.setdefault("duration_ms", _ms(t0))
        return out
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def resolve_dist_file(slug: str, rel: str | None) -> Path:
    """Fichier régulier sous ``dist/`` — refuse l'échappement."""
    raw = (rel or "index.html").strip().lstrip("/")
    if not raw:
        raw = "index.html"
    if raw.startswith("/") or "\\" in raw:
        raise PathError("chemin absolu refusé")
    # Interdit même si resolve_in_workspace recollerait dans le workspace.
    if ".." in Path(raw).parts:
        raise PathError("path traversal refusé")
    target = resolve_in_workspace(slug, f"dist/{raw}", must_exist=True)
    dist = (workspace_dir(slug) / "dist").resolve()
    resolved = target.resolve()
    if resolved != dist and dist not in resolved.parents:
        raise PathError("path traversal refusé")
    if not resolved.is_file() or resolved.is_symlink():
        raise PathError("fichier preview absent")
    return resolved


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
