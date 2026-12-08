"""Build statique + lecture seule de ``dist/`` — pas de serveur de dev.

SINDIA lance ``npm run build`` dans le conteneur (``--network none``).
Le backend sert ensuite les fichiers sous ``/ide/preview/<slug>/``.

Sécurité (Ultron) :
- CSP ``sandbox allow-scripts`` (sans allow-same-origin) + headers d'isolation
- ``dist/`` et chaque composant ouverts sans suivre les symlinks
- Build : réseau none, délai max, HITL si ``IDE_REQUIRE_HITL``
"""

from __future__ import annotations

import os
import secrets
import stat
import time
import uuid
from pathlib import Path
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import (
    PathError,
    open_regular_in_workspace,
    validate_slug,
    workspace_dir,
)
from ide.types import error_result, make_result

# sandbox sans allow-same-origin → origine opaque (pas d'accès cookies session).
PREVIEW_CSP = (
    "sandbox allow-scripts; "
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

PREVIEW_ISOLATION_HEADERS = {
    "Content-Security-Policy": PREVIEW_CSP,
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Referrer-Policy": "no-referrer",
}

_BUILD_ARGV = ["npm", "run", "build"]
DEFAULT_HITL_TTL_S = 3600.0

_proposals: dict[str, dict[str, Any]] = {}
_approval_tokens: dict[str, dict[str, Any]] = {}


def reset_preview_proposals_for_tests() -> None:
    _proposals.clear()
    _approval_tokens.clear()


def build_preview(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None = None,
    user_id: str = "",
    approved: bool = False,
) -> dict[str, Any]:
    """``npm run build`` uniquement. Aucun ``vite`` / serveur de dev.

    Si ``IDE_REQUIRE_HITL`` et pas ``approved`` : ``needs_hitl``.
    Exécution réelle : ``--network none`` + délai borné.
    """
    t0 = time.monotonic()
    try:
        safe_slug = validate_slug(slug)
        ws = workspace_dir(safe_slug)
        if not ws.is_dir():
            return error_result(f"workspace absent: {safe_slug}", duration_ms=_ms(t0))

        pkg_path = ws / "package.json"
        pkg_sha = ""
        if pkg_path.is_file() and not pkg_path.is_symlink():
            from ide.npm_lock_validate import sha256_file

            pkg_sha = sha256_file(pkg_path)

        if config.IDE_REQUIRE_HITL and not approved:
            proposal_id = str(uuid.uuid4())
            uid = (user_id or "").strip()
            proposal = {
                "proposal_id": proposal_id,
                "kind": "ide_preview_build",
                "status": "pending",
                "slug": safe_slug,
                "user_id": uid,
                "argv": list(_BUILD_ARGV),
                "network": "none",
                "package_json_sha256": pkg_sha,
                "created_at": time.time(),
                "expires_at": time.time() + DEFAULT_HITL_TTL_S,
            }
            _proposals[proposal_id] = {
                **proposal,
                "backend_name": getattr(backend, "name", "unknown"),
            }
            public = {k: v for k, v in proposal.items() if k != "backend_name"}
            return make_result(
                status="needs_hitl",
                exit_code=None,
                duration_ms=_ms(t0),
                proposal=public,
                proposal_id=proposal_id,
                hitl_pending=True,
                argv=list(_BUILD_ARGV),
                network="none",
                dev_server=False,
                stdout="HITL: npm run build (--network none)",
            )

        return _execute_build(
            backend, safe_slug, timeout_s=timeout_s, t0=t0, proposal_id=None
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def approve_preview_build(
    proposal_id: str,
    *,
    user_id: str = "",
    ttl_s: float = DEFAULT_HITL_TTL_S,
) -> dict[str, Any]:
    """Canal humain : pending → approved + jeton one-shot."""
    t0 = time.monotonic()
    key = (proposal_id or "").strip()
    uid = (user_id or "").strip()
    if not key:
        return error_result("proposal_id requis", duration_ms=_ms(t0))
    if not uid:
        return error_result("user_id requis", duration_ms=_ms(t0))
    prop = _proposals.get(key)
    if prop is None:
        return error_result("proposition inconnue", duration_ms=_ms(t0))
    if prop.get("user_id") and prop.get("user_id") != uid:
        return error_result("user_mismatch", duration_ms=_ms(t0))
    if prop.get("status") != "pending":
        return error_result(
            f"proposition non approuvable (status={prop.get('status')})",
            duration_ms=_ms(t0),
        )
    now = time.time()
    if now > float(prop.get("expires_at") or 0):
        prop["status"] = "expired"
        return error_result("proposition expirée", duration_ms=_ms(t0))
    token = secrets.token_urlsafe(32)
    prop["status"] = "approved"
    prop["approved_at"] = now
    prop["user_id"] = uid
    _approval_tokens[token] = {
        "proposal_id": key,
        "user_id": uid,
        "created_at": now,
        "expires_at": now + max(1.0, float(ttl_s)),
        "consumed": False,
    }
    return make_result(
        status="ok",
        duration_ms=_ms(t0),
        proposal_id=key,
        approval_token=token,
        approved=True,
    )


def execute_approved_preview_build(
    backend: ExecBackend,
    slug: str,
    token: str,
    *,
    timeout_s: float | None = None,
    user_id: str = "",
) -> dict[str, Any]:
    """Exécute le build après HITL (jeton one-shot)."""
    t0 = time.monotonic()
    approval = (token or "").strip()
    uid = (user_id or "").strip()
    if not approval:
        return error_result("approval_token requis", duration_ms=_ms(t0))
    tok = _approval_tokens.get(approval)
    if tok is None:
        return error_result("approval_token inconnu", duration_ms=_ms(t0))
    if tok.get("consumed"):
        return error_result("approval_token déjà consommé", duration_ms=_ms(t0))
    now = time.time()
    if now > float(tok.get("expires_at") or 0):
        return error_result("approval_token expiré", duration_ms=_ms(t0))
    if uid and tok.get("user_id") and tok["user_id"] != uid:
        return error_result("user_mismatch", duration_ms=_ms(t0))
    key = str(tok.get("proposal_id") or "")
    prop = _proposals.get(key)
    if prop is None:
        return error_result("proposition inconnue", duration_ms=_ms(t0))
    if prop.get("status") != "approved":
        return error_result(
            f"proposition non exécutable (status={prop.get('status')})",
            duration_ms=_ms(t0),
        )
    if slug and prop.get("slug") and slug != prop["slug"]:
        return error_result("slug mismatch", duration_ms=_ms(t0))
    tok["consumed"] = True
    result = _execute_build(
        backend,
        str(prop.get("slug") or slug),
        timeout_s=timeout_s,
        t0=t0,
        proposal_id=key,
        expected_package_json_sha=str(prop.get("package_json_sha256") or "") or None,
    )
    if result.get("status") == "ok":
        prop["status"] = "executed"
        prop["executed_at"] = time.time()
    out = dict(result)
    out["proposal_id"] = key
    out["approved"] = True
    return out


def _execute_build(
    backend: ExecBackend,
    slug: str,
    *,
    timeout_s: float | None,
    t0: float,
    proposal_id: str | None,
    expected_package_json_sha: str | None = None,
) -> dict[str, Any]:
    if expected_package_json_sha:
        try:
            from ide.npm_lock_validate import LockfileError, assert_package_json_unchanged

            ws = workspace_dir(slug)
            assert_package_json_unchanged(ws / "package.json", expected_package_json_sha)
        except (PathError, LockfileError, OSError) as exc:
            return error_result(str(exc), duration_ms=_ms(t0), rejected=True)

    max_t = float(getattr(config, "IDE_EXEC_TIMEOUT_S", 120.0))
    effective = min(float(timeout_s) if timeout_s is not None else max_t, max_t)
    # Force network none — jamais pasta / autre.
    exec_kwargs: dict[str, Any] = {
        "cwd": ".",
        "timeout_s": effective,
    }
    # PodmanBackend.exec accepte network= ; on force none si supporté.
    try:
        result = backend.exec(
            slug, list(_BUILD_ARGV), network="none", **exec_kwargs
        )
    except TypeError:
        result = backend.exec(slug, list(_BUILD_ARGV), **exec_kwargs)
    out = dict(result) if isinstance(result, dict) else error_result("exec invalide")
    out["argv"] = list(_BUILD_ARGV)
    out["dev_server"] = False
    out["network"] = "none"
    out["proposal_id"] = proposal_id
    if expected_package_json_sha:
        out["package_json_sha256"] = expected_package_json_sha
    out.setdefault("duration_ms", _ms(t0))
    return out


def resolve_dist_file(slug: str, rel: str | None) -> Path:
    """Fichier régulier sous ``dist/`` — aucun symlink suivi (Ultron)."""
    safe_slug = validate_slug(slug)
    raw = (rel or "index.html").strip().lstrip("/")
    if not raw:
        raw = "index.html"
    if raw.startswith("/") or "\\" in raw:
        raise PathError("chemin absolu refusé")
    if ".." in Path(raw).parts:
        raise PathError("path traversal refusé")

    ws = workspace_dir(safe_slug)
    if not ws.is_dir():
        raise PathError(f"workspace absent: {safe_slug}")

    dist = ws / "dist"
    # Refuse dist s'il est un lien (même vers l'intérieur).
    try:
        st = os.lstat(dist)
    except FileNotFoundError as exc:
        raise PathError("dist absent") from exc
    if stat.S_ISLNK(st.st_mode):
        raise PathError("dist symlink refusé")
    if not stat.S_ISDIR(st.st_mode):
        raise PathError("dist n'est pas un répertoire")

    rel_under_dist = f"dist/{raw}"
    fd, st_file = open_regular_in_workspace(safe_slug, rel_under_dist)
    try:
        if not stat.S_ISREG(st_file.st_mode):
            raise PathError("fichier preview absent")
        # Recompose un Path stable sous le workspace (fd déjà contrôlé).
        target = (ws / rel_under_dist).resolve(strict=False)
        # Vérifie que le path logique reste sous dist réel (sans suivre dist).
        dist_real = dist.resolve(strict=False)
        try:
            target.relative_to(dist_real)
        except ValueError as exc:
            raise PathError("path traversal refusé") from exc
        return Path(os.path.join(str(ws), *Path(rel_under_dist).parts))
    finally:
        os.close(fd)


def open_dist_file_fd(slug: str, rel: str | None) -> tuple[int, str]:
    """Ouvre le fichier preview (fd) + content-type hint path. Caller ferme fd."""
    safe_slug = validate_slug(slug)
    raw = (rel or "index.html").strip().lstrip("/") or "index.html"
    if ".." in Path(raw).parts or raw.startswith("/") or "\\" in raw:
        raise PathError("path traversal refusé")
    ws = workspace_dir(safe_slug)
    dist = ws / "dist"
    try:
        st = os.lstat(dist)
    except FileNotFoundError as exc:
        raise PathError("dist absent") from exc
    if stat.S_ISLNK(st.st_mode):
        raise PathError("dist symlink refusé")
    if not stat.S_ISDIR(st.st_mode):
        raise PathError("dist n'est pas un répertoire")
    rel_under_dist = f"dist/{raw}"
    fd, st_file = open_regular_in_workspace(safe_slug, rel_under_dist)
    if not stat.S_ISREG(st_file.st_mode):
        os.close(fd)
        raise PathError("fichier preview absent")
    return fd, rel_under_dist


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
