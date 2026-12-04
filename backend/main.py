"""Orchestrateur SINDIA — Input → Déterminisme → Mémoire (+ session + documents)."""

from __future__ import annotations

import os

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from datetime import datetime

from core.dispatch import dispatch
from input.parse import parse
from core.relations_ops import add_pair, add_relation_decl, add_set_op
from core.relations_store import add_instance, add_subset
from memory.create_memory import create_memory
from memory.documents import (
    delete_document,
    list_documents,
    read_document,
    resolve_document_path,
    save_document,
)
from memory.conflicts import resolve_fact
from memory.external_sources import ingest_text
from memory.manage import delete_fact_row, list_facts, update_fact
from memory.relations_candidates import decide_candidate, list_candidates
from memory.relations_manage import (
    delete_decl,
    delete_instance,
    delete_pair,
    delete_set_op,
    delete_subset,
    list_relations,
    rename_symbol,
)
from session.history import (
    append_turn,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_history,
    list_conversations,
)
from tools.inference_tools import derive_graph
from contextlib import asynccontextmanager
from perception import engine as perception_engine
from perception import scheduler as perception_scheduler
from exploration import scheduler as exploration_scheduler
from memory import consolidation as consolidation_engine
from memory import consolidation_scheduler
from voice.tts import OUTPUT_DIR as TTS_OUTPUT_DIR, resolve_audio_path, speak
from tools.registry import set_enabled, tool_catalog
from tools.mcp_client import DEFAULT_TIMEOUT, mcp_delete, mcp_probe, mcp_save, mcp_servers
from tools.sysmon import system_snapshot


from core.identity import DEFAULT_USER_ID
@asynccontextmanager
async def _lifespan(app: FastAPI):
    try:
        from auth.users import bootstrap_users

        boot = bootstrap_users()
        if boot.get("created"):
            print(f"[auth] utilisateur bootstrap créé : {boot.get('user_id')}")
        elif boot.get("error"):
            print(f"[auth] {boot.get('error')}")
    except Exception as exc:
        print(f"[auth] bootstrap impossible : {exc}")
    # Phase 3 : boucle perception (jobs capteurs, anomalie → mémoire)
    perception_scheduler.start()
    # Niveau 1 : boucle d'errance et d'exploration autonome de code
    exploration_scheduler.start()
    # Veille autonome : search seed + gate LLM (si WEB_SEARCH_SEED_AUTO)
    try:
        from exploration.search_seed import bootstrap_auto

        boot_seed = bootstrap_auto()
        if boot_seed.get("started") or boot_seed.get("veille"):
            print(
                f"[exploration] search_seed auto "
                f"started={boot_seed.get('started')} "
                f"veille={bool(boot_seed.get('veille'))}"
            )
    except Exception as exc:
        print(f"[exploration] search_seed bootstrap impossible : {exc}")
    # Phase 10 : consolidation (« sommeil »)
    consolidation_scheduler.start()
    # Digest matin / soir (thread optionnel si DIGEST_SCHEDULER=1)
    try:
        from world.digest import start_scheduler as digest_start

        if digest_start():
            print("[digest] scheduler démarré")
    except Exception as exc:
        print(f"[digest] scheduler impossible : {exc}")
    # Phase 5 puissance : règles causales manuelles (pas de CAUSAL_LEARN)
    try:
        import os as _os

        if _os.getenv("CAUSAL_MANUAL_SEED", "1").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }:
            from causality.manual_rules import seed_manual_rules

            seeded = seed_manual_rules()
            print(
                f"[causal] manual seed created={seeded.get('created')} "
                f"skipped={seeded.get('skipped')} errors={seeded.get('errors')}"
            )
    except Exception as exc:
        print(f"[causal] manual seed impossible : {exc}")
    yield
    try:
        from world.digest import stop_scheduler as digest_stop

        digest_stop()
    except Exception:
        pass
    consolidation_scheduler.stop()
    exploration_scheduler.stop()
    perception_scheduler.stop()


app = FastAPI(
    title="SINDIA",
    description=(
        "Symbolique Inference Network Deterministic Intelligence Assistant — "
        "input → déterminisme → tools → mémoire"
    ),
    version="0.0.1",
    lifespan=_lifespan,
)

_CORS_DEFAULT = [
    "http://127.0.0.1:5175",
    "http://localhost:5175",
    "http://127.0.0.1:5176",
    "http://localhost:5176",
]
# Origines supplémentaires : BACKEND_CORS_ORIGINS="http://192.168.1.20:8000,…"
_cors_env = [o.strip() for o in os.getenv("BACKEND_CORS_ORIGINS", "").split(",") if o.strip()]
# App mobile sur le LAN (téléphone / émulateur) : http://10.x.x.x, 172.16-31.x.x, 192.168.x.x
_CORS_LAN_RE = r"^http://(10\.|172\.(1[6-9]|2\d|3[01])\.|192\.168\.)[0-9.]+(:\d+)?$"

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_DEFAULT + _cors_env,
    allow_origin_regex=_CORS_LAN_RE,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Auth après CORS (dernier add_middleware = premier exécuté côté requête)
from auth.middleware import AuthMiddleware  # noqa: E402

app.add_middleware(AuthMiddleware)


@app.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception):
    """Jamais de crash worker nu : réponse JSON + log."""
    if isinstance(exc, StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"ok": False, "detail": exc.detail},
        )
    print(f"[error] {request.method} {request.url.path}: {exc!r}")
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error": "internal_error",
            "detail": str(exc)[:300],
            "path": request.url.path,
        },
    )


class ChatRequest(BaseModel):
    message: str
    user_id: str = Field(default=DEFAULT_USER_ID)
    session_id: str = Field(default="default")
    voice: bool = Field(default=False, description="Synthétiser la réponse (Pocket TTS)")
    project_id: str | None = Field(
        default=None,
        description="Scope projet pour une nouvelle session (sinon hors projet)",
    )


class TTSRequest(BaseModel):
    text: str
    voice: str | None = None


class SessionCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    title: str | None = None
    project_id: str | None = None


class SessionUpdate(BaseModel):
    title: str | None = None
    project_id: str | None = None
    clear_project: bool = False


class SessionStripArtifact(BaseModel):
    lang: str = "text"
    body: str
    user_id: str = Field(default=DEFAULT_USER_ID)
    clear_mail_draft: bool = False


class SessionPatchArtifact(BaseModel):
    lang: str = "text"
    old_body: str
    new_body: str
    user_id: str = Field(default=DEFAULT_USER_ID)


class FactCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    content: str
    tags: list[str] = Field(default_factory=list)
    source: str = Field(default="user", description="user|doc|web|mcp|capteur|inference")
    confiance: float = Field(default=1.0, ge=0.0, le=1.0)
    valid_from: datetime | None = None
    valid_until: datetime | None = None


class FactUpdate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    content: str
    tags: list[str] | None = None
    valid_until: datetime | None = None
    confiance: float | None = Field(default=None, ge=0.0, le=1.0)


class SubsetCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    child: str
    parent: str


class InstanceCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    element: str
    set_name: str
    media_uri: str | None = None


class SetOpCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    result: str
    op: str
    left: str
    right: str


class DeclCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    name: str
    domain: str
    codomain: str


class PairCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    rel_name: str
    left_el: str
    right_el: str


class ToolToggle(BaseModel):
    enabled: bool


@app.get("/health")
def health():
    from auth.config import AUTH_ENABLED

    return {
        "status": "ok",
        "project": "sindia",
        "auth_enabled": AUTH_ENABLED,
        "layers": [
            "input",
            "determinism",
            "tools",
            "memory",
            "documents",
            "presence",
            "session",
            "auth",
        ],
    }


# --- Authentification ---------------------------------------------------------


class AuthLoginBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    password: str


class AuthPasswordBody(BaseModel):
    old_password: str
    new_password: str


@app.get("/auth/status")
def auth_status():
    from auth.config import AUTH_ENABLED, BOOTSTRAP_USER
    from auth.users import count_users

    n = 0
    try:
        n = count_users()
    except Exception:
        n = -1
    return {
        "ok": True,
        "enabled": AUTH_ENABLED,
        "users": n,
        "bootstrap_user": BOOTSTRAP_USER if n == 0 else None,
        "needs_bootstrap": AUTH_ENABLED and n == 0,
    }


@app.post("/auth/login")
def auth_login(body: AuthLoginBody, response: Response):
    from auth.config import (
        AUTH_ENABLED,
        COOKIE_NAME,
        COOKIE_SAMESITE,
        COOKIE_SECURE,
        TOKEN_TTL_S,
    )
    from auth.tokens import issue_token
    from auth.users import authenticate, bootstrap_users, count_users

    if not AUTH_ENABLED:
        return {"ok": True, "auth_disabled": True, "user_id": body.user_id}

    if count_users() == 0:
        boot = bootstrap_users()
        if not boot.get("ok"):
            raise HTTPException(status_code=503, detail=boot.get("error") or "bootstrap")

    user = authenticate(body.user_id.strip(), body.password)
    if not user:
        raise HTTPException(status_code=401, detail="identifiants invalides")
    token = issue_token(user["user_id"])
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
        max_age=TOKEN_TTL_S,
        path="/",
    )
    return {
        "ok": True,
        "user_id": user["user_id"],
        "display_name": user.get("display_name"),
        "token": token,
        "expires_in": TOKEN_TTL_S,
    }


@app.post("/auth/logout")
def auth_logout(response: Response):
    from auth.config import COOKIE_NAME, COOKIE_SAMESITE, COOKIE_SECURE

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        httponly=True,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
    )
    return {"ok": True}


@app.get("/auth/me")
def auth_me(request: Request):
    from auth.config import AUTH_ENABLED
    from auth.middleware import resolve_user
    from auth.users import get_user

    if not AUTH_ENABLED:
        return {"ok": True, "auth_disabled": True, "user_id": DEFAULT_USER_ID}
    payload = resolve_user(request)
    if not payload:
        raise HTTPException(status_code=401, detail="non authentifié")
    user = get_user(payload["user_id"])
    return {
        "ok": True,
        "user_id": payload["user_id"],
        "display_name": (user or {}).get("display_name") or payload["user_id"],
    }


@app.post("/auth/password")
def auth_change_password(body: AuthPasswordBody, request: Request):
    from auth.config import AUTH_ENABLED
    from auth.middleware import resolve_user
    from auth.users import change_password

    if not AUTH_ENABLED:
        return {"ok": False, "error": "auth désactivée"}
    payload = resolve_user(request)
    if not payload:
        raise HTTPException(status_code=401, detail="non authentifié")
    res = change_password(payload["user_id"], body.old_password, body.new_password)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "échec")
    return res


