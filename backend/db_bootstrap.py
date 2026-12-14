"""Secure SQLite database bootstrap and integrity validation for container deployments."""

from __future__ import annotations

import logging
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

import httpx

logger = logging.getLogger(__name__)

REQUIRED_TABLES: tuple[str, ...] = (
    "cells",
    "maintenance_windows",
    "kpi_readings",
    "ingest_runs",
)


class DatabaseBootstrapError(RuntimeError):
    """Raised when downloading or validating NIGHT_SHIFT_DB_PATH fails."""


def _safe_host_label(url: str) -> str:
    """Return scheme://host without path, credentials, or query string for safe logging."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or "<unknown-host>"
        scheme = parsed.scheme or "https"
        return f"{scheme}://{host}"
    except ValueError:
        return "<invalid-url>"


def validate_sqlite_integrity(db_path: Path) -> None:
    """Verify SQLite database readability, structural integrity, and required tables."""
    if not db_path.exists() or db_path.stat().st_size == 0:
        raise DatabaseBootstrapError(f"SQLite database missing or empty at '{db_path}'.")

    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=30.0)
        try:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            status = str(row[0]).lower() if row else ""
            if status != "ok":
                raise DatabaseBootstrapError(
                    f"SQLite integrity check failed ({status or 'no result'})."
                )
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
            present = {str(r[0]) for r in rows}
            missing = [t for t in REQUIRED_TABLES if t not in present]
            if missing:
                raise DatabaseBootstrapError(
                    f"SQLite schema incomplete; missing table(s): {', '.join(missing)}"
                )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise DatabaseBootstrapError(f"SQLite validation failed: {exc}") from exc


def download_database(db_url: str, db_path: Path, *, timeout_sec: float = 120.0) -> None:
    """Stream a pre-built SQLite database from an authorized private URL atomically.

    Security notes:
    - Never logs the full URL, query string, or credentials.
    - Streams chunks to a temporary file, runs integrity & schema checks, then atomically replaces.
    """
    parsed = urlsplit(db_url.strip())
    if parsed.scheme.lower() not in {"https", "http"} or not parsed.netloc:
        raise DatabaseBootstrapError(
            "Invalid NIGHT_SHIFT_DB_URL: must be a valid HTTP(S) URL."
        )

    host_label = _safe_host_label(db_url)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_name(f".{db_path.name}.downloading")

    logger.info(
        "Database missing at %s; downloading from %s",
        db_path,
        host_label,
    )

    try:
        with httpx.stream(
            "GET",
            db_url.strip(),
            follow_redirects=True,
            timeout=timeout_sec,
        ) as response:
            response.raise_for_status()
            with tmp_path.open("wb") as handle:
                for chunk in response.iter_bytes(chunk_size=65_536):
                    if chunk:
                        handle.write(chunk)

        validate_sqlite_integrity(tmp_path)
        os.replace(tmp_path, db_path)
        logger.info(
            "Database restored and integrity-verified at %s (%d bytes)",
            db_path,
            db_path.stat().st_size,
        )
    except httpx.HTTPStatusError as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise DatabaseBootstrapError(
            f"Database download from {host_label} returned HTTP {exc.response.status_code}."
        ) from None
    except httpx.HTTPError as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        # Re-raise without chaining httpx exception text, which may embed signed query URLs.
        raise DatabaseBootstrapError(
            f"Network error downloading database from {host_label}: {type(exc).__name__}"
        ) from None
    except OSError as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise DatabaseBootstrapError(f"Filesystem error saving database: {exc}") from exc
    except DatabaseBootstrapError:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def ensure_database_ready(
    db_path: Path,
    db_url: str | None,
) -> bool:
    """Ensure SQLite DB exists (downloading only when missing) and passes integrity checks.

    Returns True if DB is ready, False if neither local DB nor NIGHT_SHIFT_DB_URL exists.
    Raises DatabaseBootstrapError if a DB exists/downloads but fails validation/fetch.
    """
    if db_path.exists() and db_path.stat().st_size > 0:
        validate_sqlite_integrity(db_path)
        return True

    if db_url and db_url.strip():
        download_database(db_url, db_path)
        return True

    return False

