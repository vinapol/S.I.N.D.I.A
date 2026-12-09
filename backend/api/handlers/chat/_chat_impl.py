"""Implémentation interne /chat."""
from __future__ import annotations

import re

from api._deps import *  # noqa: F403
from api.schemas import ChatRequest

_JOINT_ID_RE = re.compile(
    r"(?i)\[joint:\s*([^|\]]+?)\s*\|\s*id\s*=\s*([0-9a-f-]{8,})\s*\]"
)


def _expand_joint_message(user_id: str, message: str) -> str:
    """Ajoute le texte des docs joints pour que le LLM / FILL les voient.

    Conserve les marqueurs ``[joint:…]`` (outils tableur, titres, etc.).
    """
    text = message or ""
    if "[joint:" not in text.casefold():
        return text
    # Déjà enrichi (évite double inject sur retry)
    if "--- Document joint :" in text or "--- Contenu joint :" in text:
        return text

    try:
        from memory.documents import read_document
    except Exception:
        return text

    chunks: list[str] = []
    seen: set[str] = set()
    for m in _JOINT_ID_RE.finditer(text):
        fname = (m.group(1) or "").strip()
        doc_id = (m.group(2) or "").strip()
        if not doc_id or doc_id in seen:
            continue
        seen.add(doc_id)
        try:
            res = read_document(user_id=user_id, document_id=doc_id)
        except Exception:
            res = {"ok": False}
        if not res.get("ok") and fname:
            # Id périmé (ré-export) → retombe sur le filename
            try:
                res = read_document(user_id=user_id, title=fname)
            except Exception:
                res = {"ok": False}
        if not res.get("ok"):
            continue
        data = res.get("data") or {}
        body = (data.get("text") or "").strip()
        if not body:
            continue
        label = data.get("filename") or data.get("title") or fname or doc_id
        chunks.append(
            f"--- Contenu joint : {label} ---\n{body[:12000]}\n--- Fin joint ---"
        )
    if not chunks:
        return text
    return f"{text.rstrip()}\n\n" + "\n\n".join(chunks)


