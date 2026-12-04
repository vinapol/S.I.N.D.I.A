"""Handler `GET /media/{path:path}`."""
from __future__ import annotations

from pathlib import Path

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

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


def media_file(path: str, request: Request):
    """Sert MEDIA_PATH ; factures sous INVOICE_PATH (URI /media/invoices/…)."""
    media_root, invoice_root = _roots()
    rel = path or ""
    invoice_url = rel.startswith("invoices/")
    if invoice_url:
        target = resolve_inside(invoice_root, rel[len("invoices/") :])
    else:
        target = resolve_inside(media_root, rel)

    if _resolved_is_invoice(target, media_root, invoice_root, invoice_url):
        _require_invoice_owner(target, invoice_root, request)

    if not target.is_file():
        raise _missing()

    media_type = "application/pdf" if target.suffix.lower() == ".pdf" else None
    return FileResponse(target, media_type=media_type)
