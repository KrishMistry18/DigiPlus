"""SQLite schema management and single-writer persistence helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, Sequence

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cells (
    cell_id TEXT PRIMARY KEY,
    site_id TEXT NOT NULL,
    cluster TEXT NOT NULL,
    vendor TEXT NOT NULL,
    band_mhz INTEGER NOT NULL,
    status TEXT NOT NULL,
    decommissioned_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_cells_site ON cells(site_id);
CREATE INDEX IF NOT EXISTS idx_cells_cluster_vendor ON cells(cluster, vendor);

CREATE TABLE IF NOT EXISTS maintenance_windows (
    ticket TEXT PRIMARY KEY,
    site_id TEXT NOT NULL,
    activity TEXT NOT NULL,
    start_ist TEXT NOT NULL,
    end_ist TEXT NOT NULL,
    start_utc TEXT NOT NULL,
    end_utc TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_maint_site ON maintenance_windows(site_id);

CREATE TABLE IF NOT EXISTS kpi_readings (
    cell_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    ingest_seq INTEGER NOT NULL,
    dl_bytes_total INTEGER NOT NULL,
    prb_util_raw REAL,
    prb_util_pct REAL,
    rrc_conn INTEGER NOT NULL,
    drop_calls INTEGER NOT NULL,
    call_attempts INTEGER NOT NULL,
    avail_sec INTEGER NOT NULL,
    PRIMARY KEY (cell_id, ts)
);

CREATE INDEX IF NOT EXISTS idx_kpi_ts ON kpi_readings(ts);

CREATE TABLE IF NOT EXISTS ingest_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at_utc TEXT NOT NULL,
    finished_at_utc TEXT NOT NULL,
    workers INTEGER NOT NULL,
    batch_size INTEGER NOT NULL,
    raw_rows INTEGER NOT NULL,
    clean_rows INTEGER NOT NULL,
    duplicate_rows INTEGER NOT NULL,
    elapsed_sec REAL NOT NULL,
    rows_per_sec REAL NOT NULL
);
"""

UPSERT_CELLS_SQL = """
INSERT INTO cells (
    cell_id, site_id, cluster, vendor, band_mhz, status, decommissioned_at
) VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(cell_id) DO UPDATE SET
    site_id = excluded.site_id,
    cluster = excluded.cluster,
    vendor = excluded.vendor,
    band_mhz = excluded.band_mhz,
    status = excluded.status,
    decommissioned_at = excluded.decommissioned_at;
"""

UPSERT_MAINTENANCE_SQL = """
INSERT INTO maintenance_windows (
    ticket, site_id, activity, start_ist, end_ist, start_utc, end_utc
) VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(ticket) DO UPDATE SET
    site_id = excluded.site_id,
    activity = excluded.activity,
    start_ist = excluded.start_ist,
    end_ist = excluded.end_ist,
    start_utc = excluded.start_utc,
    end_utc = excluded.end_utc;
"""

# R1: Deduplicate by (cell_id, ts). Highest ingest_seq wins deterministically
# regardless of arrival order or multiprocessing worker completion order.
UPSERT_KPI_SQL = """
INSERT INTO kpi_readings (
    cell_id, ts, ingest_seq, dl_bytes_total,
    prb_util_raw, prb_util_pct, rrc_conn, drop_calls, call_attempts, avail_sec
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(cell_id, ts) DO UPDATE SET
    ingest_seq = excluded.ingest_seq,
    dl_bytes_total = excluded.dl_bytes_total,
    prb_util_raw = excluded.prb_util_raw,
    prb_util_pct = excluded.prb_util_pct,
    rrc_conn = excluded.rrc_conn,
    drop_calls = excluded.drop_calls,
    call_attempts = excluded.call_attempts,
    avail_sec = excluded.avail_sec
WHERE excluded.ingest_seq > kpi_readings.ingest_seq;
"""


def reset_database(db_path: Path) -> None:
    """Delete an existing SQLite database and its WAL/SHM sidecar files."""
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists():
            candidate.unlink()


def connect_db(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite connection configured for fast, safe single-writer ingestion."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA cache_size = -64000;")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create tables and indexes if they do not already exist."""
    conn.executescript(SCHEMA_SQL)


def upsert_cells(
    conn: sqlite3.Connection,
    rows: Sequence[tuple[str, str, str, str, int, str, str | None]],
) -> None:
    """Persist cell metadata rows inside a transaction."""
    with conn:
        conn.executemany(UPSERT_CELLS_SQL, rows)


def upsert_maintenance_windows(
    conn: sqlite3.Connection,
    rows: Sequence[tuple[str, str, str, str, str, str, str]],
) -> None:
    """Persist maintenance window rows inside a transaction."""
    with conn:
        conn.executemany(UPSERT_MAINTENANCE_SQL, rows)


def upsert_kpi_batch(
    conn: sqlite3.Connection,
    rows: Iterable[
        tuple[str, str, int, int, float | None, float | None, int, int, int, int]
    ],
) -> None:
    """Persist a batch of KPI readings with conditional highest-ingest_seq UPSERT."""
    with conn:
        conn.executemany(UPSERT_KPI_SQL, rows)


def count_clean_readings(conn: sqlite3.Connection) -> int:
    """Return the deduplicated count of clean KPI readings (A1)."""
    row = conn.execute("SELECT COUNT(*) AS cnt FROM kpi_readings;").fetchone()
    return int(row["cnt"])


def record_ingest_run(
    conn: sqlite3.Connection,
    *,
    started_at_utc: str,
    finished_at_utc: str,
    workers: int,
    batch_size: int,
    raw_rows: int,
    clean_rows: int,
    duplicate_rows: int,
    elapsed_sec: float,
    rows_per_sec: float,
) -> None:
    """Record an ingestion execution audit entry."""
    with conn:
        conn.execute(
            """
            INSERT INTO ingest_runs (
                started_at_utc, finished_at_utc, workers, batch_size,
                raw_rows, clean_rows, duplicate_rows, elapsed_sec, rows_per_sec
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                started_at_utc,
                finished_at_utc,
                workers,
                batch_size,
                raw_rows,
                clean_rows,
                duplicate_rows,
                elapsed_sec,
                rows_per_sec,
            ),
        )