@app.post("/chat")
def chat(body: ChatRequest):
    # Pas d'ensure ici : une conversation vide ne doit pas apparaître
    # tant qu'aucun tour n'est enregistré (append_turn s'en charge).
    try:
        return _chat_impl(body)
    except Exception as exc:
        # Réponse exploitable même si parse/dispatch/DB plantent
        print(f"[chat] échec : {exc!r}")
        err_reply = (
            "Désolé, une erreur interne est survenue. "
            "Réessaie dans un instant — le backend reste disponible."
        )
        try:
            append_turn(
                body.session_id,
                "user",
                body.message,
                intent="ERROR",
                user_id=body.user_id,
                project_id=body.project_id,
            )
            append_turn(
                body.session_id,
                "assistant",
                err_reply,
                intent="ERROR",
                user_id=body.user_id,
                project_id=body.project_id,
            )
        except Exception:
            pass
        return {
            "ok": False,
            "intent": "ERROR",
            "payload": {"user_id": body.user_id},
            "session_id": body.session_id,
            "audio_url": None,
            "error": str(exc)[:300],
            "result": {"ok": False, "reply": err_reply, "error": str(exc)[:200]},
        }


def _chat_impl(body: ChatRequest) -> dict:
    from session import store as session_store
    from session.projects import context_for_chat

    history = get_history(body.session_id)
    sess = session_store.get(body.session_id)
    # Session existante garde son project_id ; sinon body.project_id (scope UI)
    project_id = (sess or {}).get("project_id") or body.project_id

    # Titre IA en parallèle du parse/dispatch (1er message seulement)
    title_fut = None
    if not history:
        from session.title_gen import submit_title

        title_fut = submit_title(body.message)

    parsed = parse(body.message, user_id=body.user_id)
    if not parsed.get("ok"):
        return {"ok": False, "stage": "input", **parsed}

    # session_id + project_id toujours dans le payload (rename / attach / mail)
    payload = dict(parsed.get("payload") or {})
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


@app.post("/tts")
def tts(body: TTSRequest):
    return speak(body.text, voice=body.voice)


