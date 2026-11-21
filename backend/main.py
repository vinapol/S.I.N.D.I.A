"""Orchestrateur SINDIA — Input → Déterminisme → Mémoire (+ session + documents)."""

from __future__ import annotations

import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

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
from memory.manage import delete_fact_row, list_facts, update_fact
from memory.relations_manage import (
    delete_decl,
    delete_instance,
    delete_pair,
    delete_set_op,
    delete_subset,
    list_relations,
)
from session.history import (
    append_turn,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_history,
    list_conversations,
)
from session import store as session_store
from tools.inference_tools import derive_graph
from voice.tts import OUTPUT_DIR as TTS_OUTPUT_DIR, resolve_audio_path, speak
from tools.registry import set_enabled, tool_catalog
from tools.mcp_client import DEFAULT_TIMEOUT, mcp_delete, mcp_probe, mcp_save, mcp_servers
from tools.sysmon import system_snapshot

app = FastAPI(
    title="SINDIA",
    description=(
        "Symbolique Inference Network Deterministic Intelligence Assistant — "
        "input → déterminisme → tools → mémoire"
    ),
    version="0.0.1",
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


class ChatRequest(BaseModel):
    message: str
    user_id: str = Field(default="moise")
    session_id: str = Field(default="default")
    voice: bool = Field(default=False, description="Synthétiser la réponse (Pocket TTS)")


class TTSRequest(BaseModel):
    text: str
    voice: str | None = None


class SessionCreate(BaseModel):
    user_id: str = Field(default="moise")
    title: str | None = None


class FactCreate(BaseModel):
    user_id: str = Field(default="moise")
    content: str
    tags: list[str] = Field(default_factory=list)
    source: str = Field(default="user", description="user|doc|web|mcp|capteur|inference")
    confiance: float = Field(default=1.0, ge=0.0, le=1.0)
    valid_from: datetime | None = None
    valid_until: datetime | None = None


class FactUpdate(BaseModel):
    user_id: str = Field(default="moise")
    content: str
    tags: list[str] | None = None
    valid_until: datetime | None = None
    confiance: float | None = Field(default=None, ge=0.0, le=1.0)


class SubsetCreate(BaseModel):
    user_id: str = Field(default="moise")
    child: str
    parent: str


class InstanceCreate(BaseModel):
    user_id: str = Field(default="moise")
    element: str
    set_name: str


class SetOpCreate(BaseModel):
    user_id: str = Field(default="moise")
    result: str
    op: str
    left: str
    right: str


class DeclCreate(BaseModel):
    user_id: str = Field(default="moise")
    name: str
    domain: str
    codomain: str


class PairCreate(BaseModel):
    user_id: str = Field(default="moise")
    rel_name: str
    left_el: str
    right_el: str


class ToolToggle(BaseModel):
    enabled: bool


@app.get("/health")
def health():
    return {
        "status": "ok",
        "project": "sindia",
        "layers": [
            "input",
            "determinism",
            "tools",
            "memory",
            "documents",
            "presence",
            "session",
        ],
    }


@app.post("/chat")
def chat(body: ChatRequest):
    session_store.ensure(body.session_id, user_id=body.user_id)
    history = get_history(body.session_id)

    parsed = parse(body.message, user_id=body.user_id)
    if not parsed.get("ok"):
        return {"ok": False, "stage": "input", **parsed}

    result = dispatch(
        parsed["intent"],
        parsed["payload"],
        body.message,
        history=history,
    )

    reply = result.get("reply") or result.get("message") or ""
    append_turn(
        body.session_id,
        "user",
        body.message,
        intent=parsed["intent"],
        user_id=body.user_id,
    )
    if reply:
        append_turn(
            body.session_id,
            "assistant",
            str(reply),
            intent=parsed["intent"],
            user_id=body.user_id,
        )

    # Voix : uniquement si demandé, phrase valide, jamais le JSON brut
    audio_url = None
    if body.voice and reply and result.get("ok"):
        spoken = speak(str(reply))
        if spoken.get("ok"):
            audio_url = spoken.get("audio_url")

    return {
        "ok": result.get("ok", False),
        "intent": parsed["intent"],
        "payload": parsed["payload"],
        "session_id": body.session_id,
        "audio_url": audio_url,
        "result": result,
    }


@app.post("/tts")
def tts(body: TTSRequest):
    return speak(body.text, voice=body.voice)


@app.get("/tts/audio/{filename}")
def tts_audio(filename: str):
    path = resolve_audio_path(filename)
    if path is None:
        raise HTTPException(status_code=404, detail="audio introuvable")
    return FileResponse(
        path=TTS_OUTPUT_DIR / filename,
        media_type="audio/wav",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@app.get("/tools")
def tools_list():
    return {"ok": True, "tools": tool_catalog()}


@app.patch("/tools/{name}")
def tools_set(name: str, body: ToolToggle):
    result = set_enabled(name, body.enabled)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "outil inconnu"))
    return result


