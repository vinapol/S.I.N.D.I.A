"""Lie l'identité effective au jeton, pas au `user_id` envoyé par le client.

Deux filets :
- réécriture du corps avant FastAPI (JSON, y compris ``*+json``, formulaire) ;
- après le parsing, chaque route reçoit ``current_user()`` (query, modèle, dict).

Le multipart n'est pas réécrit à la main : python-multipart lit le boundary
et le dernier ``name=``, les parties ``user_id`` sont retirées, une seule
est ajoutée à la fin.
"""

from __future__ import annotations

import email.message
import functools
import inspect
import json
import secrets
from collections.abc import Callable
from contextvars import ContextVar, Token
from typing import Any
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.concurrency import run_in_threadpool

from core.identity import DEFAULT_USER_ID

_BOUND_UID: ContextVar[str | None] = ContextVar("sindia_bound_uid", default=None)
_PATCHED = False


class BodyRejected(Exception):
    """Corps refusé avant les handlers (type inconnu ou multipart illisible)."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def current_user(request: Request) -> str:
    """Identité de l'appelant. 401 si l'auth est active et qu'aucun jeton n'a été posé."""
    from auth.config import AUTH_ENABLED

    uid = _state_user_id(request) or _BOUND_UID.get()
    if uid:
        return uid
    if not AUTH_ENABLED:
        return DEFAULT_USER_ID
    raise HTTPException(status_code=401, detail="non authentifié")


def bind_user_id(request: Request) -> str:
    """Dépendance FastAPI : ``user_id: str = Depends(bind_user_id)``."""
    return current_user(request)


def set_bound_user(user_id: str | None) -> Token[str | None]:
    return _BOUND_UID.set(user_id)


def reset_bound_user(token: Token[str | None]) -> None:
    _BOUND_UID.reset(token)


def peek_bound_user() -> str | None:
    """Uid lié par le middleware (jeton), ou ``None`` hors requête authentifiée."""
    uid = _BOUND_UID.get()
    if uid is None:
        return None
    text = str(uid).strip()
    return text or None


def bound_user_id() -> str | None:
    """Alias de ``peek_bound_user`` (prompts / ``core.identity``)."""
    return peek_bound_user()


def require_bound_user() -> str:
    """Uid lié au jeton uniquement.

    Sous ``AUTH_ENABLED`` : refuse s'il n'y a pas d'uid lié (pas de repli client).
    Hors auth : ``DEFAULT_USER_ID`` pour les tests / mode local.
    """
    from auth.config import AUTH_ENABLED

    bound = peek_bound_user()
    if bound:
        return bound
    if AUTH_ENABLED:
        raise HTTPException(status_code=401, detail="non authentifié")
    return DEFAULT_USER_ID


def resolve_user_id(user_id: str | None = None) -> str:
    """Identité effective : jeton lié d'abord.

    Sous ``AUTH_ENABLED`` sans uid lié : refuse (pas de spoof client).
    Hors auth : argument non vide, sinon erreur — pas de seau ``\"default\"``.
    """
    from auth.config import AUTH_ENABLED

    bound = peek_bound_user()
    if bound:
        return bound
    if AUTH_ENABLED:
        raise ValueError("user_id requis (jeton)")
    text = (user_id or "").strip()
    if not text:
        raise ValueError("user_id requis")
    return text


def resolve_system_user_id(user_id: str | None = None) -> str:
    """I20 — scopes système : n'écrase jamais avec le jeton HTTP lié.

    Utiliser pour perception / jobs fond / SYSTEM_USER, pas pour les
    requêtes utilisateur authentifiées.
    """
    text = (user_id or "").strip()
    if text:
        return text
    from core.identity import DEFAULT_USER_ID

    system = (
        __import__("os").getenv("PERCEPTION_SYSTEM_USER_ID") or "sindia-system"
    ).strip()
    return system or DEFAULT_USER_ID


def _state_user_id(request: Request) -> str | None:
    raw = request.scope.get("state")
    if isinstance(raw, dict):
        uid = raw.get("user_id")
    else:
        uid = getattr(request.state, "user_id", None)
    if uid is None:
        return None
    text = str(uid).strip()
    return text or None


def _safe_user_id(user_id: str) -> str:
    """Retire CR/LF pour ne pas casser un corps multipart."""
    return str(user_id).replace("\r", "").replace("\n", "").strip()


def _media_type(content_type: str) -> tuple[str, str]:
    message = email.message.Message()
    message["content-type"] = content_type or ""
    return (
        (message.get_content_maintype() or "").lower(),
        (message.get_content_subtype() or "").lower(),
    )


def _is_json_type(content_type: str) -> bool:
    """Même règle que FastAPI : ``application/json`` ou ``application/*+json``."""
    main, sub = _media_type(content_type)
    return main == "application" and (sub == "json" or sub.endswith("+json"))


def _is_urlencoded(content_type: str) -> bool:
    main, sub = _media_type(content_type)
    return main == "application" and sub == "x-www-form-urlencoded"


def _is_multipart(content_type: str) -> bool:
    main, sub = _media_type(content_type)
    return main == "multipart" and sub == "form-data"


def rewrite_query(query_string: bytes, user_id: str) -> bytes:
    """Force `user_id` dans la query (présent ou non)."""
    uid = _safe_user_id(user_id)
    pairs = parse_qsl(query_string.decode("utf-8", "replace"), keep_blank_values=True)
    rewritten = [(key, uid if key == "user_id" else value) for key, value in pairs]
    if not any(key == "user_id" for key, _ in rewritten):
        rewritten.append(("user_id", uid))
    return urlencode(rewritten).encode("utf-8")


def rewrite_body(body: bytes, content_type: str, user_id: str) -> tuple[bytes, str | None]:
    """Force `user_id`. Retourne ``(corps, nouveau content-type ou None)``.

    Lève ``BodyRejected`` si le type n'est pas reconnu ou si le multipart
    n'a pas de boundary parseable.
    """
    uid = _safe_user_id(user_id)
    if not body:
        return body, None
    ctype = content_type or ""
    if not ctype.strip():
        raise BodyRejected(415, "type de contenu manquant")
    if _is_json_type(ctype):
        return _rewrite_json(body, uid), None
    if _is_urlencoded(ctype):
        return rewrite_query(body, uid), None
    if _is_multipart(ctype):
        return _rewrite_multipart(body, ctype, uid)
    raise BodyRejected(415, "type de contenu non pris en charge")


def _rewrite_json(body: bytes, user_id: str) -> bytes:
    raw = body.strip()
    if not raw:
        return body
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body
    except RecursionError as exc:
        raise BodyRejected(400, "JSON trop profond") from exc
    if not isinstance(data, dict):
        return body
    data["user_id"] = user_id
    try:
        return json.dumps(data, ensure_ascii=False).encode("utf-8")
    except RecursionError as exc:
        raise BodyRejected(400, "JSON trop profond") from exc


def _rewrite_multipart(body: bytes, content_type: str, user_id: str) -> tuple[bytes, str]:
    _ctype, options = parse_options_header(content_type)
    boundary = options.get(b"boundary")
    if not boundary:
        raise BodyRejected(400, "multipart invalide : boundary manquant")
    parts = _parse_parts(body, boundary)
    kept = [part for part in parts if not _is_user_id_field(part)]
    new_type, payload = _build_multipart(kept, user_id)
    return payload, new_type


def _parse_parts(body: bytes, boundary: bytes) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    current: dict[str, Any] = {}

    def begin() -> None:
        current.clear()
        current["field"] = bytearray()
        current["value"] = bytearray()
        current["headers"] = []
        current["data"] = bytearray()

    def on_field(data: bytes, start: int, end: int) -> None:
        current["field"] += data[start:end]

    def on_value(data: bytes, start: int, end: int) -> None:
        current["value"] += data[start:end]

    def on_header_end() -> None:
        current["headers"].append((bytes(current["field"]), bytes(current["value"])))
        current["field"].clear()
        current["value"].clear()

    def on_data(data: bytes, start: int, end: int) -> None:
        current["data"] += data[start:end]

    def on_end() -> None:
        headers = [(name.lower(), value) for name, value in current["headers"]]
        parts.append({"headers": headers, "data": bytes(current["data"])})

    parser = MultipartParser(
        boundary,
        {
            "on_part_begin": begin,
            "on_header_field": on_field,
            "on_header_value": on_value,
            "on_header_end": on_header_end,
            "on_part_data": on_data,
            "on_part_end": on_end,
        },
    )
    try:
        parser.write(body)
        finalize = getattr(parser, "finalize", None)
        if callable(finalize):
            finalize()
    except BodyRejected:
        raise
    except Exception as exc:
        raise BodyRejected(400, "multipart illisible") from exc
    return parts


def _part_disposition(part: dict[str, Any]) -> tuple[str, str | None, str | None]:
    headers = {name: value for name, value in part["headers"]}
    _disp, options = parse_options_header(headers.get(b"content-disposition"))
    name = (options.get(b"name") or b"").decode("utf-8", "replace")
    filename_b = options.get(b"filename")
    filename = filename_b.decode("utf-8", "replace") if filename_b is not None else None
    raw_type = headers.get(b"content-type")
    content_type = raw_type.decode("latin-1") if raw_type else None
    return name, filename, content_type


def _is_user_id_field(part: dict[str, Any]) -> bool:
    name, filename, _ctype = _part_disposition(part)
    return name == "user_id" and filename is None


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _build_multipart(parts: list[dict[str, Any]], user_id: str) -> tuple[str, bytes]:
    token = secrets.token_hex(8)
    boundary = f"sindia{token}"
    blob = boundary.encode("ascii")
    while any(blob in part["data"] for part in parts):
        boundary = f"sindia{secrets.token_hex(8)}"
        blob = boundary.encode("ascii")
    chunks: list[bytes] = []
    for part in parts:
        name, filename, content_type = _part_disposition(part)
        chunks.append(b"--" + blob + b"\r\n")
        line = f"Content-Disposition: form-data; name={_quote(name)}"
        if filename is not None:
            line += f"; filename={_quote(filename)}"
        chunks.append(line.encode("utf-8") + b"\r\n")
        if content_type:
            chunks.append(f"Content-Type: {content_type}\r\n".encode("latin-1"))
        chunks.append(b"\r\n")
        chunks.append(part["data"])
        chunks.append(b"\r\n")
    chunks.append(b"--" + blob + b"\r\n")
    chunks.append(
        f"Content-Disposition: form-data; name={_quote('user_id')}\r\n\r\n".encode("utf-8")
    )
    chunks.append(user_id.encode("utf-8"))
    chunks.append(b"\r\n")
    chunks.append(b"--" + blob + b"--\r\n")
    return f"multipart/form-data; boundary={boundary}", b"".join(chunks)


def _force_parsed_user(kwargs: dict[str, Any], user_id: str, signature: inspect.Signature) -> None:
    if "user_id" in signature.parameters:
        kwargs["user_id"] = user_id
    for key, value in list(kwargs.items()):
        if isinstance(value, BaseModel) and "user_id" in type(value).model_fields:
            kwargs[key] = value.model_copy(update={"user_id": user_id})
        elif isinstance(value, dict) and "user_id" in value:
            value["user_id"] = user_id


def _bind_endpoint(endpoint: Callable[..., Any]) -> Callable[..., Any]:
    """Après le parsing FastAPI, force l'identité du jeton sur la route."""
    if getattr(endpoint, "_sindia_user_bound", False):
        return endpoint
    signature = inspect.signature(endpoint)
    is_async = inspect.iscoroutinefunction(endpoint)

    @functools.wraps(endpoint)
    async def wrapped(*args: Any, **kwargs: Any) -> Any:
        from auth.config import AUTH_ENABLED

        uid = _BOUND_UID.get()
        if AUTH_ENABLED and uid:
            _force_parsed_user(kwargs, uid, signature)
        if is_async:
            return await endpoint(*args, **kwargs)
        # Un handler sync (LLM, DB) ne doit pas bloquer la boucle.
        return await run_in_threadpool(endpoint, *args, **kwargs)

    wrapped._sindia_user_bound = True  # type: ignore[attr-defined]
    return wrapped


def install_user_binding() -> None:
    """Enveloppe ``add_api_route`` pour que chaque handler reçoive ``current_user``."""
    global _PATCHED
    if _PATCHED:
        return
    original = APIRouter.add_api_route

    def add_api_route(self: APIRouter, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        return original(self, path, _bind_endpoint(endpoint), **kwargs)

    APIRouter.add_api_route = add_api_route  # type: ignore[method-assign]
    _PATCHED = True


install_user_binding()
