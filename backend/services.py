"""Read-only SQLite data access and cache-invalidated analytics service layer."""

from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.config import BackendSettings
from backend.db_bootstrap import DatabaseBootstrapError, ensure_database_ready
from src.analytics import NetworkAnalyticsSummary, compute_prb_summary
from src.dashboard_data import (
    CellTopologyNode,
    ClusterBox,
    HourlyPrbPoint,
    PipelineHealthSummary,
    extract_sleeping_windows_map,
    find_default_topology_timestamp,
    get_all_maintenance_windows,
    get_cell_timeseries,
    get_db_cache_token,
    get_hourly_prb_trend,
    get_pipeline_health,
    get_sleeping_cell_comparison,
    get_topology_snapshot,
    list_feed_timestamps,
    load_cells_with_topology,
)
from src.db import count_clean_readings
from src.incidents import MaintenanceWindow, detect_incidents
from src.sleeping_cells import detect_sleeping_cells
from src.traffic import (
    TrafficGroupRow,
    calculate_traffic_summary,
    get_traffic_by_day,
    get_traffic_by_hour,
    get_traffic_by_site,
)

logger = logging.getLogger(__name__)


class DatabaseUnavailableError(RuntimeError):
    """Raised when the configured SQLite database is missing or uninitialized."""


@dataclass(frozen=True, slots=True)
class CachedAnalyticsBundle:
    """Cached analytics and static topology bundle invalidated on DB/WAL change."""

    cache_token: tuple[str, int, int, int, int]
    summary: NetworkAnalyticsSummary
    cells: list[CellTopologyNode]
    cells_by_id: dict[str, CellTopologyNode]
    site_to_cluster: dict[str, str]
    site_to_vendors: dict[str, set[str]]
    cluster_boxes: list[ClusterBox]
    timestamps: list[str]
    default_ts: str | None
    sleeping_windows: dict[str, list[tuple[str, str]]]
    hourly_traffic: list[TrafficGroupRow]
    daily_traffic: list[TrafficGroupRow]
    site_traffic: list[TrafficGroupRow]
    hourly_prb: list[HourlyPrbPoint]
    maint_windows: dict[str, MaintenanceWindow]
    pipeline_health: PipelineHealthSummary


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    """Open a short-lived strictly read-only SQLite connection."""
    if not db_path.exists():
        raise DatabaseUnavailableError(
            f"SQLite database not found at '{db_path}'. "
            "Run `python -m src.ingest --workers 4 --reset` first."
        )
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA cache_size = -64000;")
    return conn


