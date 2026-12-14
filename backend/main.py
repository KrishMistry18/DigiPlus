"""FastAPI application factory for Night Shift Handover."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from backend.config import BackendSettings
from backend.routes import router
from backend.services import DatabaseUnavailableError, NocBackendService
from src.config import configure_logging

logger = logging.getLogger(__name__)

BLOCKED_STATIC_EXTENSIONS: tuple[str, ...] = (
    ".db",
    ".db-wal",
    ".db-shm",
    ".sqlite",
    ".sqlite3",
    ".csv",
    ".env",
)


def _register_spa_routes(application: FastAPI, dist_dir: Path) -> None:
    """Serve built React assets and SPA deep links without shadowing /api or /docs."""
    dist_resolved = dist_dir.resolve()
    index_file = dist_resolved / "index.html"
    if not dist_resolved.is_dir() or not index_file.is_file():
        logger.info("Frontend dist not found at %s; serving API routes only.", dist_dir)
        return

    logger.info("Serving compiled NIGHTWATCH frontend from %s", dist_resolved)

    @application.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        clean_path = full_path.lstrip("/")
        if (
            clean_path == "api"
            or clean_path.startswith("api/")
            or clean_path in {"docs", "redoc", "openapi.json"}
        ):
            raise HTTPException(status_code=404, detail="Not Found")

        lower_path = clean_path.lower()
        if any(lower_path.endswith(ext) for ext in BLOCKED_STATIC_EXTENSIONS):
            raise HTTPException(status_code=404, detail="Not Found")

        if clean_path:
            candidate = (dist_resolved / clean_path).resolve()
            if not candidate.is_relative_to(dist_resolved):
                raise HTTPException(status_code=404, detail="Not Found")
            if candidate.is_file():
                return FileResponse(candidate)
            if clean_path.startswith("assets/") or Path(clean_path).suffix:
                raise HTTPException(status_code=404, detail="Not Found")

        return FileResponse(index_file)


def create_app(settings: BackendSettings | None = None) -> FastAPI:
    """Create and configure the Night Shift Handover FastAPI application."""
    configure_logging()
    cfg = settings or BackendSettings.from_env()
    service = NocBackendService(cfg)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            ready = service.ensure_ready()
            if ready:
                service.get_bundle()
        except DatabaseUnavailableError as exc:
            logger.warning("Startup database initialization/warm-up deferred: %s", exc)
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
    _register_spa_routes(application, cfg.frontend_dist_dir)
    return application


app = create_app()

