"""FastAPI application entry point.

Run from the ``backend`` folder with:  python -m app.serve --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.api.frontend import build_frontend_router
from app.api.landing import router as landing_router
from app.api.router import api_router
from app.core.config import APP_NAME, APP_VERSION, Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.local_security import LocalSecurityMiddleware
from app.db.session import create_db_engine, get_db, session_dependency
from app.services.files.startup import (
    collect_garbage_at_startup,
    sweep_parse_workspaces_at_startup,
)
from app.services.imports.worker import get_import_service, mark_interrupted_at_startup
from app.services.net.safe_http import PROXY_MESSAGE, proxy_configured
from app.services.submissions import recover_submissions_at_startup

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API. Startup and requests both use the given settings' database."""
    settings = settings or get_settings()
    # The application's own settings use the shared engine; others (tests, tools) get one.
    own_engine = (
        None if settings is get_settings() else create_db_engine(settings.resolved_database_url)
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if settings.env == "production":
            raise RuntimeError("Production mode requires an approved authenticated design.")
        # Recover from interrupted file writes/deletes before serving (FileStore GC).
        await run_in_threadpool(collect_garbage_at_startup, settings)
        await run_in_threadpool(sweep_parse_workspaces_at_startup, settings)
        await run_in_threadpool(mark_interrupted_at_startup, settings)
        await run_in_threadpool(recover_submissions_at_startup, settings)
        if own_engine is None:
            await run_in_threadpool(get_import_service)  # Restart the persisted waiting queue.
        if proxy_configured():
            logger.warning(PROXY_MESSAGE)
        yield
        if own_engine is not None:
            own_engine.dispose()

    app = FastAPI(
        lifespan=lifespan,
        title=APP_NAME,
        version=APP_VERSION,
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    if own_engine is not None:
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_db] = session_dependency(own_engine)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", "X-Requested-With"],
    )
    app.add_middleware(LocalSecurityMiddleware, settings=settings)
    register_exception_handlers(app)
    app.include_router(api_router)
    if settings.frontend_dir is not None:
        # Desktop app (#54): the exported frontend on the API's own origin.
        app.include_router(build_frontend_router(settings.frontend_dir))
    else:
        app.include_router(landing_router)
    return app


app = create_app()
