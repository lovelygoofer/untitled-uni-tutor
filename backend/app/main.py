"""FastAPI application entry point.

Run from the ``backend`` folder with:  python -m app
(or, for development, ``uvicorn app.main:app --reload``; both listen on 127.0.0.1).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.api.router import api_router
from app.core.config import APP_NAME, APP_VERSION, Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.security import LocalApiGuard
from app.services.files.startup import (
    collect_garbage_at_startup,
    sweep_parse_workspaces_at_startup,
)
from app.services.imports.worker import mark_interrupted_at_startup


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Recover from interrupted file writes/deletes before serving (FileStore GC).
        await run_in_threadpool(collect_garbage_at_startup, settings)
        await run_in_threadpool(sweep_parse_workspaces_at_startup, settings)
        await run_in_threadpool(mark_interrupted_at_startup, settings)
        yield

    app = FastAPI(
        lifespan=lifespan,
        title=APP_NAME,
        version=APP_VERSION,
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-Requested-With", "X-File-Type", "Accept"],
    )
    # Outermost: reject foreign Host headers and unprotected unsafe requests first (U5).
    app.add_middleware(LocalApiGuard, port=settings.port, allowed_origins=settings.cors_origin_list)
    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
