"""Chemins workspace IDE — isolés par user_id : ``ws/<user_id>/<slug>``.

Anti-symlink-escape ; ``user_id`` requis (ContextVar ou argument explicite).
"""

from __future__ import annotations

import contextvars
import os
import re
import stat
from pathlib import Path

from ide import config

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_USER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

_active_user_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "ide_active_user_id", default=None
)


class PathError(ValueError):
    """Chemin / slug invalide (interne — les façades convertissent en result)."""


def validate_slug(slug: str) -> str:
    raw = (slug or "").strip()
    if not _SLUG_RE.match(raw):
        raise PathError(
            f"slug invalide {slug!r} (attendu [a-z0-9][a-z0-9_-]{{0,62}})"
        )
    return raw


def validate_user_id(user_id: str) -> str:
    raw = (user_id or "").strip()
    if not raw or not _USER_RE.match(raw):
        raise PathError("user_id invalide ou manquant")
    return raw


def set_active_user_id(user_id: str) -> contextvars.Token:
    uid = validate_user_id(user_id)
    return _active_user_id.set(uid)


def reset_active_user_id(token: contextvars.Token) -> None:
    _active_user_id.reset(token)


def get_active_user_id() -> str | None:
    return _active_user_id.get()


def resolve_user_id(user_id: str | None = None) -> str:
    uid = (user_id or "").strip() or (_active_user_id.get() or "")
    return validate_user_id(uid)


def ide_root() -> Path:
    root = Path(config.SINDIA_IDE_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def workspace_dir(slug: str, user_id: str | None = None) -> Path:
    """Retourne ``SINDIA_IDE_ROOT/ws/<user_id>/<slug>``."""
    uid = resolve_user_id(user_id)
    safe = validate_slug(slug)
    return ide_root() / "ws" / uid / safe


def ensure_workspace_dir(slug: str, user_id: str | None = None) -> Path:
    path = workspace_dir(slug, user_id=user_id)
    path.mkdir(parents=True, exist_ok=True)
    home = path / ".home"
    home.mkdir(parents=True, exist_ok=True)
    # Marqueur propriétaire (défense en profondeur)
    owner = path / ".ide_owner"
    if not owner.exists():
        owner.write_text(resolve_user_id(user_id), encoding="utf-8")
    else:
        recorded = owner.read_text(encoding="utf-8").strip()
        if recorded != resolve_user_id(user_id):
            raise PathError("workspace owner mismatch")
    return path


def assert_workspace_owner(slug: str, user_id: str | None = None) -> Path:
    """Vérifie que le workspace appartient à user_id."""
    uid = resolve_user_id(user_id)
    path = workspace_dir(slug, user_id=uid)
    if not path.exists():
        raise PathError(f"workspace absent: {slug}")
    owner = path / ".ide_owner"
    if owner.is_file():
        recorded = owner.read_text(encoding="utf-8").strip()
        if recorded != uid:
            raise PathError("workspace owner mismatch")
    # Path must be under ws/<uid>/
    ws_root = (ide_root() / "ws" / uid).resolve()
    try:
        path.resolve().relative_to(ws_root)
    except ValueError as exc:
        raise PathError("workspace hors périmètre user") from exc
    return path


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def resolve_in_workspace(
    slug: str,
    rel: str,
    *,
    must_exist: bool = False,
    user_id: str | None = None,
) -> Path:
    """Résout un chemin relatif sous le workspace sans suivre les symlinks sortants.

    Utilise ``os.open(..., O_NOFOLLOW)`` sur chaque composant existant.
    """
    ws = workspace_dir(slug, user_id=user_id)
    if not ws.exists():
        raise PathError(f"workspace absent: {slug}")
    ws_real = ws.resolve()

    raw = (rel or "").strip() or "."
    candidate = Path(raw)
    if candidate.is_absolute():
        raise PathError("chemin absolu refusé")
    parts = [p for p in candidate.parts if p not in ("", ".")]

    current = ws_real
    for part in parts:
        if part == "..":
            parent = current.parent
            if not _is_under(parent, ws_real) and parent != ws_real:
                raise PathError("échappement .. hors workspace")
            current = parent if _is_under(parent, ws_real) or parent == ws_real else ws_real
            continue

        next_path = current / part
        if next_path.exists() or next_path.is_symlink():
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            try:
                fd = os.open(str(next_path), flags)
            except OSError as exc:
                if getattr(exc, "errno", None) in (
                    getattr(__import__("errno"), "ELOOP", 40),
                    getattr(__import__("errno"), "EPERM", 1),
                ):
                    raise PathError(f"symlink refusé: {part}") from exc
                raise PathError(f"ouverture refusée: {part}: {exc}") from exc
            try:
                st = os.fstat(fd)
                if stat.S_ISLNK(st.st_mode):
                    raise PathError(f"symlink refusé: {part}")
                if not stat.S_ISDIR(st.st_mode) and part != parts[-1]:
                    raise PathError(f"composant non-répertoire: {part}")
                try:
                    opened = Path(f"/proc/self/fd/{fd}").resolve()
                    if not (
                        opened == ws_real
                        or _is_under(opened, ws_real)
                    ):
                        raise PathError("chemin hors workspace après openat")
                    current = opened if stat.S_ISDIR(st.st_mode) else opened
                except PathError:
                    raise
                except OSError:
                    resolved = next_path.resolve()
                    if not (
                        resolved == ws_real or _is_under(resolved, ws_real)
                    ):
                        raise PathError("chemin hors workspace")
                    current = resolved if next_path.is_dir() else resolved
            finally:
                os.close(fd)
        else:
            if must_exist:
                raise PathError(f"chemin introuvable: {part}")
            if not (current == ws_real or _is_under(current, ws_real)):
                raise PathError("parent hors workspace")
            current = current / part
            try:
                current.relative_to(ws_real)
            except ValueError as exc:
                raise PathError("chemin hors workspace") from exc

    if current.exists() or current.is_symlink():
        if current.is_symlink():
            raise PathError("cible symlink refusée")
        final = current.resolve()
        if not (final == ws_real or _is_under(final, ws_real)):
            raise PathError("chemin hors workspace")
        return final

    parent = current.parent
    if not (parent == ws_real or _is_under(parent, ws_real)):
        raise PathError("parent hors workspace")
    return current


def safe_relpath(slug: str, abs_path: Path, user_id: str | None = None) -> str:
    ws = workspace_dir(slug, user_id=user_id).resolve()
    try:
        return str(abs_path.resolve().relative_to(ws))
    except ValueError as exc:
        raise PathError("hors workspace") from exc
