"""Chemins workspace IDE — isolés par user_id : ``ws/<user_id>/<slug>``.

Anti-symlink-escape ; ``user_id`` requis (ContextVar ou argument explicite).
"""

from __future__ import annotations

import contextvars
import errno
import fcntl
import os
import re
import stat
from pathlib import Path

from ide import config

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)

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
    # F21 : uid 1000 dans l'image IDE doit pouvoir écrire /ws
    _chown_workspace_for_ide(path)
    return path


def _chown_workspace_for_ide(path: Path) -> None:
    """Attribue le workspace à uid/gid 1000 si possible (image IDE non-root).

    Utilise ``os.lchown`` (équivalent ``chown -h``) pour ne jamais suivre
    de lien symbolique vers une cible hors workspace.
    """
    import os
    import stat as stmod

    def _lchown_nofollow(target: Path) -> None:
        # Ne pas suivre les symlinks (os.chown les derefencerait).
        if target.is_symlink():
            return
        os.lchown(target, 1000, 1000)

    try:
        _lchown_nofollow(path)
    except OSError:
        # Sans capabilities CAP_CHOWN : best-effort chmod u+rwx pour le propriétaire.
        try:
            if path.is_symlink():
                return
            mode = path.lstat().st_mode
            path.chmod(mode | stmod.S_IRWXU)
        except OSError:
            return
        return
    for child in (path / ".home", path / ".ide_owner"):
        # Ne jamais suivre / chown une cible via symlink (fuite hors workspace).
        if not child.exists(follow_symlinks=False) or child.is_symlink():
            continue
        try:
            _lchown_nofollow(child)
        except OSError:
            pass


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


def _path_parts(rel: str) -> list[str]:
    raw = (rel or "").strip() or "."
    candidate = Path(raw)
    if candidate.is_absolute():
        raise PathError("chemin absolu refusé")
    parts: list[str] = []
    for part in candidate.parts:
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise PathError("échappement .. hors workspace")
            parts.pop()
            continue
        if "/" in part or "\x00" in part:
            raise PathError("segment de chemin invalide")
        parts.append(part)
    return parts


def _raise_symlink(exc: OSError, part: str) -> None:
    if getattr(exc, "errno", None) in (errno.ELOOP, errno.EPERM):
        raise PathError(f"symlink refusé: {part}") from exc
    raise PathError(f"ouverture refusée: {part}: {exc}") from exc


