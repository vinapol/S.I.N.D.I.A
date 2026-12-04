"""Lie l'identité effective au jeton, pas au `user_id` envoyé par le client.

Les handlers lisent `user_id` dans la query, le JSON ou le formulaire.
Quand l'auth est active, ces valeurs sont remplacées par le sujet du jeton
avant que la route ne s'exécute. Un compte ne peut plus agir au nom d'un autre.
"""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qsl, urlencode

from fastapi import HTTPException, Request

from core.identity import DEFAULT_USER_ID

_JSON_RE = re.compile(r"application/json", re.I)
_FORM_RE = re.compile(r"application/x-www-form-urlencoded", re.I)
_MULTI_RE = re.compile(r"multipart/form-data", re.I)
_BOUNDARY_RE = re.compile(r"""boundary\s*=\s*("?)([^";]+)\1""", re.I)
_DISP_NAME_RE = re.compile(
    r"""(?:^|;\s*)name\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s;]+))""",
    re.I,
)


def current_user(request: Request) -> str:
    """Identité de l'appelant. 401 si l'auth est active et qu'aucun jeton n'a été posé."""
    from auth.config import AUTH_ENABLED

    uid = _state_user_id(request)
    if uid:
        return uid
    if not AUTH_ENABLED:
        return DEFAULT_USER_ID
    raise HTTPException(status_code=401, detail="non authentifié")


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


def rewrite_query(query_string: bytes, user_id: str) -> bytes:
    """Force `user_id` dans la query (présent ou non)."""
    uid = _safe_user_id(user_id)
    pairs = parse_qsl(query_string.decode("utf-8", "replace"), keep_blank_values=True)
    rewritten = [(key, uid if key == "user_id" else value) for key, value in pairs]
    if not any(key == "user_id" for key, _ in rewritten):
        rewritten.append(("user_id", uid))
    return urlencode(rewritten).encode("utf-8")


def rewrite_body(body: bytes, content_type: str, user_id: str) -> bytes:
    """Force `user_id` dans un JSON, un formulaire urlencodé ou un multipart."""
    uid = _safe_user_id(user_id)
    ctype = content_type or ""
    if _JSON_RE.search(ctype):
        return _rewrite_json(body, uid)
    if _FORM_RE.search(ctype):
        return rewrite_query(body, uid)
    if _MULTI_RE.search(ctype):
        return _rewrite_multipart(body, ctype, uid)
    return body


def _rewrite_json(body: bytes, user_id: str) -> bytes:
    raw = body.strip()
    if not raw:
        return body
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body
    if not isinstance(data, dict):
        return body
    data["user_id"] = user_id
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def _rewrite_multipart(body: bytes, content_type: str, user_id: str) -> bytes:
    match = _BOUNDARY_RE.search(content_type)
    if not match or not body:
        return body
    boundary = match.group(2)
    marker = b"--" + boundary.encode("utf-8", "surrogateescape")
    if marker not in body:
        return body
    parts = body.split(marker)
    found = False
    rebuilt: list[bytes] = [parts[0]]
    for part in parts[1:]:
        if part.startswith(b"--"):
            rebuilt.append(part)
            continue
        updated, replaced = _replace_user_id_part(part, user_id)
        found = found or replaced
        rebuilt.append(updated)
    if not found:
        injection = (
            b'\r\nContent-Disposition: form-data; name="user_id"\r\n\r\n'
            + user_id.encode("utf-8")
            + b"\r\n"
        )
        if rebuilt and rebuilt[-1].startswith(b"--"):
            rebuilt.insert(-1, injection)
        else:
            rebuilt.append(injection)
    return marker.join(rebuilt)


def _replace_user_id_part(part: bytes, user_id: str) -> tuple[bytes, bool]:
    header_blob, sep, content = part.partition(b"\r\n\r\n")
    if not sep:
        return part, False
    try:
        header = header_blob.decode("utf-8", "replace")
    except Exception:
        return part, False
    if "filename=" in header.lower():
        return part, False
    name = _disposition_name(header)
    if name != "user_id":
        return part, False
    suffix = b"\r\n" if content.endswith(b"\r\n") else b""
    return header_blob + sep + user_id.encode("utf-8") + suffix, True


def _disposition_name(header: str) -> str:
    # Le premier en-tête utile est Content-Disposition.
    for line in header.split("\r\n"):
        if "content-disposition" not in line.lower():
            continue
        match = _DISP_NAME_RE.search(line)
        if not match:
            return ""
        return next(group for group in match.groups() if group is not None)
    return ""
