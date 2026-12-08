"""Création de l'application FastAPI SINDIA."""
from __future__ import annotations

from fastapi import FastAPI

from app.cors import install_cors
from app.errors import unhandled_exception
from app.lifespan import lifespan
from auth.middleware import AuthMiddleware


def create_app() -> FastAPI:
    # Garde sécurité (identifiants d'exemple / bind hors loopback) — avant routes.
    from app.startup_guard import check_startup_security
    from auth.config import ENABLE_API_DOCS

    check_startup_security()

    app = FastAPI(
        title="SINDIA",
        description=(
            "Symbolique Inference Network Deterministic Intelligence Assistant — "
            "input → déterminisme → tools → mémoire"
        ),
        version="0.0.1",
        lifespan=lifespan,
        docs_url="/docs" if ENABLE_API_DOCS else None,
        redoc_url="/redoc" if ENABLE_API_DOCS else None,
        openapi_url="/openapi.json" if ENABLE_API_DOCS else None,
    )
    install_cors(app)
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
    from api.routers.ide import router as ide_router
    app.include_router(ide_router)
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
    from api.routers.self_improve import router as self_improve_router
    app.include_router(self_improve_router)
    from api.routers.lexicons import router as lexicons_router
    app.include_router(lexicons_router)
    from api.routers.system import router as system_router
    app.include_router(system_router)
    from api.routers.tools import router as tools_router
    app.include_router(tools_router)
    from api.routers.workflows import router as workflows_router
    app.include_router(workflows_router)
    from api.routers.world import router as world_router
    app.include_router(world_router)

    return app