@app.get("/tts/audio/{filename}")
def tts_audio(filename: str):
    from voice.tts import media_type_for

    path = resolve_audio_path(filename)
    if path is None:
        raise HTTPException(status_code=404, detail="audio introuvable")
    return FileResponse(
        path=TTS_OUTPUT_DIR / filename,
        media_type=media_type_for(filename),
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


class FileWriteBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    path: str
    content: str
    append: bool = False


@app.post("/files/write")
def files_write(body: FileWriteBody):
    """Écrit un fichier local (HITL depuis l'éditeur de code du chat)."""
    from tools.file_ops import create_file

    return create_file(
        user_id=body.user_id,
        path=body.path,
        content=body.content,
        append=body.append,
    )


class FileReadBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    path: str
    max_chars: int = 0


@app.post("/files/read")
def files_read(body: FileReadBody):
    from tools.file_ops import read_local_file

    return read_local_file(
        user_id=body.user_id,
        path=body.path,
        max_chars=body.max_chars or 0,
    )


class FileListBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    path: str | None = None
    max_entries: int = 400
    max_depth: int = 6


@app.post("/files/list")
def files_list(body: FileListBody):
    """Arborescence projet pour l'éditeur Code."""
    from tools.file_ops import list_project_tree

    return list_project_tree(
        body.user_id,
        path=body.path,
        max_entries=body.max_entries,
        max_depth=body.max_depth,
    )


class LlmModeBody(BaseModel):
    mode: str  # chat | code
    warm: bool = False


@app.get("/llm/runtime")
def llm_runtime_get():
    from input.ollama_runtime import runtime_status

    return runtime_status()


@app.post("/llm/runtime/mode")
def llm_runtime_mode(body: LlmModeBody):
    from input.ollama_runtime import ensure_mode

    mode = (body.mode or "chat").strip().casefold()
    if mode not in {"chat", "code"}:
        raise HTTPException(status_code=400, detail="mode doit être chat|code")
    return ensure_mode(mode, warm=bool(body.warm))  # type: ignore[arg-type]


class CodeChatBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    session_id: str = Field(default="default")
    message: str
    path: str | None = None
    file_content: str | None = None
    selection: str | None = None


@app.post("/code/chat")
def code_chat_endpoint(body: CodeChatBody):
    from session.code_chat import code_chat

    return code_chat(
        user_id=body.user_id,
        session_id=body.session_id or "default",
        message=body.message,
        path=body.path,
        file_content=body.file_content,
        selection=body.selection,
    )


@app.get("/code/chat/history")
def code_chat_history(
    user_id: str = DEFAULT_USER_ID,
    session_id: str = "default",
    limit: int = 200,
):
    from session.code_chat import list_turns

    return list_turns(user_id, session_id, limit=limit)


@app.get("/assist/themes")
def assist_themes():
    """Playbooks métier (organisation, mail, prospection)."""
    from session.themes import themes_status

    return themes_status()


@app.post("/assist/themes/apply")
def assist_themes_apply(user_id: str = DEFAULT_USER_ID):
    """Applique les sujets d'errance métier au moteur d'exploration."""
    from session.themes import apply_themes_to_exploration

    return apply_themes_to_exploration(user_id)


@app.get("/assist/daily/status")
def assist_daily_status(user_id: str = DEFAULT_USER_ID):
    """État du pack d'objectifs quotidiens (business + self-improve + veille)."""
    from world.daily_objectives import status as daily_status

    return daily_status(user_id)


@app.post("/assist/daily/ensure")
def assist_daily_ensure(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Seed idempotent du pack du jour (+ veille marché si active)."""
    from world.daily_objectives import ensure_daily_objectives

    return ensure_daily_objectives(user_id, force=force)


@app.post("/assist/daily/run-pack")
def assist_daily_run_pack(
    user_id: str = DEFAULT_USER_ID,
    force: bool = False,
    slot: str = "auto",
):
    """Digest pack : matin (ensure+briefing) / soir / auto selon l'heure.

    Alias documenté de ``/assist/digest/run`` + ensure.
    slot=morning|evening|auto|both — voir ``world.digest.run_pack``.
    Scheduler optionnel : ``DIGEST_SCHEDULER=1`` (heures DIGEST_MORNING_HOUR /
    DIGEST_EVENING_HOUR, défaut 8h / 18h Europe/Paris).
    """
    from world.digest import run_pack

    return run_pack(user_id, slot=slot, force=force)


@app.post("/assist/veille/apply")
def assist_veille_apply(user_id: str = DEFAULT_USER_ID):
    """Sujets + seeds URL de veille marché Techer → exploration web."""
    from session.themes import apply_veille_to_exploration

    return apply_veille_to_exploration(user_id)


@app.get("/assist/briefing/status")
def assist_briefing_status(user_id: str = DEFAULT_USER_ID):
    """Dernier briefing proactif (toast / TTS / pending chat)."""
    from world.briefing import status as briefing_status

    return briefing_status(user_id)


@app.post("/assist/briefing/announce")
def assist_briefing_announce(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Rejoue le briefing du pack quotidien (toast + TTS)."""
    from world.briefing import announce_daily_pack
    from world.daily_objectives import pack_goals_for, self_improve_goal_for, status as daily_status

    st = daily_status(user_id)
    return announce_daily_pack(
        user_id,
        goals=st.get("goals") or pack_goals_for(),
        self_improve=st.get("self_improve") or self_improve_goal_for(),
        veille_seeds=10 if st.get("veille_seeded") else 0,
        open_plans=int(st.get("open") or 0),
        force=force,
    )


@app.get("/assist/digest/status")
def assist_digest_status(user_id: str = DEFAULT_USER_ID):
    """Dernière run digest matin/soir + config scheduler."""
    from world.digest import status as digest_status

    return digest_status(user_id)


@app.post("/assist/digest/run")
def assist_digest_run(
    kind: str = "morning",
    user_id: str = DEFAULT_USER_ID,
    force: bool = False,
):
    """Lance un digest : kind=morning|evening."""
    from world.digest import run_digest

    return run_digest(kind, user_id, force=force)


@app.post("/assist/digest/morning")
def assist_digest_morning(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Pack quotidien + briefing du matin."""
    from world.digest import run_morning_digest

    return run_morning_digest(user_id, force=force)


@app.post("/assist/digest/evening")
def assist_digest_evening(user_id: str = DEFAULT_USER_ID, force: bool = False):
    """Résumé du soir (plans ouverts + faits récents)."""
    from world.digest import run_evening_digest

    return run_evening_digest(user_id, force=force)


class MailSendBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    to: str | None = None
    subject: str | None = None
    body: str | None = None
    panel: str | None = None  # texte brut du panneau brouillon


@app.post("/assist/mail/send")
def assist_mail_send(body: MailSendBody):
    """Envoi HITL depuis le bouton Envoyer (prend en compte les edits du panneau)."""
    from session.assist import confirm_mail_send, parse_draft_panel

    to, subject, content = body.to, body.subject, body.body
    if body.panel:
        parsed = parse_draft_panel(body.panel)
        to = to or parsed.get("to") or None
        subject = subject if subject is not None else parsed.get("subject")
        content = content if content is not None else parsed.get("body")
    return confirm_mail_send(
        user_id=body.user_id,
        to=to,
        subject=subject,
        body=content,
    )


@app.get("/assist/mail/threads")
def assist_mail_threads(user_id: str = DEFAULT_USER_ID, statut: str | None = None, limit: int = 30):
    from memory.mail_threads import list_threads

    return list_threads(user_id, statut=statut, limit=limit)


@app.get("/assist/mail/relances")
def assist_mail_relances(user_id: str = DEFAULT_USER_ID, limit: int = 20):
    """Relances dues selon l'horloge propre (SINDIA_NOW / maintenant)."""
    from memory.mail_threads import due_relances

    return due_relances(user_id, limit=limit)


@app.post("/assist/mail/sync")
def assist_mail_sync(user_id: str = DEFAULT_USER_ID):
    """Détecte les réponses Gmail sur les fils suivis → statut replied."""
    from memory.mail_threads import sync_replies

    return sync_replies(user_id)


class MailThreadAction(BaseModel):
    user_id: str = DEFAULT_USER_ID
    days: int = 2


@app.post("/assist/mail/threads/{thread_id}/snooze")
def assist_mail_snooze(thread_id: str, body: MailThreadAction):
    from memory.mail_threads import snooze

    return snooze(body.user_id, thread_id, days=body.days)


@app.post("/assist/mail/threads/{thread_id}/close")
def assist_mail_close(thread_id: str, user_id: str = DEFAULT_USER_ID):
    from memory.mail_threads import close_thread

    return close_thread(user_id, thread_id)


# --- Suivi Codeur / Texer (liens génération) ---


@app.get("/assist/codeur/suivi")
def assist_codeur_suivi(
    include_closed: bool = False,
    limit: int = 40,
):
    """Pitches Codeur → Texer prêts à ouvrir / répondre (pas d'envoi auto)."""
    from world.slack_codeur import list_codeur_suivi

    return list_codeur_suivi(include_closed=include_closed, limit=limit)


class CodeurSuiviCloseBody(BaseModel):
    reason: str = Field(
        default="done",
        description="done = répondu / traité ; no_reply = on ne répond pas",
    )


@app.post("/assist/codeur/suivi/{item_id}/close")
def assist_codeur_suivi_close(
    item_id: str,
    body: CodeurSuiviCloseBody | None = None,
):
    from world.slack_codeur import close_codeur_suivi

    reason = (body.reason if body else None) or "done"
    return close_codeur_suivi(item_id, reason=reason)


# --- Triage inbox pub / utiles (boucle HITL) ---


@app.post("/assist/mail/triage/run")
def assist_mail_triage_run(
    user_id: str = DEFAULT_USER_ID,
    force: bool = True,
    train: bool = False,
    limit: int | None = None,
    query: str | None = None,
):
    """Scan inbox → classifie → propose 1 plan HITL.

    ``train=true`` : jusqu'à TRAIN_MAX mails inbox (apprentissage historique).
    """
    from session.mail_triage import run_triage

    try:
        return run_triage(
            user_id,
            force=force or train,
            train=train,
            limit=limit,
            query=query,
        )
    except Exception as e:
        return {"ok": False, "error": f"triage interrompu : {e}", "reply": "Aucun mail scanné."}


@app.post("/assist/mail/triage/train-full")
def assist_mail_triage_train_full(
    user_id: str = DEFAULT_USER_ID,
    limit: int | None = None,
    query: str | None = None,
):
    """Full-inbox : scan large + auto-learn des guesses nettes (sans Gmail)."""
    from session.mail_triage import train_full_inbox

    try:
        return train_full_inbox(user_id, limit=limit, query=query)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/assist/mail/triage")
def assist_mail_triage_list(user_id: str = DEFAULT_USER_ID, limit: int = 200):
    from session.mail_triage import list_pending

    try:
        return list_pending(user_id, limit=limit)
    except Exception as e:
        return {"ok": False, "data": [], "count": 0, "error": str(e)}


class MailTriageGuessBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    guess: str  # promo | utile | incertain


@app.post("/assist/mail/triage/{item_id}/guess")
def assist_mail_triage_guess(item_id: str, body: MailTriageGuessBody):
    from session.mail_triage import set_guess

    return set_guess(body.user_id, item_id, body.guess)


@app.get("/assist/mail/triage/brief")
def assist_mail_triage_brief(user_id: str = DEFAULT_USER_ID):
    from session.mail_triage import brief

    return {"ok": True, **brief(user_id)}


@app.post("/assist/mail/triage/apply")
def assist_mail_triage_apply(user_id: str = DEFAULT_USER_ID):
    """Valide le triage pending → archive pubs + label utiles."""
    from session.mail_triage import apply_pending

    return apply_pending(user_id)


@app.post("/assist/mail/triage/learn")
def assist_mail_triage_learn(user_id: str = DEFAULT_USER_ID):
    """Apprend les poids depuis les guesses — sans modifier Gmail."""
    from session.mail_triage import learn_pending

    return learn_pending(user_id)


@app.post("/assist/mail/triage/purge-noise")
def assist_mail_triage_purge_noise(user_id: str = DEFAULT_USER_ID):
    """Retire les ∈ promo/utile/incertain dont l'élément est du bruit lexical."""
    from world.mail_learn import purge_noise_weights

    return purge_noise_weights(user_id)


@app.post("/assist/mail/triage/reject")
def assist_mail_triage_reject(user_id: str = DEFAULT_USER_ID):
    from session.mail_triage import reject_pending

    return reject_pending(user_id)


# --- Multi-projets + code HITL + git remotes ---


class ProjectBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str
    kind: str = "code"  # pro | code
    description: str | None = None
    root_path: str | None = None
    stack: str = "fullstack"
    targets: list[str] | None = None
    test_cmd: str | None = None
    lint_cmd: str | None = None
    ignore_globs: list[str] | None = None
    remote_provider: str | None = None
    remote_url: str | None = None
    default_branch: str = "main"
    activate: bool = False


@app.get("/assist/projects")
def assist_projects_list(user_id: str = DEFAULT_USER_ID):
    from session.projects import default_sindia_project, list_projects

    default_sindia_project(user_id)
    return list_projects(user_id)


@app.post("/assist/projects")
def assist_projects_create(body: ProjectBody):
    from session.projects import create_project

    return create_project(
        user_id=body.user_id,
        name=body.name,
        kind=body.kind,
        description=body.description,
        root_path=body.root_path,
        stack=body.stack,
        targets=body.targets,
        test_cmd=body.test_cmd,
        lint_cmd=body.lint_cmd,
        ignore_globs=body.ignore_globs,
        remote_provider=body.remote_provider,
        remote_url=body.remote_url,
        default_branch=body.default_branch,
        activate=body.activate,
    )


@app.post("/assist/projects/deactivate")
@app.post("/assist/projects/clear")
def assist_projects_clear(user_id: str = DEFAULT_USER_ID):
    """Désélectionne le projet actif → historique de base.

    Deux chemins (deactivate + clear) : évite le 405 quand
    `/assist/projects/{project_id}` capture `clear` avant reload.
    """
    from session.projects import clear_active_project

    return clear_active_project(user_id)


@app.post("/assist/projects/{project_id}/activate")
def assist_projects_activate(project_id: str, user_id: str = DEFAULT_USER_ID):
    from session.projects import activate_project

    return activate_project(user_id, project_id)


@app.delete("/assist/projects/{project_id}")
def assist_projects_delete(project_id: str, user_id: str = DEFAULT_USER_ID):
    from session.projects import delete_project

    return delete_project(user_id, project_id)


class CodeApplyBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    path: str | None = None
    content: str | None = None
    message: str = ""


@app.post("/assist/code/propose")
def assist_code_propose(body: CodeApplyBody):
    from session.code_edit import propose_edit

    return propose_edit(
        body.user_id, body.message or "patch", path=body.path, content=body.content
    )


@app.post("/assist/code/compose")
def assist_code_compose(body: CodeApplyBody):
    """Plan → snippets → squelette HITL (assemblage)."""
    from session.code_compose import compose_proposal

    return compose_proposal(
        body.user_id, body.message or "compose", path=body.path
    )


@app.post("/assist/code/compose/retry")
def assist_code_compose_retry(user_id: str = DEFAULT_USER_ID):
    from session.code_compose import retry_compose_after_tests

    return retry_compose_after_tests(user_id)


@app.post("/assist/code/apply-test")
def assist_code_apply_test(user_id: str = DEFAULT_USER_ID):
    from session.code_compose import apply_and_test

    return apply_and_test(user_id)


@app.post("/assist/code/apply")
def assist_code_apply(user_id: str = DEFAULT_USER_ID):
    from session.code_edit import apply_pending

    return apply_pending(user_id)


@app.post("/assist/code/discard")
def assist_code_discard(user_id: str = DEFAULT_USER_ID):
    from session.code_edit import discard_pending

    return discard_pending(user_id)


@app.post("/assist/code/test")
def assist_code_test(user_id: str = DEFAULT_USER_ID):
    from session.code_edit import run_project_tests

    return run_project_tests(user_id)


# --- Demandes d'outils HITL (Sindia → Cursor) ---


@app.get("/assist/tools/requests")
def assist_tool_requests_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str = "pending",
    limit: int = 30,
):
    from world.tool_request import list_requests

    return list_requests(user_id, statut=statut, limit=limit)


class ToolRequestCreate(BaseModel):
    user_id: str = DEFAULT_USER_ID
    intent: str
    why: str = ""
    name_hint: str | None = None
    priority: int = 5
    source: str = "manual"
    args_schema: dict | None = None


@app.post("/assist/tools/requests")
def assist_tool_requests_create(body: ToolRequestCreate):
    from world.tool_request import propose_request

    return propose_request(
        body.user_id,
        intent=body.intent,
        why=body.why or body.intent,
        name_hint=body.name_hint,
        args_schema=body.args_schema,
        source=body.source,
        priority=body.priority,
    )


class ToolRequestDecide(BaseModel):
    user_id: str = DEFAULT_USER_ID
    accept: bool


@app.post("/assist/tools/requests/{request_id}/decide")
def assist_tool_requests_decide(request_id: str, body: ToolRequestDecide):
    from world.tool_request import decide

    return decide(body.user_id, request_id, accept=body.accept)


class ToolRequestFulfill(BaseModel):
    user_id: str = DEFAULT_USER_ID
    tool_name: str
    conditions: list[str] | None = None


@app.post("/assist/tools/requests/{request_id}/fulfill")
def assist_tool_requests_fulfill(request_id: str, body: ToolRequestFulfill):
    from world.tool_request import fulfill

    return fulfill(
        body.user_id,
        request_id,
        tool_name=body.tool_name,
        conditions=body.conditions,
    )


@app.get("/assist/tools/requests/{request_id}/spec")
def assist_tool_requests_spec(request_id: str, user_id: str = DEFAULT_USER_ID):
    from world.tool_request import read_spec_markdown

    return read_spec_markdown(user_id, request_id)


@app.post("/assist/tools/inbox/rebuild")
def assist_tools_inbox_rebuild(user_id: str = DEFAULT_USER_ID):
    """Régénère ``tool_requests/PENDING.md`` depuis la file PG."""
    from world.tool_request import rebuild_inbox

    path = rebuild_inbox(user_id=user_id)
    return {"ok": True, "inbox": path}


class ToolExploreBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    max_propose: int = 6
    dry_run: bool = False
    queries: list[str] | None = None


@app.post("/assist/tools/explore")
def assist_tools_explore(body: ToolExploreBody):
    """Web → file tool_requests (HITL), sans écriture graphe."""
    from world.tool_explore import explore_tool_needs
    from world.tool_request import rebuild_inbox

    out = explore_tool_needs(
        body.user_id,
        queries=body.queries,
        max_propose=max(1, min(int(body.max_propose or 6), 8)),
        dry_run=bool(body.dry_run),
    )
    if not body.dry_run:
        try:
            out["inbox"] = rebuild_inbox(user_id=body.user_id)
        except Exception:
            pass
    return out


class GitTokenBody(BaseModel):
    provider: str  # github | gitlab
    token: str


@app.get("/assist/git/status")
def assist_git_status():
    from session.git_remote import token_status

    return token_status()


@app.post("/assist/git/token")
def assist_git_token(body: GitTokenBody):
    from session.git_remote import set_token

    return set_token(body.provider, body.token)


@app.get("/assist/git/repos")
def assist_git_repos(provider: str = "github", limit: int = 30):
    from session.git_remote import list_repos

    return list_repos(provider, limit=limit)


class GitCloneBody(BaseModel):
    provider: str
    clone_url: str
    name: str | None = None
    user_id: str = DEFAULT_USER_ID
    default_branch: str = "main"
    activate: bool = True


@app.post("/assist/git/clone")
def assist_git_clone(body: GitCloneBody):
    from session.git_remote import clone_repo

    return clone_repo(
        body.provider,
        clone_url=body.clone_url,
        name=body.name,
        user_id=body.user_id,
        default_branch=body.default_branch,
        activate=body.activate,
    )


class GitPRBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    branch: str
    title: str
    body: str = ""
    commit_message: str = "chore: patch SINDIA"
    push: bool = True
    open_mr: bool = True


@app.post("/assist/git/pr")
def assist_git_pr(body: GitPRBody):
    """HITL : branche + commit + push optionnel + PR/MR."""
    from session.git_remote import create_branch_commit_push, open_merge_request

    step = create_branch_commit_push(
        body.user_id,
        branch=body.branch,
        commit_message=body.commit_message,
        push=body.push,
    )
    if not step.get("ok"):
        return step
    if not body.open_mr:
        return step
    mr = open_merge_request(
        body.user_id,
        title=body.title,
        body=body.body,
        head_branch=body.branch,
    )
    return {"ok": mr.get("ok") and step.get("ok"), "git": step, "mr": mr}


@app.post("/exploration/challenges/derive")
def exploration_derive(user_id: str = DEFAULT_USER_ID, limit: int = 5):
    from exploration.derived_challenges import derive_from_project

    return derive_from_project(user_id, limit=limit)


@app.get("/exploration/bench")
def exploration_bench(user_id: str = DEFAULT_USER_ID):
    from exploration.derived_challenges import run_bench

    return run_bench(user_id)


@app.post("/exploration/curriculum/seed")
def exploration_curriculum_seed(force: bool = False):
    from exploration.code_challenges import seed_curriculum

    return seed_curriculum(force=force)


@app.get("/tools")
def tools_list():
    return {"ok": True, "tools": tool_catalog()}


class RunPythonBody(BaseModel):
    code: str = ""
    path: str | None = None
    user_id: str = DEFAULT_USER_ID
    timeout_s: float | None = None


# IMPORTANT : déclaré AVANT /tools/{name} sinon POST → 405 (route paramétrique).
@app.post("/tools/run_python")
def tools_run_python(body: RunPythonBody):
    """Console / exécuteur Python sandboxé (whitelist stdlib)."""
    from tools.run_python import run_python

    return run_python(
        body.user_id or DEFAULT_USER_ID,
        code=body.code or None,
        path=body.path,
        timeout_s=body.timeout_s,
    )


class CadMakeBoxBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str | None = None
    sx: float = 40.0
    sy: float = 25.0
    sz: float = 3.0


class CadMakeBracketBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str | None = None
    width: float = 40.0
    depth: float = 25.0
    height: float = 20.0
    thickness: float = 3.0


@app.get("/cad/backends")
def cad_backends_http():
    from tools.cad_tools import cad_backends

    return cad_backends()


@app.post("/cad/make_box")
def cad_make_box_http(body: CadMakeBoxBody):
    from tools.cad_tools import cad_make_box

    return cad_make_box(
        body.user_id,
        name=body.name,
        sx=body.sx,
        sy=body.sy,
        sz=body.sz,
    )


@app.post("/cad/make_bracket")
def cad_make_bracket_http(body: CadMakeBracketBody):
    from tools.cad_tools import cad_make_bracket

    return cad_make_bracket(
        body.user_id,
        name=body.name,
        width=body.width,
        depth=body.depth,
        height=body.height,
        thickness=body.thickness,
    )


@app.get("/cad/meshes")
def cad_list_meshes_http():
    from tools.cad_tools import cad_list_meshes

    return cad_list_meshes()


@app.delete("/cad/mesh/{mesh_id}")
def cad_delete_mesh_http(mesh_id: str):
    from tools.cad_tools import cad_delete_mesh

    result = cad_delete_mesh(mesh_id=mesh_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "introuvable"))
    return result


@app.get("/cad/mesh/{mesh_id}/file")
def cad_mesh_file_http(mesh_id: str):
    """Sert le STL d'une pièce (atelier / meshes) pour le viewer navigateur."""
    import json
    from pathlib import Path

    from tools.cad_tools import cad_list_meshes

    mid = mesh_id.strip()
    listed = cad_list_meshes()
    stl: Path | None = None
    for m in listed.get("meshes") or []:
        if str(m.get("id")) == mid:
            cand = Path(str(m.get("path") or ""))
            if cand.is_file():
                stl = cand
            break
    if stl is None:
        home = Path.home() / ".sindia"
        for cand in (home / "meshes" / f"{mid}.stl", home / "parts" / f"{mid}.stl"):
            if cand.is_file():
                stl = cand
                break
        meta = home / "meshes" / f"{mid}.json"
        if stl is None and meta.is_file():
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
                cand = Path(str(data.get("path") or ""))
                if cand.is_file():
                    stl = cand
            except Exception:
                pass
    if stl is None or not stl.is_file():
        raise HTTPException(status_code=404, detail="mesh introuvable")
    return FileResponse(
        path=str(stl),
        media_type="model/stl",
        filename=stl.name,
    )


class CadAtelierNewBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    name: str | None = None
    kind: str = "box"
    sx: float | None = None
    sy: float | None = None
    sz: float | None = None
    width: float | None = None
    depth: float | None = None
    height: float | None = None
    thickness: float | None = None
    radius: float | None = None
    diameter: float | None = None
    radius1: float | None = None
    radius2: float | None = None
    radius_major: float | None = None
    radius_minor: float | None = None


class CadAtelierOpBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    mesh_id: str | None = None
    op: str
    face: str = "top"
    distance: float | None = None
    height: float | None = None
    radius: float | None = None
    length: float | None = None
    diameter: float | None = None
    depth: float | None = None
    inset: float | None = None
    sx: float | None = None
    sy: float | None = None
    sz: float | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    cbore_diameter: float | None = None
    cbore_depth: float | None = None
    entities: list[dict] | None = None
    tool: str | None = None


class CadAtelierSetOpsBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str
    ops: list[dict] | None = None
    keep: int | None = None


class CadAtelierExportBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    mesh_id: str | None = None


class CadAtelierUndoBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    mesh_id: str | None = None


class CadAtelierConsigneBody(BaseModel):
    """Consigne FR libre → LLM parseur CAD → exécution atelier (pas de fast_path)."""

    message: str
    user_id: str = DEFAULT_USER_ID
    part_id: str | None = None
    face: str | None = None
    name: str | None = None


@app.get("/cad/atelier/backends")
def cad_atelier_backends_http():
    from tools.cad_atelier import cad_atelier_backends

    return cad_atelier_backends()


@app.get("/cad/atelier/parts")
def cad_atelier_list_http():
    from tools.cad_atelier import cad_atelier_list

    return cad_atelier_list()


@app.get("/cad/atelier/part/{part_id}")
def cad_atelier_get_http(part_id: str):
    from tools.cad_atelier import cad_atelier_get

    result = cad_atelier_get(part_id=part_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "introuvable"))
    return result


