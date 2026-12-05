"""Handler `GET /media/{path:path}`."""
from __future__ import annotations

import os
import stat
from mimetypes import guess_type
from pathlib import Path
from urllib.parse import quote

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from api._deps import *  # noqa: F403

_NOT_FOUND = "media introuvable"


def _missing() -> HTTPException:
    return HTTPException(status_code=404, detail=_NOT_FOUND)


def request_user_id(request: Request) -> str | None:
    """Identité serveur posée par AuthMiddleware (``request.state.user_id``).

    Le segment d'URL, la query et le corps ne sont pas une identité.
    #11 liera ce champ au jeton pour tous les handlers ; les factures
    le consomment déjà, sans lire un ``user_id`` fourni par le client.
    """
    state = getattr(request, "state", None)
    raw = getattr(state, "user_id", None) if state is not None else None
    if not isinstance(raw, str):
        return None
    user_id = raw.strip()
    if not user_id or "/" in user_id or "\\" in user_id or "\x00" in user_id:
        return None
    if user_id in {".", ".."}:
        return None
    return user_id


def _relative_is_unsafe(rel: str) -> bool:
    """Refuse vide, NUL, chemin absolu et toute composante ``..``."""
    if not rel or "\x00" in rel:
        return True
    if rel.startswith(("/", "\\")):
        return True
    path = Path(rel)
    if path.is_absolute():
        return True
    parts = path.parts
    if not parts:
        return True
    return any(part in {"", ".."} or "\x00" in part for part in parts)


def resolve_inside(root: Path, rel: str) -> Path:
    """Chemin réel contenu dans ``root`` (le fichier peut encore manquer).

    ``resolve`` suit les liens. ``is_relative_to`` compare les composants :
    un frère de préfixe (``media_evil`` à côté de ``media``) est dehors,
    contrairement à ``str.startswith``.
    """
    if _relative_is_unsafe(rel):
        raise _missing()
    root_real = Path(root).resolve()
    candidate = root_real.joinpath(*Path(rel).parts)
    try:
        target = candidate.resolve()
    except (OSError, RuntimeError) as exc:
        raise _missing() from exc
    try:
        inside = target.is_relative_to(root_real)
    except ValueError:
        inside = False
    if target == root_real or not inside:
        raise _missing()
    return target


def _roots() -> tuple[Path, Path]:
    from perception.vision import MEDIA_ROOT
    from tools.generate_invoice import INVOICE_ROOT

    return Path(MEDIA_ROOT), Path(INVOICE_ROOT)


def _require_invoice_owner(target: Path, invoice_root: Path, request: Request) -> None:
    """Le premier composant réel sous INVOICE_ROOT doit être l'appelant."""
    root_real = Path(invoice_root).resolve()
    try:
        inside = target.is_relative_to(root_real)
    except ValueError:
        inside = False
    if not inside:
        raise _missing()
    parts = target.relative_to(root_real).parts
    if not parts:
        raise _missing()
    actor = request_user_id(request)
    if not actor:
        raise HTTPException(status_code=401, detail="non authentifié")
    if actor != parts[0]:
        raise HTTPException(status_code=403, detail="accès refusé")


def _resolved_is_invoice(
    target: Path, media_root: Path, invoice_root: Path, invoice_url: bool
) -> bool:
    if invoice_url:
        return True
    inv = Path(invoice_root).resolve()
    med = Path(media_root).resolve()
    # Racine factures qui englobe le média : ne pas exiger un propriétaire
    # sur chaque fichier média. Le préfixe d'URL ``invoices/`` reste contrôlé.
    try:
        media_inside_invoices = med.is_relative_to(inv)
    except ValueError:
        media_inside_invoices = False
    if media_inside_invoices:
        return False
    try:
        return target.is_relative_to(inv)
    except ValueError:
        return False


def _file_identity(path: Path) -> os.stat_result:
    """Identité du fichier déjà résolu, sans suivre un lien de dernière minute."""
    return os.stat(path, follow_symlinks=False)


