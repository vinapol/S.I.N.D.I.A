"""Implémentation interne /chat."""
from __future__ import annotations

from api._deps import *  # noqa: F403
from api.schemas import ChatRequest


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

    # Titre IA en parallèle du parse/dispatch (1er message seulement)
    title_fut = None
    if not history:
        from session.title_gen import submit_title

        title_fut = submit_title(body.message)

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

    return {
        "ok": result.get("ok", False),
        "intent": parsed["intent"],
        "payload": parsed["payload"],
        "session_id": body.session_id,
        "audio_url": audio_url,
        "title": conv_title,
        "result": result,
    }
