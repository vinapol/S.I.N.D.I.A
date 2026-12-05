"""Création de l'application FastAPI SINDIA."""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.errors import unhandled_exception
from app.lifespan import lifespan
from auth.middleware import AuthMiddleware

_CORS_DEFAULT = [
    "http://127.0.0.1:5175",
    "http://localhost:5175",
    "http://127.0.0.1:5176",
    "http://localhost:5176",
]
_cors_env = [o.strip() for o in os.getenv("BACKEND_CORS_ORIGINS", "").split(",") if o.strip()]
_CORS_LAN_RE = r"^http://(10\.|172\.(1[6-9]|2\d|3[01])\.|192\.168\.)[0-9.]+(:\d+)?$"


def create_app() -> FastAPI:
    # Garde sécurité (identifiants d'exemple / bind hors loopback) — avant routes.
    from app.startup_guard import check_startup_security

    check_startup_security()

    app = FastAPI(
        title="SINDIA",
        description=(
            "Symbolique Inference Network Deterministic Intelligence Assistant — "
            "input → déterminisme → tools → mémoire"
        ),
        version="0.0.1",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_CORS_DEFAULT + _cors_env,
        allow_origin_regex=_CORS_LAN_RE,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(AuthMiddleware)
    app.add_exception_handler(Exception, unhandled_exception)

    from api.routers.assist import router as assist_router
    app.include_router(assist_router)
    from api.routers.auth import router as auth_router
    app.include_router(auth_router)
    from api.routers.billing import router as billing_router
    app.include_router(billing_router)
    from api.routers.cad import router as cad_router
    app.include_router(cad_router)
    from api.routers.causality import router as causality_router
    app.include_router(causality_router)
    from api.routers.chat import router as chat_router
    app.include_router(chat_router)
    from api.routers.code import router as code_router
    app.include_router(code_router)
    from api.routers.documents import router as documents_router
    app.include_router(documents_router)
    from api.routers.exploration import router as exploration_router
    app.include_router(exploration_router)
    from api.routers.health import router as health_router
    app.include_router(health_router)
    from api.routers.llm import router as llm_router
    app.include_router(llm_router)
    from api.routers.mcp import router as mcp_router
    app.include_router(mcp_router)
    from api.routers.media_io import router as media_io_router
    app.include_router(media_io_router)
    from api.routers.memory import router as memory_router
    app.include_router(memory_router)
    from api.routers.perception import router as perception_router
    app.include_router(perception_router)
    from api.routers.sessions import router as sessions_router
    app.include_router(sessions_router)
    from api.routers.system import router as system_router
    app.include_router(system_router)
    from api.routers.tools import router as tools_router
    app.include_router(tools_router)
    from api.routers.workflows import router as workflows_router
    app.include_router(workflows_router)
    from api.routers.world import router as world_router
    app.include_router(world_router)

    return app
