"""Chemins workspace IDE — slug validé, résolution anti-symlink-escape."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from ide import config

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


class PathError(ValueError):
    """Chemin / slug invalide (interne — les façades convertissent en result)."""


def validate_slug(slug: str) -> str:
    raw = (slug or "").strip()
    if not _SLUG_RE.match(raw):
        raise PathError(
            f"slug invalide {slug!r} (attendu [a-z0-9][a-z0-9_-]{{0,62}})"
        )
    return raw


def ide_root() -> Path:
    root = Path(config.SINDIA_IDE_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def workspace_dir(slug: str) -> Path:
    """Retourne `SINDIA_IDE_ROOT/ws/<slug>` (créé si absent non obligatoire)."""
    safe = validate_slug(slug)
    return ide_root() / "ws" / safe


def ensure_workspace_dir(slug: str) -> Path:
    path = workspace_dir(slug)
    path.mkdir(parents=True, exist_ok=True)
    home = path / ".home"
    home.mkdir(parents=True, exist_ok=True)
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
) -> Path:
    """Résout un chemin relatif sous le workspace sans suivre les symlinks sortants.

    Utilise ``os.open(..., O_NOFOLLOW)`` sur chaque composant existant.
    """
    ws = workspace_dir(slug)
    if not ws.exists():
        raise PathError(f"workspace absent: {slug}")
    ws_real = ws.resolve()

    raw = (rel or "").strip() or "."
    # Refuse absolute / drive paths
    candidate = Path(raw)
    if candidate.is_absolute():
        raise PathError("chemin absolu refusé")
    parts = [p for p in candidate.parts if p not in ("", ".")]
    if any(p == ".." for p in parts):
        # On laisse la boucle vérifier ; ``..`` hors ws = erreur
        pass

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
                # Sur Linux, ouvrir un symlink avec O_NOFOLLOW → ELOOP
                if getattr(exc, "errno", None) in (
                    getattr(__import__("errno"), "ELOOP", 40),
                    getattr(__import__("errno"), "EPERM", 1),
                ):
                    raise PathError(f"symlink refusé: {part}") from exc
                # Fichier inexistant entre-temps / permission
                raise PathError(f"ouverture refusée: {part}: {exc}") from exc
            try:
                st = os.fstat(fd)
                if stat.S_ISLNK(st.st_mode):
                    raise PathError(f"symlink refusé: {part}")
                # Si c'est un fichier régulier au milieu du chemin → erreur
                if not stat.S_ISDIR(st.st_mode) and part != parts[-1]:
                    raise PathError(f"composant non-répertoire: {part}")
                # Vérifie que l'inode ouvert reste sous ws (via /proc si possible)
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
                    # Fallback : resolve du next_path (peut suivre — re-check)
                    resolved = next_path.resolve()
                    if not (
                        resolved == ws_real or _is_under(resolved, ws_real)
                    ):
                        raise PathError("chemin hors workspace")
                    current = resolved if next_path.is_dir() else resolved
            finally:
                os.close(fd)
        else:
            # Composant inexistant — création (write) : concat sous le parent déjà validé
            if must_exist:
                raise PathError(f"chemin introuvable: {part}")
            if not (current == ws_real or _is_under(current, ws_real)):
                raise PathError("parent hors workspace")
            current = current / part
            # Garde : le Path construit ne doit pas s'échapper (pas de resolve ici —
            # les composants manquants n'existent pas encore).
            try:
                current.relative_to(ws_real)
            except ValueError as exc:
                raise PathError("chemin hors workspace") from exc

    # Check final
    if current.exists() or current.is_symlink():
        if current.is_symlink():
            raise PathError("cible symlink refusée")
        final = current.resolve()
        if not (final == ws_real or _is_under(final, ws_real)):
            raise PathError("chemin hors workspace")
        return final

    # Nouveau fichier : parent doit être sous ws
    parent = current.parent
    if not (parent == ws_real or _is_under(parent, ws_real)):
        raise PathError("parent hors workspace")
    return current


def safe_relpath(slug: str, abs_path: Path) -> str:
    ws = workspace_dir(slug).resolve()
    try:
        return str(abs_path.resolve().relative_to(ws))
    except ValueError as exc:
        raise PathError("hors workspace") from exc
