"""Configuration for the FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from src.config import AppConfig

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)


@dataclass(frozen=True, slots=True)
class BackendSettings:
    """Runtime settings for FastAPI, configurable via args or environment variables."""

    db_path: Path = Path("night_shift.db")
    db_url: str | None = None
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    frontend_dist_dir: Path = Path("frontend/dist")
    app_config: AppConfig = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "app_config", AppConfig(db_path=self.db_path))

    @classmethod
    def from_env(cls) -> BackendSettings:
        """Load backend settings from environment variables with safe local defaults."""
        db_env = os.getenv("NIGHT_SHIFT_DB_PATH", "night_shift.db").strip()
        db_url_env = os.getenv("NIGHT_SHIFT_DB_URL", "").strip() or None
        cors_env = os.getenv("NIGHT_SHIFT_CORS_ORIGINS", "").strip()
        dist_env = os.getenv("NIGHT_SHIFT_FRONTEND_DIST", "frontend/dist").strip()
        origins = (
            tuple(o.strip() for o in cors_env.split(",") if o.strip())
            if cors_env
            else DEFAULT_CORS_ORIGINS
        )
        return cls(
            db_path=Path(db_env),
            db_url=db_url_env,
            cors_origins=origins,
            frontend_dist_dir=Path(dist_env),
        )

