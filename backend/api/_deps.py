"""Dépendances partagées (imports historiques)."""
from __future__ import annotations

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


# Réexports utiles pour handlers
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from datetime import datetime
from contextlib import asynccontextmanager
from core.identity import DEFAULT_USER_ID
from perception import engine as perception_engine
from perception import scheduler as perception_scheduler
from exploration import scheduler as exploration_scheduler
from memory import consolidation as consolidation_engine
from memory import consolidation_scheduler
from voice.tts import OUTPUT_DIR as TTS_OUTPUT_DIR, resolve_audio_path, speak
from tools.registry import set_enabled, tool_catalog
from tools.mcp_client import DEFAULT_TIMEOUT, mcp_delete, mcp_probe, mcp_save, mcp_servers
from tools.sysmon import system_snapshot
from api.schemas import *  # noqa: F403