@app.post("/cad/atelier/new")
def cad_atelier_new_http(body: CadAtelierNewBody):
    from tools.cad_atelier import cad_atelier_new

    return cad_atelier_new(
        body.user_id,
        name=body.name,
        kind=body.kind,
        sx=body.sx,
        sy=body.sy,
        sz=body.sz,
        width=body.width,
        depth=body.depth,
        height=body.height,
        thickness=body.thickness,
        radius=body.radius,
        diameter=body.diameter,
        radius1=body.radius1,
        radius2=body.radius2,
        radius_major=body.radius_major,
        radius_minor=body.radius_minor,
    )


@app.post("/cad/atelier/op")
def cad_atelier_op_http(body: CadAtelierOpBody):
    from tools.cad_atelier import cad_atelier_op

    result = cad_atelier_op(
        body.user_id,
        part_id=body.part_id,
        mesh_id=body.mesh_id,
        op=body.op,
        face=body.face,
        distance=body.distance,
        height=body.height,
        radius=body.radius,
        length=body.length,
        diameter=body.diameter,
        depth=body.depth,
        inset=body.inset,
        sx=body.sx,
        sy=body.sy,
        sz=body.sz,
        x=body.x,
        y=body.y,
        z=body.z,
        cbore_diameter=body.cbore_diameter,
        cbore_depth=body.cbore_depth,
        entities=body.entities,
        tool=body.tool,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec op"))
    return result


@app.post("/cad/atelier/undo")
def cad_atelier_undo_http(body: CadAtelierUndoBody):
    from tools.cad_atelier import cad_atelier_undo

    result = cad_atelier_undo(
        body.user_id,
        part_id=body.part_id,
        mesh_id=body.mesh_id,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec undo"))
    return result


@app.post("/cad/atelier/consigne")
def cad_atelier_consigne_http(body: CadAtelierConsigneBody):
    """Interprétation LLM d'une consigne CAD + exécution (hors fast_path)."""
    from tools.cad_consigne import run_cad_consigne

    result = run_cad_consigne(
        body.message,
        user_id=body.user_id,
        part_id=body.part_id,
        face=body.face,
        name=body.name,
    )
    if not result.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error") or result.get("reply") or "échec consigne",
        )
    return result


@app.post("/cad/atelier/set_ops")
def cad_atelier_set_ops_http(body: CadAtelierSetOpsBody):
    from tools.cad_atelier import cad_atelier_set_ops

    result = cad_atelier_set_ops(
        body.user_id,
        part_id=body.part_id,
        ops=body.ops,
        keep=body.keep,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec set_ops"))
    return result


@app.post("/cad/atelier/export_step")
def cad_atelier_export_step_http(body: CadAtelierExportBody):
    from tools.cad_atelier import cad_atelier_export_step

    result = cad_atelier_export_step(
        body.user_id,
        part_id=body.part_id,
        mesh_id=body.mesh_id,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "échec STEP"))
    return result


@app.get("/cad/atelier/part/{part_id}/step")
def cad_atelier_step_file_http(part_id: str):
    """Sert le fichier STEP d'une pièce atelier."""
    from pathlib import Path

    from tools.cad_atelier import cad_atelier_export_step, _step_path

    step = _step_path(part_id)
    if not step.is_file():
        result = cad_atelier_export_step(part_id=part_id)
        if not result.get("ok"):
            raise HTTPException(status_code=404, detail=result.get("error", "STEP introuvable"))
        step = Path(str(result.get("step_path") or step))
    if not step.is_file():
        raise HTTPException(status_code=404, detail="STEP introuvable")
    return FileResponse(
        path=str(step),
        media_type="application/step",
        filename=step.name,
    )
def tools_set(name: str, body: ToolToggle):
    result = set_enabled(name, body.enabled)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "outil inconnu"))
    return result


class McpServerCreate(BaseModel):
    name: str
    commande: list[str] = Field(default_factory=list)
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    env: dict[str, str] = Field(default_factory=dict)
    timeout: float | None = None


@app.get("/mcp/servers")
def mcp_servers_list():
    return {
        "ok": True,
        "servers": mcp_servers(),
        "défaut_timeout_s": DEFAULT_TIMEOUT,
    }