class McpServerCreate(BaseModel):
    name: str
    commande: list[str] = Field(default_factory=list)
    url: str | None = None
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
    result = mcp_save(body.name, body.commande, body.env, body.timeout, url=body.url)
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


@app.get("/system")
def system_status():
    result = system_snapshot()
    if not result.get("ok"):
        raise HTTPException(status_code=503, detail=result.get("error", "mesures indisponibles"))
    return result


@app.get("/sessions")
def sessions_list(user_id: str = "moise"):
    return list_conversations(user_id=user_id)


@app.post("/sessions")
def sessions_create(body: SessionCreate):
    return create_conversation(user_id=body.user_id, title=body.title)


@app.get("/sessions/{session_id}")
def sessions_get(session_id: str):
    return get_conversation(session_id)


@app.delete("/sessions/{session_id}")
def sessions_delete(session_id: str):
    return delete_conversation(session_id)


@app.post("/documents/upload")
async def documents_upload(
    file: UploadFile = File(...),
    user_id: str = Form(default="moise"),
    title: str | None = Form(default=None),
):
    raw = await file.read()
    result = save_document(
        user_id=user_id,
        filename=file.filename or "document.bin",
        data=raw,
        mime_type=file.content_type,
        title=title,
    )
    return result


@app.get("/documents")
def documents_list(user_id: str = "moise"):
    return list_documents(user_id=user_id)


@app.get("/documents/{document_id}")
def documents_get(document_id: str, user_id: str = "moise"):
    return read_document(user_id=user_id, document_id=document_id)


@app.get("/documents/{document_id}/file")
def documents_file(document_id: str, user_id: str = "moise"):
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
        headers={"Content-Security-Policy": "frame-ancestors 'self'"},
    )


@app.delete("/documents/{document_id}")
def documents_delete(document_id: str, user_id: str = "moise"):
    return delete_document(user_id=user_id, document_id=document_id)


@app.get("/memory/facts")
def memory_facts_list(user_id: str = "moise", include_expired: bool = False):
    return list_facts(user_id=user_id, include_expired=include_expired)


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
def memory_facts_delete(fact_id: str, user_id: str = "moise"):
    return delete_fact_row(user_id=user_id, fact_id=fact_id)


@app.get("/memory/relations")
def memory_relations_list(user_id: str = "moise"):
    return list_relations(user_id=user_id)


@app.get("/memory/derived")
def memory_derived(user_id: str = "moise", cap: int = 100):
    """Graphe dérivé par le moteur : assertions + tout ce qui s'en déduit."""
    return derive_graph(user_id, cap=max(1, min(cap, 500)), new_only=False)


@app.post("/memory/relations/subset")
def memory_subset_create(body: SubsetCreate):
    return add_subset(body.user_id, body.child, body.parent)


@app.delete("/memory/relations/subset")
def memory_subset_delete(child: str, parent: str, user_id: str = "moise"):
    return delete_subset(user_id=user_id, child=child, parent=parent)


@app.post("/memory/relations/instance")
def memory_instance_create(body: InstanceCreate):
    return add_instance(body.user_id, body.element, body.set_name)


@app.delete("/memory/relations/instance")
def memory_instance_delete(element: str, set_name: str, user_id: str = "moise"):
    return delete_instance(user_id=user_id, element=element, set_name=set_name)


@app.post("/memory/relations/set_op")
def memory_set_op_create(body: SetOpCreate):
    return add_set_op(body.user_id, body.result, body.op, body.left, body.right)


@app.delete("/memory/relations/set_op")
def memory_set_op_delete(result: str, user_id: str = "moise"):
    return delete_set_op(user_id=user_id, result=result)


@app.post("/memory/relations/decl")
def memory_decl_create(body: DeclCreate):
    return add_relation_decl(body.user_id, body.name, body.domain, body.codomain)


@app.delete("/memory/relations/decl")
def memory_decl_delete(name: str, user_id: str = "moise"):
    return delete_decl(user_id=user_id, name=name)


@app.post("/memory/relations/pair")
def memory_pair_create(body: PairCreate):
    return add_pair(body.user_id, body.rel_name, body.left_el, body.right_el)


@app.delete("/memory/relations/pair")
def memory_pair_delete(
    rel_name: str, left_el: str, right_el: str, user_id: str = "moise"
):
    return delete_pair(
        user_id=user_id, rel_name=rel_name, left_el=left_el, right_el=right_el
    )
