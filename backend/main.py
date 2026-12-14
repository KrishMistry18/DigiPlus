"""FastAPI application factory for Night Shift Handover."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.config import BackendSettings
from backend.routes import router
from backend.services import DatabaseUnavailableError, NocBackendService
from src.config import configure_logging

logger = logging.getLogger(__name__)


def create_app(settings: BackendSettings | None = None) -> FastAPI:
    """Create and configure the Night Shift Handover FastAPI application."""
    configure_logging()
    cfg = settings or BackendSettings.from_env()
    service = NocBackendService(cfg)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if cfg.db_path.exists():
            try:
                service.get_bundle()
            except DatabaseUnavailableError as exc:
                logger.warning("Startup cache warm-up skipped: %s", exc)
        yield

    application = FastAPI(
        title="Night Shift Handover — Mobile NOC API",
        description=(
            "Read-only REST API backed by SQLite for 48-hour RAN KPI analytics, "
            "logical cell topology snapshots, outage incident merging, and sleeping-cell evidence."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    application.state.settings = cfg
    application.state.service = service

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    @application.exception_handler(DatabaseUnavailableError)
    def handle_db_unavailable(
        request: Request, exc: DatabaseUnavailableError
    ) -> JSONResponse:
        logger.error("Database unavailable path=%s detail=%s", request.url.path, exc)
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    application.include_router(router)
    return application


app = create_app()