@app.post("/mcp/servers")
def mcp_server_create(body: McpServerCreate):
    result = mcp_save(
        body.name,
        body.commande,
        body.env,
        body.timeout,
        url=body.url,
        headers=body.headers or None,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "serveur refusé"))
    return result


@app.delete("/mcp/servers/{name}")
def mcp_server_delete(name: str):
    result = mcp_delete(name)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "serveur inconnu"))
    return result


@app.get("/mcp/servers/{name}/tools")
def mcp_server_tools(name: str):
    result = mcp_probe(name)
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=result.get("error", "MCP indisponible"))
    return result


@app.post("/mcp/servers/{name}/index")
def mcp_server_index(name: str, user_id: str = DEFAULT_USER_ID):
    """Probe + cartographie graphe d'outils / triggers lecture."""
    from world.mcp_catalog import index_mcp_server

    result = index_mcp_server(name, user_id=user_id)
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=result.get("error", "index MCP impossible"))
    return result


@app.get("/system")
def system_status():
    result = system_snapshot()
    if not result.get("ok"):
        raise HTTPException(status_code=503, detail=result.get("error", "mesures indisponibles"))
    return result


@app.get("/sessions")
def sessions_list(
    user_id: str = DEFAULT_USER_ID,
    project_id: str | None = None,
    scope: str = "base",
):
    """scope=base → hors projet ; scope=project&project_id=… → chats du projet."""
    if project_id:
        scope = "project"
    return list_conversations(
        user_id=user_id, project_id=project_id, scope=scope
    )


@app.post("/sessions")
def sessions_create(body: SessionCreate):
    return create_conversation(
        user_id=body.user_id,
        title=body.title,
        project_id=body.project_id,
    )


@app.get("/sessions/{session_id}")
def sessions_get(session_id: str):
    return get_conversation(session_id)


@app.patch("/sessions/{session_id}")
def sessions_update(session_id: str, body: SessionUpdate):
    from session.history import update_conversation

    return update_conversation(
        session_id,
        title=body.title,
        project_id=body.project_id,
        clear_project=body.clear_project,
    )


@app.post("/sessions/{session_id}/strip-artifact")
def sessions_strip_artifact(session_id: str, body: SessionStripArtifact):
    """Supprime un fence (mail/code/doc) de l'historique de conversation."""
    from session.history import strip_artifact_from_session

    return strip_artifact_from_session(
        session_id,
        lang=body.lang,
        body=body.body,
        user_id=body.user_id,
        clear_mail_draft=body.clear_mail_draft,
    )


@app.post("/sessions/{session_id}/patch-artifact")
def sessions_patch_artifact(session_id: str, body: SessionPatchArtifact):
    """Remplace le corps d'un fence dans l'historique (édition Workspace)."""
    from session.history import patch_artifact_from_session

    return patch_artifact_from_session(
        session_id,
        lang=body.lang,
        old_body=body.old_body,
        new_body=body.new_body,
        user_id=body.user_id,
    )


@app.delete("/sessions/{session_id}")
def sessions_delete(session_id: str):
    return delete_conversation(session_id)


@app.get("/documents/structured/templates")
def documents_structured_templates():
    from documents.structured import list_structured_templates

    return list_structured_templates()


@app.post("/stt")
async def stt_upload(
    file: UploadFile = File(...),
    user_id: str = Form(default=DEFAULT_USER_ID),
    language: str | None = Form(default=None),
):
    """Speech-to-text : upload audio → Whisper isolé (API HTTP ou CLI).

    Le travail tourne dans ``tools.stt_job`` (subprocess) : un abort natif
    (`free(): corrupted unsorted chunks`) ne tue pas uvicorn.
    """
    import tempfile
    from pathlib import Path

    from tools.speech_stt import whisper_speech

    suffix = Path(file.filename or "audio.webm").suffix or ".webm"
    if suffix.casefold() not in {
        ".wav",
        ".mp3",
        ".m4a",
        ".ogg",
        ".flac",
        ".webm",
        ".mp4",
    }:
        suffix = ".webm"
    raw = await file.read()
    if not raw:
        return {"ok": False, "error": "audio vide"}
    tmp = Path(tempfile.mkdtemp(prefix="sindia-stt-")) / f"clip{suffix}"
    try:
        tmp.write_bytes(raw)
        try:
            return whisper_speech(
                user_id=user_id, path=str(tmp), language=language
            )
        except Exception as exc:
            # Exceptions Python seulement — un SIGABRT worker est déjà capturé
            # comme {ok:False} via le wrapper isolé.
            return {"ok": False, "error": f"stt failed: {exc}"}
    finally:
        try:
            tmp.unlink(missing_ok=True)
            tmp.parent.rmdir()
        except OSError:
            pass


@app.post("/documents/upload")
async def documents_upload(
    file: UploadFile = File(...),
    user_id: str = Form(default=DEFAULT_USER_ID),
    title: str | None = Form(default=None),
    ingest: bool = Form(default=True),
):
    raw = await file.read()
    result = save_document(
        user_id=user_id,
        filename=file.filename or "document.bin",
        data=raw,
        mime_type=file.content_type,
        title=title,
    )
    if result.get("ok") and ingest and result.get("has_text"):
        doc_data = result.get("data", {})
        doc_id = doc_data.get("id")
        read_res = read_document(user_id=user_id, document_id=str(doc_id))
        full_text = (
            (read_res.get("data", {}).get("text_content") or "")
            if read_res.get("ok")
            else ""
        )
        if full_text and not full_text.startswith("[PDF non lisible"):
            safe_name = doc_data.get("filename") or file.filename or "doc"
            ingest_res = ingest_text(
                user_id=user_id,
                texte=full_text,
                source=f"doc:{safe_name}",
                titre=title or doc_data.get("title"),
                tags=["document", title or doc_data.get("title") or safe_name],
            )
            result["ingestion"] = ingest_res
    return result


@app.post("/documents/{document_id}/ingest")
def documents_ingest(document_id: str, user_id: str = DEFAULT_USER_ID):
    doc = read_document(user_id=user_id, document_id=document_id)
    if not doc.get("ok"):
        return doc
    content = doc["data"].get("text_content") or ""
    if not content.strip() or content.startswith("[PDF non lisible"):
        return {"ok": False, "error": "document sans contenu textuel exploitable"}
    source = f"doc:{doc['data'].get('filename') or document_id}"
    return ingest_text(
        user_id=user_id,
        texte=content,
        source=source,
        titre=doc["data"].get("title"),
        tags=["document", doc["data"].get("title", "")],
    )


class MemoryIngestRequest(BaseModel):
    text: str
    source: str = Field(default="doc")
    user_id: str = Field(default=DEFAULT_USER_ID)
    title: str | None = None
    tags: list[str] | None = None
    max_faits: int = Field(default=200)


@app.post("/memory/ingest")
def memory_ingest(req: MemoryIngestRequest):
    return ingest_text(
        user_id=req.user_id,
        texte=req.text,
        source=req.source,
        titre=req.title,
        tags=req.tags,
        max_faits=req.max_faits,
    )


# --- Exploration autonome de code (Niveau 1) ---

class ExplorationStartRequest(BaseModel):
    targets: list[str] | None = None
    sujets: list[str] | None = None
    interval_s: int | None = None


class ExplorationSujetsRequest(BaseModel):
    sujets: list[str] = Field(default_factory=list)


class ExplorationLinksRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)
    start: bool = True


@app.get("/exploration")
def exploration_get_status():
    from exploration import engine as exploration_engine
    return exploration_engine.status()


@app.post("/exploration/start")
def exploration_start_api(req: ExplorationStartRequest | None = None):
    from exploration import engine as exploration_engine
    targets = req.targets if req else None
    sujets = req.sujets if req else None
    interval_s = req.interval_s if req else None
    return exploration_engine.start(
        targets=targets, interval_s=interval_s, sujets=sujets
    )


@app.post("/exploration/sujets")
def exploration_set_sujets(req: ExplorationSujetsRequest):
    """Désigne les sujets d'errance (filtre N1 fichiers + N2 challenges)."""
    from exploration import engine as exploration_engine

    return exploration_engine.set_sujets(req.sujets)


@app.post("/exploration/stop")
def exploration_stop_api():
    from exploration import engine as exploration_engine
    return exploration_engine.stop()


@app.post("/exploration/step")
def exploration_step_api(user_id: str = DEFAULT_USER_ID):
    from exploration import engine as exploration_engine
    return exploration_engine.step(user_id=user_id)


@app.post("/exploration/links")
def exploration_add_links(req: ExplorationLinksRequest):
    """Ajoute des URLs à la file d'errance web."""
    from exploration import engine as exploration_engine

    return exploration_engine.add_web_links(req.urls, start_if_idle=req.start)


@app.post("/exploration/step-web")
def exploration_step_web_api(user_id: str = DEFAULT_USER_ID):
    from exploration import engine as exploration_engine
    return exploration_engine.step_web(user_id=user_id)


@app.post("/exploration/reset")
def exploration_reset_api():
    from exploration import engine as exploration_engine
    return exploration_engine.reset()


# ---------------------------------------------------------------------------
# Niveau 2 — Errance active : challenges de code
# ---------------------------------------------------------------------------

@app.get("/exploration/challenges")
def exploration_challenges_status_api(user_id: str = DEFAULT_USER_ID):
    """Retourne l'état du Niveau 2 (liste challenges + stats snippets)."""
    from exploration import engine as exploration_engine
    return exploration_engine.challenges_status(user_id=user_id)


@app.post("/exploration/challenges/start")
def exploration_challenges_start_api():
    """Démarre la boucle autonome Niveau 2 (kill switch LEVEL2_ENABLED requis)."""
    from exploration import engine as exploration_engine
    return exploration_engine.start_challenges()


@app.post("/exploration/challenges/stop")
def exploration_challenges_stop_api():
    """Met en pause la boucle autonome Niveau 2."""
    from exploration import engine as exploration_engine
    return exploration_engine.stop_challenges()


@app.post("/exploration/challenges/reset")
def exploration_challenges_reset_api():
    """Remet la file de challenges à zéro (conserve les snippets SQL)."""
    from exploration import engine as exploration_engine
    return exploration_engine.reset_challenges()


@app.post("/exploration/challenges/step")
def exploration_challenges_step_api(user_id: str = DEFAULT_USER_ID):
    """Résout un challenge immédiatement : génère → exécute → stocke (isolé)."""
    from exploration import engine as exploration_engine
    return exploration_engine.step_challenge_isolated(user_id=user_id)


@app.get("/exploration/snippets")
def exploration_snippets_list_api(
    user_id: str = DEFAULT_USER_ID,
    sujet: str | None = None,
    verdict: str | None = "passed",
    langage: str | None = None,
    limit: int = 50,
):
    """Liste les snippets persistés (par défaut uniquement les snippets validés)."""
    from exploration.snippet_store import list_snippets
    return list_snippets(
        user_id=user_id, sujet=sujet, verdict=verdict, langage=langage, limit=limit
    )