class NocBackendService:
    """Thread-safe service layer delegating to existing src/ analytics modules."""

    def __init__(self, settings: BackendSettings) -> None:
        self.settings = settings
        self._lock = threading.RLock()
        self._cached_key: tuple[str, tuple[str, int, int, int, int]] | None = None
        self._cached_bundle: CachedAnalyticsBundle | None = None

    def ensure_ready(self) -> bool:
        """Ensure DB exists (restoring from private URL only if missing) and is valid."""
        with self._lock:
            try:
                return ensure_database_ready(self.settings.db_path, self.settings.db_url)
            except DatabaseBootstrapError as exc:
                raise DatabaseUnavailableError(str(exc)) from exc

    def get_health(self) -> dict[str, Any]:
        """Inspect DB availability and clean row count without failing on missing DB."""
        db_path = self.settings.db_path
        if not db_path.exists() and self.settings.db_url:
            try:
                self.ensure_ready()
            except DatabaseUnavailableError as exc:
                token = get_db_cache_token(db_path)
                return {
                    "status": "degraded",
                    "database_available": False,
                    "db_path": str(db_path),
                    "clean_readings": 0,
                    "cache_token": ":".join(str(x) for x in token),
                    "detail": str(exc),
                }

        token = get_db_cache_token(db_path)
        token_str = ":".join(str(x) for x in token)

        if not db_path.exists():
            return {
                "status": "degraded",
                "database_available": False,
                "db_path": str(db_path),
                "clean_readings": 0,
                "cache_token": token_str,
                "detail": (
                    f"Database '{db_path}' not found. "
                    "Run `python -m src.ingest --workers 4 --reset`."
                ),
            }

        try:
            conn = connect_readonly(db_path)
            try:
                clean_rows = count_clean_readings(conn)
            finally:
                conn.close()
        except sqlite3.Error as exc:
            logger.warning("Database health check failed db=%s err=%s", db_path, exc)
            return {
                "status": "degraded",
                "database_available": False,
                "db_path": str(db_path),
                "clean_readings": 0,
                "cache_token": token_str,
                "detail": f"Database unreadable or schema missing: {exc}",
            }

        return {
            "status": "ok",
            "database_available": True,
            "db_path": str(db_path),
            "clean_readings": clean_rows,
            "cache_token": token_str,
            "detail": None,
        }

    def get_bundle(self) -> CachedAnalyticsBundle:
        """Return cached analytics bundle, restoring/validating DB if missing and auto-refreshing."""
        db_path = self.settings.db_path
        with self._lock:
            if (not db_path.exists() or db_path.stat().st_size == 0) and self.settings.db_url:
                self.ensure_ready()

            token = get_db_cache_token(db_path)
            cache_key = (str(db_path.resolve()), token)
            if self._cached_key == cache_key and self._cached_bundle is not None:
                return self._cached_bundle

            bundle = self._compute_bundle(token)
            self._cached_key = cache_key
            self._cached_bundle = bundle
            return bundle

    def _compute_bundle(
        self, token: tuple[str, int, int, int, int]
    ) -> CachedAnalyticsBundle:
        cfg = self.settings.app_config
        db_path = self.settings.db_path
        logger.info("Refreshing analytics bundle from read-only SQLite db=%s", db_path)

        try:
            conn = connect_readonly(db_path)
        except sqlite3.Error as exc:
            raise DatabaseUnavailableError(f"Failed to open SQLite DB: {exc}") from exc

        try:
            clean_count = count_clean_readings(conn)
            traffic_summary = calculate_traffic_summary(
                conn, bytes_per_gb=cfg.bytes_per_gb
            )
            incident_report = detect_incidents(
                conn,
                interval_seconds=cfg.interval_seconds,
                down_avail_sec_threshold=cfg.down_avail_sec_threshold,
                min_consecutive_intervals=cfg.min_incident_consecutive_intervals,
            )
            prb_summary = compute_prb_summary(conn)
            sleeping_report = detect_sleeping_cells(
                conn,
                sc_cfg=cfg.sleeping_cell,
                interval_seconds=cfg.interval_seconds,
                bytes_per_gb=cfg.bytes_per_gb,
            )
            summary = NetworkAnalyticsSummary(
                clean_readings_count=clean_count,
                traffic=traffic_summary,
                incidents=incident_report,
                prb=prb_summary,
                sleeping_cells=sleeping_report,
            )

            cells, cluster_boxes = load_cells_with_topology(conn)
            cells_by_id = {c.cell_id: c for c in cells}
            site_to_cluster = {c.site_id: c.cluster for c in cells}
            site_to_vendors: dict[str, set[str]] = {}
            for c in cells:
                site_to_vendors.setdefault(c.site_id, set()).add(c.vendor)

            timestamps = list_feed_timestamps(
                conn, interval_seconds=cfg.interval_seconds
            )
            high_ids = {c.cell_id for c in sleeping_report.high_confidence}
            sleeping_windows = extract_sleeping_windows_map(
                sleeping_report.all_qualifying_runs, high_ids
            )
            default_ts = find_default_topology_timestamp(
                conn, timestamps, sleeping_windows
            )
            hourly_traffic = get_traffic_by_hour(conn, bytes_per_gb=cfg.bytes_per_gb)
            daily_traffic = get_traffic_by_day(conn, bytes_per_gb=cfg.bytes_per_gb)
            site_traffic = get_traffic_by_site(conn, bytes_per_gb=cfg.bytes_per_gb)
            hourly_prb = get_hourly_prb_trend(conn)
            maint_windows = get_all_maintenance_windows(conn)
            pipeline_health = get_pipeline_health(
                conn,
                timestamps=timestamps,
                counter_resets=traffic_summary.reset_count,
                valid_prb_rows=prb_summary.valid_count,
                null_prb_rows=prb_summary.null_count,
            )
        except sqlite3.Error as exc:
            raise DatabaseUnavailableError(
                f"SQLite schema missing or unreadable in '{db_path}': {exc}"
            ) from exc
        finally:
            conn.close()

        return CachedAnalyticsBundle(
            cache_token=token,
            summary=summary,
            cells=cells,
            cells_by_id=cells_by_id,
            site_to_cluster=site_to_cluster,
            site_to_vendors=site_to_vendors,
            cluster_boxes=cluster_boxes,
            timestamps=timestamps,
            default_ts=default_ts,
            sleeping_windows=sleeping_windows,
            hourly_traffic=hourly_traffic,
            daily_traffic=daily_traffic,
            site_traffic=site_traffic,
            hourly_prb=hourly_prb,
            maint_windows=maint_windows,
            pipeline_health=pipeline_health,
        )

    def fetch_topology_snapshot(self, ts_utc: str):
        """Query indexed point-in-time snapshot for all registered cells."""
        bundle = self.get_bundle()
        cfg = self.settings.app_config
        conn = connect_readonly(self.settings.db_path)
        try:
            return get_topology_snapshot(
                conn,
                ts_utc=ts_utc,
                cells=bundle.cells,
                sleeping_windows=bundle.sleeping_windows,
                interval_seconds=cfg.interval_seconds,
                down_avail_sec_threshold=cfg.down_avail_sec_threshold,
            )
        finally:
            conn.close()

    def fetch_cell_history(self, cell_id: str):
        """Fetch bounded per-cell 48h series (<= 576 points)."""
        bundle = self.get_bundle()
        windows = bundle.sleeping_windows.get(cell_id, ())
        conn = connect_readonly(self.settings.db_path)
        try:
            return get_cell_timeseries(
                conn, cell_id=cell_id, sleeping_windows=windows
            )
        finally:
            conn.close()

    def fetch_sleeping_comparison(self, cell_id: str):
        """Fetch aligned Day-1 vs Day-2 comparison for a cell."""
        bundle = self.get_bundle()
        cfg = self.settings.app_config
        windows = bundle.sleeping_windows.get(cell_id, ())
        conn = connect_readonly(self.settings.db_path)
        try:
            return get_sleeping_cell_comparison(
                conn,
                cell_id=cell_id,
                sleeping_windows=windows,
                sc_cfg=cfg.sleeping_cell,
            )
        finally:
            conn.close()