class _OwnedFd:
    """Ferme le descripteur une seule fois (flux, tâche de fond, ou ramasse-miettes)."""

    def __init__(self, fd: int) -> None:
        self.fd = fd

    def close(self) -> None:
        fd = self.fd
        if fd >= 0:
            self.fd = -1
            os.close(fd)

    def __del__(self) -> None:
        try:
            self.close()
        except OSError:
            pass


def open_verified(root: Path, target: Path) -> tuple[int, os.stat_result]:
    """Ouvre ``target`` depuis le descripteur de ``root``, sans suivre de lien.

    ``target`` a déjà été résolu sous ``root``. La racine et chaque composant
    sont ouverts avec ``O_NOFOLLOW`` : un lien glissé après ``resolve``
    (racine, répertoire ou fichier) est refusé. ``fstat`` doit retrouver le
    fichier régulier identifié juste avant l'ouverture.
    """
    root_real = Path(root).resolve()
    try:
        relative = target.relative_to(root_real)
    except ValueError:
        raise _missing() from None
    parts = relative.parts
    if not parts or any(part in {"", ".", ".."} or "/" in part or "\x00" in part for part in parts):
        raise _missing()
    try:
        verified = _file_identity(target)
    except OSError as exc:
        raise _missing() from exc
    if not stat.S_ISREG(verified.st_mode):
        raise _missing()

    try:
        root_fd = os.open(
            root_real,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
        )
    except OSError as exc:
        raise _missing() from exc

    dir_fds = [root_fd]
    file_fd = -1
    try:
        parent = root_fd
        for index, part in enumerate(parts):
            last = index == len(parts) - 1
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
            if not last:
                flags |= os.O_DIRECTORY
            fd = os.open(part, flags, dir_fd=parent)
            if last:
                file_fd = fd
            else:
                dir_fds.append(fd)
                parent = fd
        opened = os.fstat(file_fd)
        same = (
            stat.S_ISREG(opened.st_mode)
            and opened.st_dev == verified.st_dev
            and opened.st_ino == verified.st_ino
        )
        if not same:
            raise _missing()
        owned = file_fd
        file_fd = -1
        return owned, opened
    except HTTPException:
        raise
    except OSError as exc:
        raise _missing() from exc
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        for fd in reversed(dir_fds):
            os.close(fd)


def _content_type(path: Path) -> str:
    """Même choix que FileResponse : PDF explicite, sinon guess, sinon octet-stream."""
    if path.suffix.lower() == ".pdf":
        return "application/pdf"
    return guess_type(path.name)[0] or "application/octet-stream"


def _content_disposition(name: str) -> str:
    """Nom de fichier en ligne, même quoting que FileResponse."""
    quoted = quote(name)
    if quoted != name:
        return f"inline; filename*=utf-8''{quoted}"
    return f'inline; filename="{name}"'


def _read_fd(owned: _OwnedFd, size: int):
    try:
        remaining = size
        while remaining > 0:
            block = os.read(owned.fd, min(64 * 1024, remaining))
            if not block:
                break
            remaining -= len(block)
            yield block
    finally:
        owned.close()


def _stream_fd(fd: int, opened: os.stat_result, path: Path) -> StreamingResponse:
    owned = _OwnedFd(fd)
    try:
        return StreamingResponse(
            _read_fd(owned, opened.st_size),
            media_type=_content_type(path),
            headers={
                "content-length": str(opened.st_size),
                "content-disposition": _content_disposition(path.name),
            },
            background=BackgroundTask(owned.close),
        )
    except Exception:
        owned.close()
        raise


def media_file(path: str, request: Request):
    """Sert MEDIA_PATH ; factures sous INVOICE_PATH (URI /media/invoices/…)."""
    media_root, invoice_root = _roots()
    rel = path or ""
    invoice_url = rel.startswith("invoices/")
    if invoice_url:
        root = invoice_root
        target = resolve_inside(root, rel[len("invoices/") :])
    else:
        root = media_root
        target = resolve_inside(root, rel)

    if _resolved_is_invoice(target, media_root, invoice_root, invoice_url):
        _require_invoice_owner(target, invoice_root, request)

    fd, opened = open_verified(root, target)
    return _stream_fd(fd, opened, target)