@app.get("/exploration/compose")
def exploration_compose_status(user_id: str = DEFAULT_USER_ID):
    """État causalité d'assemblage A⊕B⇒C."""
    from exploration import compose_causal

    return compose_causal.status(user_id=user_id)


@app.get("/exploration/compose/recipes")
def exploration_compose_recipes(
    user_id: str = DEFAULT_USER_ID,
    statut: str | None = "accepted",
    limit: int = 30,
):
    """Recettes d'assemblage (acceptées = causalité validée)."""
    from exploration import compose_causal

    return compose_causal.list_recipes(user_id=user_id, statut=statut, limit=limit)


@app.post("/exploration/compose/step")
def exploration_compose_step(user_id: str = DEFAULT_USER_ID):
    """Un essai A⊕B⇒C isolé (LLM + sandbox)."""
    from exploration import compose_causal

    return compose_causal.step_isolated(user_id=user_id)


@app.post("/exploration/challenges/retry/{challenge_id}")
def exploration_challenges_retry_api(challenge_id: str, user_id: str = DEFAULT_USER_ID):
    """Relance manuellement un challenge spécifique (par son UUID builtins)."""
    from exploration.code_challenges import get_all_challenges
    from exploration import engine as exploration_engine

    challenges = {c["id"]: c for c in get_all_challenges()}
    if challenge_id not in challenges:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"Challenge {challenge_id!r} introuvable.")

    # Retire le challenge de la file « done » puis le rejoue explicitement
    state = exploration_engine._load_state()
    done = state.get("done_challenges")
    if isinstance(done, dict):
        done.pop(challenge_id, None)
        state["done_challenges"] = done
        exploration_engine._save_state(state)

    return exploration_engine.step_challenge_isolated(
        user_id=user_id, challenge_id=challenge_id
    )


@app.get("/invoices")
def invoices_list(user_id: str = DEFAULT_USER_ID, client: str | None = None, limit: int = 50):
    from memory.invoices import list_invoices

    return list_invoices(user_id=user_id, client=client, limit=limit)


@app.get("/prestations")
def prestations_list(user_id: str = DEFAULT_USER_ID):
    from tools.prestations import list_prestations

    return list_prestations(user_id=user_id)


@app.get("/invoices/{invoice_number}")
def invoices_get(invoice_number: str, user_id: str = DEFAULT_USER_ID):
    from memory.invoices import get_invoice

    return get_invoice(user_id=user_id, invoice_number=invoice_number)


@app.get("/documents")
def documents_list(user_id: str = DEFAULT_USER_ID):
    return list_documents(user_id=user_id)


@app.get("/documents/{document_id}")
def documents_get(document_id: str, user_id: str = DEFAULT_USER_ID):
    return read_document(user_id=user_id, document_id=document_id)