def open_regular_in_workspace(
    slug: str,
    rel: str,
    *,
    write: bool = False,
    create: bool = False,
    create_parents: bool = False,
    mode: int = 0o644,
    user_id: str | None = None,
) -> tuple[int, os.stat_result]:
    """Ouvre un fichier régulier sous le workspace via openat + O_NOFOLLOW.

    Chaque segment est ouvert sans suivre de lien ; ``fstat`` exige un
    fichier régulier pour le dernier composant. L'appelant ferme le fd.
    """
    ws = workspace_dir(slug, user_id=user_id)
    if not ws.exists():
        raise PathError(f"workspace absent: {slug}")
    ws_real = ws.resolve()
    parts = _path_parts(rel)
    if not parts:
        raise PathError("cible n'est pas un fichier régulier")

    try:
        root_fd = os.open(
            str(ws_real),
            os.O_RDONLY | _DIRECTORY | _NOFOLLOW | _CLOEXEC,
        )
    except OSError as exc:
        _raise_symlink(exc, str(ws_real))

    dir_fds = [root_fd]
    file_fd = -1
    try:
        parent_fd = root_fd
        for index, part in enumerate(parts):
            last = index == len(parts) - 1
            if not last:
                try:
                    fd = os.open(
                        part,
                        os.O_RDONLY | _DIRECTORY | _NOFOLLOW | _CLOEXEC,
                        dir_fd=parent_fd,
                    )
                except FileNotFoundError:
                    if not (write and create and create_parents):
                        raise PathError(f"chemin introuvable: {part}") from None
                    try:
                        os.mkdir(part, 0o755, dir_fd=parent_fd)
                    except FileExistsError:
                        pass
                    except OSError as exc:
                        _raise_symlink(exc, part)
                    try:
                        fd = os.open(
                            part,
                            os.O_RDONLY | _DIRECTORY | _NOFOLLOW | _CLOEXEC,
                            dir_fd=parent_fd,
                        )
                    except OSError as exc:
                        _raise_symlink(exc, part)
                except OSError as exc:
                    _raise_symlink(exc, part)
                st = os.fstat(fd)
                if not stat.S_ISDIR(st.st_mode):
                    os.close(fd)
                    raise PathError(f"composant non-répertoire: {part}")
                dir_fds.append(fd)
                parent_fd = fd
                continue

            # O_NONBLOCK : évite le blocage sur FIFO / device ; fstat puis
            # ftruncate (pas O_TRUNC à l'open) après contrôle du type.
            flags = _NOFOLLOW | _CLOEXEC | _NONBLOCK
            if write:
                flags |= os.O_WRONLY
                if create:
                    flags |= os.O_CREAT
            else:
                flags |= os.O_RDONLY
            try:
                file_fd = os.open(part, flags, mode, dir_fd=parent_fd)
            except OSError as exc:
                _raise_symlink(exc, part)
            st = os.fstat(file_fd)
            if not stat.S_ISREG(st.st_mode):
                raise PathError("cible n'est pas un fichier régulier")
            if write and int(st.st_nlink) > 1:
                raise PathError("lien physique refusé")
            _clear_nonblock(file_fd)
            if write and create:
                try:
                    os.ftruncate(file_fd, 0)
                except OSError as exc:
                    raise PathError(f"truncation refusée: {exc}") from exc
                st = os.fstat(file_fd)
            owned = file_fd
            file_fd = -1
            return owned, st
        raise PathError("cible n'est pas un fichier régulier")
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        for fd in reversed(dir_fds):
            try:
                os.close(fd)
            except OSError:
                pass


def _clear_nonblock(fd: int) -> None:
    """Retire O_NONBLOCK après le contrôle de type (I/O bloquante normale)."""
    if not _NONBLOCK:
        return
    try:
        cur = fcntl.fcntl(fd, fcntl.F_GETFL)
        fcntl.fcntl(fd, fcntl.F_SETFL, cur & ~os.O_NONBLOCK)
    except OSError:
        pass


def read_regular_bytes(
    slug: str,
    rel: str,
    *,
    max_bytes: int | None = None,
    user_id: str | None = None,
) -> tuple[bytes, int]:
    """Lit un fichier régulier sans suivre de lien. Retourne ``(data, size)``."""
    fd, st = open_regular_in_workspace(slug, rel, write=False, user_id=user_id)
    try:
        size = int(st.st_size)
        if max_bytes is None:
            data = os.read(fd, size + 1 if size >= 0 else 65536)
            # Si st_size sous-estime (fichier en croissance), lire le reste.
            chunks = [data]
            while True:
                more = os.read(fd, 65536)
                if not more:
                    break
                chunks.append(more)
            data = b"".join(chunks)
        else:
            limit = max(0, int(max_bytes))
            data = os.read(fd, limit + 1)
            if len(data) > limit:
                data = data[:limit]
        return data, size
    finally:
        os.close(fd)


def write_regular_bytes(
    slug: str,
    rel: str,
    data: bytes,
    *,
    create_parents: bool = True,
    user_id: str | None = None,
) -> int:
    """Écrit un fichier régulier sans suivre de lien. Retourne la taille écrite."""
    fd, _st = open_regular_in_workspace(
        slug,
        rel,
        write=True,
        create=True,
        create_parents=create_parents,
        user_id=user_id,
    )
    try:
        view = memoryview(data)
        written = 0
        while written < len(data):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise PathError("écriture interrompue")
            written += n
        return written
    finally:
        os.close(fd)


def existing_regular_size(
    slug: str,
    rel: str,
    *,
    user_id: str | None = None,
) -> int:
    """Taille d'un fichier régulier existant, ou 0 s'il est absent / refusé."""
    try:
        fd, st = open_regular_in_workspace(slug, rel, write=False, user_id=user_id)
    except PathError:
        return 0
    try:
        return int(st.st_size)
    finally:
        os.close(fd)