def _chat_impl(body: ChatRequest) -> dict:
    from fastapi import HTTPException

    from core.identity import InvalidUserId, prompt_safe_user_id
    from session import store as session_store
    from session.projects import context_for_chat

    # Identité jeton telle quelle ; claim invalide → 400 (jamais repli propriétaire).
    try:
        effective_uid = prompt_safe_user_id(body.user_id)
    except InvalidUserId as exc:
        raise HTTPException(
            status_code=400, detail=str(exc) or "user_id invalide"
        ) from exc
    if effective_uid != body.user_id:
        body = body.model_copy(update={"user_id": effective_uid})

    sess = session_store.get(body.session_id)
    if sess is not None and str(sess.get("user_id") or "") != str(body.user_id):
        return {
            "ok": False,
            "intent": "FORBIDDEN",
            "session_id": body.session_id,
            "result": {
                "ok": False,
                "reply": "Accès refusé à cette conversation.",
                "error": "accès refusé",
                "forbidden": True,
            },
        }

    try:
        history = get_history(body.session_id, user_id=body.user_id)
    except session_store.SessionForbidden:
        return {
            "ok": False,
            "intent": "FORBIDDEN",
            "session_id": body.session_id,
            "result": {
                "ok": False,
                "reply": "Accès refusé à cette conversation.",
                "error": "accès refusé",
                "forbidden": True,
            },
        }

    # Vérité serveur : conversations.project_id. body.project_id ne rattache
    # que si la colonne est encore NULL (ensure) — jamais d'override client.
    try:
        sess = session_store.ensure(
            body.session_id,
            user_id=body.user_id,
            project_id=body.project_id,
        )
    except session_store.SessionForbidden:
        return {
            "ok": False,
            "intent": "FORBIDDEN",
            "session_id": body.session_id,
            "result": {
                "ok": False,
                "reply": "Accès refusé à cette conversation.",
                "error": "accès refusé",
                "forbidden": True,
            },
        }
    project_id = sess.get("project_id")

    # [joint: fichier | id=…] → injecte le texte doc (chat / FILL / web)
    # tout en gardant le marqueur pour sheet_query & co.
    message = _expand_joint_message(body.user_id, body.message or "")
    if message != (body.message or ""):
        body = body.model_copy(update={"message": message})

    # Titre IA en parallèle du parse/dispatch (1er message seulement)
    title_fut = None
    if not history:
        from session.title_gen import submit_title

        # Sans le marqueur [joint:…] (sinon titre = dump technique)
        title_src = body.message or ""
        if "[joint:" in title_src.casefold():
            import re as _re_title

            title_src = _re_title.sub(
                r"(?i)\[joint:[^\]]*\]\s*", "", title_src
            ).strip() or body.message
        title_fut = submit_title(title_src)

    parsed = parse(body.message, user_id=body.user_id)
    if not parsed.get("ok"):
        return {"ok": False, "stage": "input", **parsed}

    # session_id + project_id toujours dans le payload (rename / attach / mail)
    # user_id = identité jeton (middleware), jamais une claim parse/LLM.
    payload = dict(parsed.get("payload") or {})
    payload["user_id"] = body.user_id
    payload["session_id"] = body.session_id
    if project_id:
        payload["project_id"] = project_id
    parsed["payload"] = payload

    # Contexte projet injecté dans l'historique pour le dispatch / recall
    hist_for_dispatch = list(history or [])
    ctx = context_for_chat(body.user_id, project_id=project_id)
    if ctx:
        hist_for_dispatch = [
            {"role": "system", "content": ctx},
            *hist_for_dispatch,
        ]

    try:
        from input.llm_usage import peek_request_usage, reset_request_usage

        reset_request_usage()
    except Exception:
        pass

    try:
        result = dispatch(
            parsed["intent"],
            parsed["payload"],
            body.message,
            history=hist_for_dispatch,
        )
    except Exception as exc:
        result = {
            "ok": False,
            "reply": f"Action interrompue : {exc}",
            "error": str(exc),
        }

    try:
        from input.llm_usage import peek_request_usage

        usage = peek_request_usage()
        if usage.get("total_tokens"):
            result = {**result, "usage": usage}
    except Exception:
        pass

    reply = result.get("reply") or result.get("message") or ""
    conv_title = None
    if title_fut is not None:
        try:
            conv_title = title_fut.result(timeout=3)
        except Exception:
            from session.title_gen import fallback_title

            conv_title = fallback_title(body.message)

    try:
        append_turn(
            body.session_id,
            "user",
            body.message,
            intent=parsed["intent"],
            user_id=body.user_id,
            title=conv_title,
            project_id=project_id,
        )
        if reply:
            append_turn(
                body.session_id,
                "assistant",
                str(reply),
                intent=parsed["intent"],
                user_id=body.user_id,
                project_id=project_id,
            )
    except session_store.SessionForbidden:
        return {
            "ok": False,
            "intent": "FORBIDDEN",
            "session_id": body.session_id,
            "result": {
                "ok": False,
                "reply": "Accès refusé à cette conversation.",
                "error": "accès refusé",
                "forbidden": True,
            },
        }

    # Voix : uniquement si demandé, phrase valide, jamais le JSON brut
    audio_url = None
    if body.voice and reply and result.get("ok"):
        try:
            spoken = speak(str(reply))
            if spoken.get("ok"):
                audio_url = spoken.get("audio_url")
        except Exception:
            audio_url = None

    out = {
        "ok": result.get("ok", False),
        "intent": parsed["intent"],
        "payload": parsed["payload"],
        "session_id": body.session_id,
        "audio_url": audio_url,
        "title": conv_title,
        "result": result,
    }
    if isinstance(result, dict) and result.get("usage"):
        out["usage"] = result["usage"]
    return out