@app.api_route("/documents/{document_id}/file", methods=["GET", "HEAD"])
def documents_file(document_id: str, user_id: str = DEFAULT_USER_ID):
    resolved = resolve_document_path(user_id=user_id, document_id=document_id)
    if not resolved.get("ok"):
        raise HTTPException(status_code=404, detail=resolved.get("error", "introuvable"))
    mime = resolved["mime_type"] or "application/octet-stream"
    # Forcer PDF pour les .pdf (évite octet-stream → iframe vide)
    name = str(resolved["filename"] or "").casefold()
    if name.endswith(".pdf"):
        mime = "application/pdf"
    return FileResponse(
        path=resolved["path"],
        media_type=mime,
        filename=resolved["filename"],
        content_disposition_type="inline",
        headers={
            "Content-Security-Policy": "frame-ancestors 'self'",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.delete("/documents/{document_id}")
def documents_delete(document_id: str, user_id: str = DEFAULT_USER_ID):
    return delete_document(user_id=user_id, document_id=document_id)


@app.get("/memory/facts")
def memory_facts_list(
    user_id: str = DEFAULT_USER_ID,
    include_expired: bool = False,
    conflit: bool | None = None,
    provenance: str | None = None,
    q: str | None = None,
    sort: str = "recent",
):
    return list_facts(
        user_id=user_id,
        include_expired=include_expired,
        conflit=conflit,
        provenance=provenance,
        q=q,
        sort=sort,
    )


@app.post("/memory/facts")
def memory_facts_create(body: FactCreate):
    return create_memory(
        content=body.content,
        tags=body.tags,
        user_id=body.user_id,
        source=body.source,
        confiance=body.confiance,
        valid_from=body.valid_from,
        valid_until=body.valid_until,
    )


@app.patch("/memory/facts/{fact_id}")
def memory_facts_update(fact_id: str, body: FactUpdate):
    return update_fact(
        user_id=body.user_id,
        fact_id=fact_id,
        content=body.content,
        tags=body.tags,
        valid_until=body.valid_until,
        confiance=body.confiance,
    )


@app.delete("/memory/facts/{fact_id}")
def memory_facts_delete(fact_id: str, user_id: str = DEFAULT_USER_ID):
    return delete_fact_row(user_id=user_id, fact_id=fact_id)


class FactResolve(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    fact_id: str


@app.post("/memory/facts/resolve")
def memory_facts_resolve(body: FactResolve):
    """Tranche un conflit : le fait donné gagne, ses rivaux vivants sont rétractés."""
    return resolve_fact(user_id=body.user_id, fact_id=body.fact_id)


@app.get("/memory/candidates")
def memory_candidates_list(
    user_id: str = DEFAULT_USER_ID,
    statut: str = "pending",
    limit: int = 50,
    offset: int = 0,
):
    """File de validation : relations proposées (pagination limit/offset)."""
    return list_candidates(
        user_id=user_id, statut=statut, limit=limit, offset=offset
    )


@app.post("/memory/candidates/{candidate_id}/accept")
def memory_candidates_accept(candidate_id: str, user_id: str = DEFAULT_USER_ID):
    """Valide une candidate : écrit la relation dans le graphe."""
    return decide_candidate(user_id=user_id, candidate_id=candidate_id, accept=True)


@app.post("/memory/candidates/{candidate_id}/reject")
def memory_candidates_reject(candidate_id: str, user_id: str = DEFAULT_USER_ID):
    """Rejette une candidate : archivée, rien n'est écrit dans le graphe."""
    return decide_candidate(user_id=user_id, candidate_id=candidate_id, accept=False)


# --- Phase 13 : HITL progressif (auto-accept) ---------------------------------


@app.get("/memory/auto-accept")
def memory_auto_accept_status():
    """Kill switch + seuils d'auto-accept."""
    from memory import auto_accept

    return auto_accept.status()


@app.post("/memory/auto-accept/sweep")
def memory_auto_accept_sweep(user_id: str = DEFAULT_USER_ID, limit: int = 50):
    """Balaye les pending éligibles (support / taux / source)."""
    from memory import auto_accept

    return auto_accept.sweep(user_id, limit=limit)


@app.get("/memory/auto-accept/log")
def memory_auto_accept_log(
    user_id: str = DEFAULT_USER_ID,
    kind: str = "relation",
    limit: int = 50,
):
    """Revue a posteriori des acceptations automatiques."""
    from memory import auto_accept

    return auto_accept.list_auto_accepted(user_id, kind=kind, limit=limit)


# --- Phase 10 : consolidation (« sommeil ») ---------------------------------


class ConsolidationStart(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    interval_s: int | None = Field(default=None, ge=30)


@app.get("/memory/consolidation")
def consolidation_status_api():
    return consolidation_engine.status()


@app.post("/memory/consolidation/start")
def consolidation_start_api(body: ConsolidationStart | None = None):
    body = body or ConsolidationStart()
    return consolidation_engine.start(
        user_id=body.user_id, interval_s=body.interval_s
    )


@app.post("/memory/consolidation/stop")
def consolidation_stop_api():
    return consolidation_engine.stop()


@app.post("/memory/consolidation/step")
def consolidation_step_api(user_id: str = DEFAULT_USER_ID):
    return consolidation_engine.step(user_id=user_id)


@app.get("/memory/consolidation/proposals")
def consolidation_proposals_list(
    user_id: str = DEFAULT_USER_ID, statut: str = "pending", limit: int = 50
):
    return consolidation_engine.list_proposals(
        user_id=user_id, statut=statut, limit=limit
    )


@app.post("/memory/consolidation/proposals/{proposal_id}/accept")
def consolidation_proposal_accept(proposal_id: str, user_id: str = DEFAULT_USER_ID):
    return consolidation_engine.decide_proposal(
        user_id=user_id, proposal_id=proposal_id, accept=True
    )


@app.post("/memory/consolidation/proposals/{proposal_id}/reject")
def consolidation_proposal_reject(proposal_id: str, user_id: str = DEFAULT_USER_ID):
    return consolidation_engine.decide_proposal(
        user_id=user_id, proposal_id=proposal_id, accept=False
    )


# --- Purge auto bruit mémoire + graphe --------------------------------------


class MemoryPurgeBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    dry_run: bool = Field(default=True)


@app.get("/memory/graph-schema")
def memory_graph_schema():
    """Schéma métier autorisé pour alimenter le graphe (candidates)."""
    from world.graph_feed import schema_info

    return schema_info()


@app.get("/memory/purge/preview")
def memory_purge_preview(user_id: str = DEFAULT_USER_ID):
    from memory.purge import preview as purge_preview

    return purge_preview(user_id)


@app.post("/memory/purge")
def memory_purge_run(body: MemoryPurgeBody | None = None):
    from memory.purge import run as purge_run

    body = body or MemoryPurgeBody()
    return purge_run(body.user_id, dry_run=body.dry_run)


@app.get("/memory/relations")
def memory_relations_list(user_id: str = DEFAULT_USER_ID):
    return list_relations(user_id=user_id)


@app.get("/memory/derived")
def memory_derived(user_id: str = DEFAULT_USER_ID, cap: int = 100):
    """Graphe dérivé par le moteur : assertions + tout ce qui s'en déduit."""
    return derive_graph(user_id, cap=max(1, min(cap, 500)), new_only=False)


@app.post("/memory/relations/subset")
def memory_subset_create(body: SubsetCreate):
    return add_subset(body.user_id, body.child, body.parent)


@app.delete("/memory/relations/subset")
def memory_subset_delete(child: str, parent: str, user_id: str = DEFAULT_USER_ID):
    return delete_subset(user_id=user_id, child=child, parent=parent)


@app.post("/memory/relations/instance")
def memory_instance_create(body: InstanceCreate):
    return add_instance(
        body.user_id,
        body.element,
        body.set_name,
        media_uri=body.media_uri,
    )


@app.delete("/memory/relations/instance")
def memory_instance_delete(element: str, set_name: str, user_id: str = DEFAULT_USER_ID):
    return delete_instance(user_id=user_id, element=element, set_name=set_name)


@app.post("/memory/relations/set_op")
def memory_set_op_create(body: SetOpCreate):
    return add_set_op(body.user_id, body.result, body.op, body.left, body.right)


@app.delete("/memory/relations/set_op")
def memory_set_op_delete(result: str, user_id: str = DEFAULT_USER_ID):
    return delete_set_op(user_id=user_id, result=result)


@app.post("/memory/relations/decl")
def memory_decl_create(body: DeclCreate):
    return add_relation_decl(body.user_id, body.name, body.domain, body.codomain)


@app.delete("/memory/relations/decl")
def memory_decl_delete(name: str, user_id: str = DEFAULT_USER_ID):
    return delete_decl(user_id=user_id, name=name)


@app.post("/memory/relations/pair")
def memory_pair_create(body: PairCreate):
    return add_pair(body.user_id, body.rel_name, body.left_el, body.right_el)


@app.delete("/memory/relations/pair")
def memory_pair_delete(
    rel_name: str, left_el: str, right_el: str, user_id: str = DEFAULT_USER_ID
):
    return delete_pair(
        user_id=user_id, rel_name=rel_name, left_el=left_el, right_el=right_el
    )


class SymbolRename(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    ancien: str
    nouveau: str


@app.patch("/memory/relations/symbol")
def memory_symbol_rename(body: SymbolRename):
    """Renomme un symbole partout (correction d'orthographe, UI Phase 6)."""
    return rename_symbol(
        user_id=body.user_id, ancien=body.ancien, nouveau=body.nouveau
    )


# ---------------------------------------------------------------- perception

class PerceptionJobCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    capteur: str = "machine"
    intervalle_s: int = Field(default=300, ge=10)
    seuils: dict[str, float] = Field(default_factory=dict)
    active: bool = True


class PerceptionJobBaseRun(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)


@app.get("/perception")
def perception_journal(user_id: str = DEFAULT_USER_ID, limit: int = 50):
    """Journal « activité récente » : mesures, anomalies, jobs."""
    return perception_engine.journal(user_id=user_id, limit=limit)


@app.post("/perception")
def perception_job_upsert(body: PerceptionJobCreate):
    """Crée/met à jour un job capteur (intervalle, seuils déclaratifs, actif)."""
    return perception_engine.upsert_job(
        user_id=body.user_id,
        capteur=body.capteur,
        intervalle_s=body.intervalle_s,
        seuils=body.seuils,
        active=body.active,
    )


@app.post("/perception/run")
def perception_run(body: PerceptionJobBaseRun):
    """Déclenchement manuel : exécute le(s) job(s) immédiatement."""
    return {
        "ok": True,
        "data": perception_engine.tick(),
    }


class PerceptionBootstrap(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    intervalle_s: int = Field(default=120, ge=30)
    include_meteo: bool | None = None


@app.post("/perception/sensors/bootstrap")
def perception_sensors_bootstrap(body: PerceptionBootstrap | None = None):
    """Phase 11 : active les capteurs logiciels (+ mail_inbox / slack)."""
    body = body or PerceptionBootstrap()
    return perception_engine.bootstrap_software_sensors(
        user_id=body.user_id,
        intervalle_s=body.intervalle_s,
        include_meteo=body.include_meteo,
    )


@app.get("/perception/alerts")
def perception_alerts(include_acked: bool = False, limit: int = 30):
    """Alertes channels bureau (mail + Slack) non acquittées par défaut."""
    from perception.channels import list_alerts

    return list_alerts(include_acked=include_acked, limit=limit)


@app.post("/perception/vision/observe")
async def perception_vision_observe(
    file: UploadFile = File(...),
    user_id: str = Form(default=DEFAULT_USER_ID),
    track_id: str | None = Form(default=None),
    confiance: float | None = Form(default=None),
    analyze: bool = Form(default=False),
):
    """MVP-2.0 : upload crop caméra → media_uri + observation (pas de graphe dur)."""
    from perception import vision as vision_mod

    raw = await file.read()
    out = vision_mod.observe(
        user_id,
        raw,
        filename=file.filename or "capture.jpg",
        mime=file.content_type,
        confiance=confiance,
        track_id=track_id or None,
    )
    if out.get("ok") and analyze:
        out["analysis"] = vision_mod.analyze_image(
            user_id,
            obs_id=out.get("obs_id"),
            filename=file.filename or "capture.jpg",
        )
    return out


@app.get("/perception/vision/observations")
def perception_vision_list(user_id: str = DEFAULT_USER_ID, limit: int = 30):
    from perception import vision as vision_mod

    return vision_mod.list_observations(user_id, limit=limit)


@app.post("/perception/vision/analyze")
def perception_vision_analyze(
    user_id: str = DEFAULT_USER_ID,
    obs_id: str | None = None,
    filename: str | None = None,
):
    """MVP-2.1 : labels → candidates / asserts."""
    from perception import vision as vision_mod

    return vision_mod.analyze_image(user_id, obs_id=obs_id, filename=filename)


class VisionTrackBody(BaseModel):
    user_id: str = DEFAULT_USER_ID
    track_id: str
    label: str | None = None
    box: list[float] | None = None
    score: float | None = None
    objet_id: str | None = None
    gone: bool = False


@app.post("/perception/vision/track")
def perception_vision_track(body: VisionTrackBody):
    """MVP-2.2 : upsert track_id ↔ objet_N."""
    from perception import vision as vision_mod

    return vision_mod.upsert_track(
        body.user_id,
        body.track_id,
        label=body.label,
        box=body.box,
        score=body.score,
        objet_id=body.objet_id,
        gone=body.gone,
    )


@app.get("/perception/vision/tracks")
def perception_vision_tracks(user_id: str = DEFAULT_USER_ID, active_only: bool = True):
    from perception import vision as vision_mod

    return vision_mod.list_tracks(user_id, active_only=active_only)


@app.get("/perception/vision/priors")
def perception_vision_priors(
    user_id: str = DEFAULT_USER_ID,
    contexte: str = "bureau",
    limit: int = 24,
):
    """MVP-2.3 : candidats de scène pour borner la vision device."""
    from perception import vision as vision_mod

    return vision_mod.scene_priors(user_id, contexte=contexte, limit=limit)


@app.get("/perception/vision/scene")
def perception_vision_scene(user_id: str = DEFAULT_USER_ID, query: str = ""):
    """MVP-2.4 : inventaire scène depuis graphe/tracks (pas de VLM)."""
    from perception import vision as vision_mod

    return vision_mod.scene_inventory(user_id, query=query or None)


@app.get("/perception/vision/track/{track_id}/reanalyze")
def perception_vision_track_reanalyze(
    track_id: str,
    user_id: str = DEFAULT_USER_ID,
):
    """MVP-2.2/2.4 : le device doit-il reclasser ce track ?"""
    from perception import vision as vision_mod

    return vision_mod.track_needs_reanalyze(user_id, track_id)


@app.get("/world/decision")
def world_decision_rank(user_id: str = DEFAULT_USER_ID, limit: int = 5):
    """Couche E[U] : classement des coups légaux (HITL)."""
    from world.decision import rank_moves

    return rank_moves(user_id, limit=limit)


@app.post("/world/decision/propose")
def world_decision_propose(user_id: str = DEFAULT_USER_ID, create_plan: bool = True):
    from world.decision import propose_top_action

    return propose_top_action(user_id, create_plan=create_plan)


@app.get("/media/{path:path}")
def media_file(path: str):
    """Sert les fichiers sous MEDIA_PATH (vision/…, invoices/…, documents/…)."""
    from perception.vision import MEDIA_ROOT

    root = MEDIA_ROOT.resolve()
    target = (root / path).resolve()
    if not str(target).startswith(str(root)) or not target.is_file():
        raise HTTPException(status_code=404, detail="media introuvable")
    media_type = None
    if target.suffix.lower() == ".pdf":
        media_type = "application/pdf"
    return FileResponse(target, media_type=media_type)


@app.post("/perception/alerts/{alert_id}/ack")
def perception_alert_ack(alert_id: str):
    from perception.channels import ack_alert

    return ack_alert(alert_id)


@app.post("/perception/alerts/ack-all")
def perception_alerts_ack_all():
    from perception.channels import ack_all

    return ack_all()


@app.delete("/perception/{job_id}")
def perception_job_delete(job_id: str, user_id: str = DEFAULT_USER_ID):
    return perception_engine.delete_job(user_id=user_id, job_id=job_id)


# ----------------------------------------------------------------- causalité

from causality import engine as causality_engine  # noqa: E402
from causality import learn as causality_learn  # noqa: E402


class CausalRuleCreate(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    metrique: str
    seuil: float
    action_kind: str  # evenement | tool | predire
    op: str = ">"
    declencheur: str = "anomalie"
    periodes: int = Field(default=1, ge=1)
    evenement: str | None = None
    tool_name: str | None = None
    args_json: dict = Field(default_factory=dict)
    prediction: str | None = None
    delai_s: int = Field(default=0, ge=0)
    verification: dict = Field(default_factory=dict)
    anti_spam_s: int = Field(default=300, ge=0)
    active: bool = True


class ActionDecision(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    approuve: bool = False


class ToolApproval(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    tool_name: str
    approuve: bool = True


# --- Phase 12 : simulateur « et si… » --------------------------------------


class WorldSimulateBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    text: str | None = None
    hypothesis: dict | None = None
    horizon_s: int | None = Field(default=None, ge=0)


@app.post("/world/simulate")
def world_simulate_api(body: WorldSimulateBody):
    """Projette les conséquences d'une hypothèse — aucune écriture mémoire."""
    from world.simulate import format_simulation_reply, simulate

    res = simulate(
        user_id=body.user_id,
        hypothesis=body.hypothesis,
        text=body.text,
        horizon_s=body.horizon_s,
    )
    out = dict(res)
    out["reply"] = format_simulation_reply(res)
    return out


class WorldSimulateDigitalBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    overrides: dict[str, float] | None = None
    text: str | None = None
    horizon_s: int | None = Field(default=None, ge=0)
    run_causal: bool = True


@app.post("/world/simulate/digital")
def world_simulate_digital_api(body: WorldSimulateDigitalBody):
    """P4 — contrefactuel multi-slots sur DigitalState (zéro WRITE)."""
    from world.simulate import simulate_digital

    return simulate_digital(
        body.user_id,
        overrides=body.overrides,
        text=body.text,
        horizon_s=body.horizon_s,
        run_causal=body.run_causal,
    )


@app.post("/world/predict")
def world_predict_api(user_id: str = DEFAULT_USER_ID, horizon_s: int = 300):
    """P6 — prédire s_t+Δ (opt-in WORLD_PREDICT_ACTIVE)."""
    from world.predict import predict_state

    return predict_state(user_id=user_id, horizon_s=horizon_s)


@app.post("/world/predict/calibrate")
def world_predict_calibrate_api(user_id: str = DEFAULT_USER_ID):
    """P6 — calibre la confiance vs état observé actuel."""
    from world.predict import calibrate_against
    from world.state import get_world_state

    st = get_world_state(user_id)
    observed = st.get("state")
    if not observed:
        return {"ok": False, "error": "pas de DigitalState observé"}
    return calibrate_against(observed)


@app.get("/world/state")
def world_state_api(user_id: str = DEFAULT_USER_ID):
    """État monde : legacy (facettes) + DigitalState v1 (`state` slots) si flag ON."""
    from world.state import get_world_state

    return get_world_state(user_id)


@app.get("/world/state/continuous")
def world_state_continuous_api(user_id: str = DEFAULT_USER_ID):
    """P1 — dernier s_t projeté post-tick (cache processus), ou null."""
    from world.continuous import get_cached_state, continuous_enabled

    cached = get_cached_state(user_id)
    return {
        "ok": True,
        "enabled": continuous_enabled(),
        "state": cached,
    }


@app.get("/world/state/snapshots")
def world_state_snapshots_api(user_id: str = DEFAULT_USER_ID, limit: int = 20):
    """P1 — snapshots d'audit DigitalState (si table + flag)."""
    from world.continuous import list_snapshots

    return list_snapshots(user_id, limit=limit)


class WorldOpBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    kind: str = "set"
    slot_id: str
    value: float | None = None
    delta: float | None = None
    reason: str = ""


@app.get("/world/ops")
def world_ops_list(user_id: str = DEFAULT_USER_ID):
    """P2 — opérateurs d'état HITL en attente."""
    from world.ops import list_pending_ops

    return list_pending_ops(user_id)


@app.post("/world/ops")
def world_ops_propose(body: WorldOpBody):
    """P2 — propose un opérateur sur s_t (pending HITL)."""
    from world.ops import propose_op

    return propose_op(
        body.user_id,
        kind=body.kind,
        slot_id=body.slot_id,
        value=body.value,
        delta=body.delta,
        reason=body.reason,
    )


@app.post("/world/ops/{op_id}/accept")
def world_ops_accept(op_id: str, user_id: str = DEFAULT_USER_ID):
    from world.ops import decide_op

    return decide_op(user_id, op_id, accept=True)


@app.post("/world/ops/{op_id}/reject")
def world_ops_reject(op_id: str, user_id: str = DEFAULT_USER_ID):
    from world.ops import decide_op

    return decide_op(user_id, op_id, accept=False)


class MondeAtomBody(BaseModel):
    domain: str = "symbolic"
    pred: str
    args: list[str] = Field(default_factory=list)
    value: str | None = None
    cmp: str | None = None
    high: str | None = None


class MondeProposalBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    name: str
    preconditions: list[MondeAtomBody] = Field(default_factory=list)
    add: list[MondeAtomBody] = Field(default_factory=list)
    delete: list[MondeAtomBody] = Field(default_factory=list)
    graph: dict | None = None
    digital: dict | None = None
    physical: list[dict] | None = None


def _graph_from_body(raw: dict | None) -> dict | None:
    if raw is None:
        return None

    def rows(key: str) -> set[tuple]:
        return {tuple(item) for item in (raw.get(key) or [])}

    return {
        "subsets": rows("subsets"),
        "instances": rows("instances"),
        "set_ops": rows("set_ops"),
        "decls": rows("decls"),
        "pairs": rows("pairs"),
        "rules": rows("rules"),
        "negatives": rows("negatives"),
    }


@app.get("/world/monde/proposals")
def monde_proposals_list(user_id: str = DEFAULT_USER_ID):
    """Actions imaginées en attente d'un humain."""
    from world.monde_hitl import list_proposals

    return list_proposals(user_id)


@app.post("/world/monde/proposals")
def monde_proposals_submit(body: MondeProposalBody):
    """Imagine une action et, si elle est possible, la met en file HITL."""
    from world.monde import Action, assemble
    from world.monde_hitl import atom_from_dict, submit_action

    def atoms(items: list[MondeAtomBody]):
        return tuple(atom_from_dict(a.model_dump()) for a in items)

    action = Action(
        body.name,
        preconditions=atoms(body.preconditions),
        add=atoms(body.add),
        delete=atoms(body.delete),
    )
    if body.graph is None and body.digital is None and body.physical is None:
        from world.monde import assemble_live

        monde = assemble_live(body.user_id)
    else:
        monde = assemble(
            graph=_graph_from_body(body.graph),
            digital=body.digital,
            physical=body.physical,
        )
    return submit_action(body.user_id, action, monde)


@app.post("/world/monde/proposals/{proposal_id}/accept")
def monde_proposals_accept(proposal_id: str, user_id: str = DEFAULT_USER_ID):
    from world.monde_hitl import decide_proposal

    return decide_proposal(user_id, proposal_id, accept=True)


@app.post("/world/monde/proposals/{proposal_id}/reject")
def monde_proposals_reject(proposal_id: str, user_id: str = DEFAULT_USER_ID):
    from world.monde_hitl import decide_proposal

    return decide_proposal(user_id, proposal_id, accept=False)


@app.post("/world/physical/sensors")
def world_physical_sensors(body: dict, user_id: str = DEFAULT_USER_ID):
    """Lot IMU / baromètre / GPS (app SINDIA ou Sensor Logger) → faits physiques.

    Les échantillons bruts ne sont pas gardés : seuls les faits résumés
    (confiance, source, observed_at, expires_at) restent en mémoire courte.
    """
    from world.physical_sensors import ingest

    uid = str(body.get("user_id") or user_id) if isinstance(body, dict) else user_id
    try:
        out = ingest(uid, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "lot vide")
    return out


@app.get("/world/physical/facts")
def world_physical_facts(user_id: str = DEFAULT_USER_ID):
    """Faits physiques encore valides + contradictions récentes entre capteurs."""
    from world.monde import project_physical
    from world.physical_sensors import live_facts, recent_contradictions

    facts = live_facts(user_id)
    return {
        "ok": True,
        "facts": facts,
        "atoms": [
            {"domain": a.domain, "pred": a.pred, "args": list(a.args), "value": a.value}
            for a in project_physical(facts)
        ],
        "contradictions": recent_contradictions(user_id),
    }


class WorldPlanBody(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    goal: str


@app.get("/world/plans")
def world_plans_list(user_id: str = DEFAULT_USER_ID, statut: str = "pending"):
    from world.plan import list_plans

    return list_plans(user_id, statut=statut)


@app.post("/world/plans")
def world_plans_create(body: WorldPlanBody):
    from world.plan import format_plan_reply, propose_plan

    res = propose_plan(body.user_id, body.goal)
    out = dict(res)
    out["reply"] = format_plan_reply(res)
    return out


@app.post("/world/plans/{plan_id}/accept")
def world_plans_accept(plan_id: str, user_id: str = DEFAULT_USER_ID):
    from world.plan import decide_plan

    return decide_plan(user_id, plan_id, accept=True)


@app.post("/world/plans/{plan_id}/reject")
def world_plans_reject(plan_id: str, user_id: str = DEFAULT_USER_ID):
    from world.plan import decide_plan

    return decide_plan(user_id, plan_id, accept=False)


@app.post("/documents/structured/{plan_id}/approve")
def documents_structured_approve(plan_id: str, user_id: str = DEFAULT_USER_ID):
    """HITL : exécute create_structured_document avec le XML stocké dans le plan."""
    from documents.structured import approve_structured_document

    return approve_structured_document(user_id=user_id, plan_id=plan_id)


@app.get("/causality")
def causality_journal(user_id: str = DEFAULT_USER_ID):
    """Journal causal : règles (confiance), prédictions, file d'actions."""
    return causality_engine.journal(user_id=user_id)


@app.get("/causality/actions")
def causality_actions(user_id: str = DEFAULT_USER_ID):
    return causality_engine.actions_en_attente(user_id=user_id)


@app.get("/causality/candidates")
def causality_candidates(statut: str = "pending", user_id: str = DEFAULT_USER_ID):
    """Candidates causales apprises des mesures (Phase 7, file de validation)."""
    return causality_learn.list_candidates(user_id=user_id, statut=statut)


class CandidateDecision(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)


@app.post("/causality/candidates/{candidate_id}/accept")
def causality_candidate_accept(candidate_id: str, body: CandidateDecision):
    """Accept → règle causale écrite (confiance initiale 0.30)."""
    return causality_learn.decide_candidate(
        user_id=body.user_id, candidate_id=candidate_id, accept=True,
    )


@app.post("/causality/candidates/{candidate_id}/reject")
def causality_candidate_reject(candidate_id: str, body: CandidateDecision):
    """Reject → la paire (antécédent, conséquent) n'est plus jamais proposée."""
    return causality_learn.decide_candidate(
        user_id=body.user_id, candidate_id=candidate_id, accept=False,
    )


@app.post("/causality")
def causality_rule_create(body: CausalRuleCreate):
    """Crée une règle causale (si métrique op seuil → action)."""
    return causality_engine.upsert_regle(
        user_id=body.user_id,
        metrique=body.metrique,
        seuil=body.seuil,
        action_kind=body.action_kind,
        op=body.op,
        declencheur=body.declencheur,
        periodes=body.periodes,
        evenement=body.evenement,
        tool_name=body.tool_name,
        args_json=body.args_json,
        prediction=body.prediction,
        delai_s=body.delai_s or None,
        verification=body.verification or None,
        anti_spam_s=body.anti_spam_s,
        active=body.active,
    )


class CausalManualSeed(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)


@app.get("/causality/manual")
def causality_manual_catalog():
    """Catalogue Phase 5 — règles manuelles (RAM / mails / agenda)."""
    from causality.manual_rules import list_manual_catalog

    return list_manual_catalog()


@app.post("/causality/manual/seed")
def causality_manual_seed(body: CausalManualSeed | None = None):
    """Installe (idempotent) les règles causales manuelles."""
    from causality.manual_rules import seed_manual_rules

    body = body or CausalManualSeed()
    return seed_manual_rules(user_id=body.user_id)


@app.delete("/causality/{regle_id}")
def causality_rule_delete(regle_id: str, user_id: str = DEFAULT_USER_ID):
    return causality_engine.supprimer_regle(user_id=user_id, regle_id=regle_id)


@app.post("/causality/actions/{action_id}/confirm")
def causality_action_confirm(action_id: str, body: ActionDecision):
    return causality_engine.decider_action(
        user_id=body.user_id, action_id=action_id, approuve=True,
    )


@app.post("/causality/actions/{action_id}/reject")
def causality_action_reject(action_id: str, body: ActionDecision):
    return causality_engine.decider_action(
        user_id=body.user_id, action_id=action_id, approuve=False,
    )


@app.post("/causality/approvals")
def causality_approval(body: ToolApproval):
    return causality_engine.upsert_approbation(
        user_id=body.user_id, tool_name=body.tool_name, approuve=body.approuve,
    )
