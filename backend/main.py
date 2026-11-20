"""Orchestrateur SINDIA — Input → Déterminisme → Mémoire (+ session + documents)."""

from __future__ import annotations

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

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

app = FastAPI(
    title="SINDIA",
    description=(
        "Symbolique Inference Network Deterministic Intelligence Assistant — "
        "input → déterminisme → tools → mémoire"
    ),
    version="0.0.1",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5175",
        "http://localhost:5175",
        "http://127.0.0.1:5176",
        "http://localhost:5176",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    user_id: str = Field(default="moise")
    session_id: str = Field(default="default")


class SessionCreate(BaseModel):
    user_id: str = Field(default="moise")
    title: str | None = None


class FactCreate(BaseModel):
    user_id: str = Field(default="moise")
    content: str
    tags: list[str] = Field(default_factory=list)


class FactUpdate(BaseModel):
    user_id: str = Field(default="moise")
    content: str
    tags: list[str] | None = None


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

    return {
        "ok": result.get("ok", False),
        "intent": parsed["intent"],
        "payload": parsed["payload"],
        "session_id": body.session_id,
        "result": result,
    }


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
def memory_facts_list(user_id: str = "moise"):
    return list_facts(user_id=user_id)


@app.post("/memory/facts")
def memory_facts_create(body: FactCreate):
    return create_memory(
        content=body.content,
        tags=body.tags,
        user_id=body.user_id,
    )


@app.patch("/memory/facts/{fact_id}")
def memory_facts_update(fact_id: str, body: FactUpdate):
    return update_fact(
        user_id=body.user_id,
        fact_id=fact_id,
        content=body.content,
        tags=body.tags,
    )


@app.delete("/memory/facts/{fact_id}")
def memory_facts_delete(fact_id: str, user_id: str = "moise"):
    return delete_fact_row(user_id=user_id, fact_id=fact_id)


@app.get("/memory/relations")
def memory_relations_list(user_id: str = "moise"):
    return list_relations(user_id=user_id)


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
