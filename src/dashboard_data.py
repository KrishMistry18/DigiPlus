"""Reusable SQLite queries, topology layout, and state classification for the NOC dashboard."""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Sequence

from src.config import AppConfig, IST_TIMEZONE, SleepingCellConfig
from src.db import connect_db, count_clean_readings
from src.incidents import MaintenanceWindow, SiteIncident, load_verified_maintenance_windows
from src.sleeping_cells import SleepingCellCandidate

CELL_STATE_ORDER: tuple[str, ...] = (
    "Available",
    "Sleeping",
    "Partial",
    "Down",
    "Missing",
    "Decommissioned",
)

CELL_STATE_COLORS: dict[str, str] = {
    "Available": "#22C55E",       # Green
    "Down": "#EF4444",            # Red
    "Sleeping": "#F59E0B",        # Amber
    "Partial": "#FB923C",         # Orange-amber
    "Missing": "#64748B",         # Grey
    "Decommissioned": "#334155",  # Muted slate
}

CELL_STATE_SYMBOLS: dict[str, str] = {
    "Available": "circle",
    "Down": "x",
    "Sleeping": "diamond",
    "Partial": "triangle-up",
    "Missing": "square-open",
    "Decommissioned": "circle-open",
}


@dataclass(frozen=True, slots=True)
class CellTopologyNode:
    """Registered cell metadata with deterministic logical grid coordinates."""

    cell_id: str
    site_id: str
    cluster: str
    vendor: str
    band_mhz: int
    status: str
    decommissioned_at: str | None
    topo_x: float
    topo_y: float


@dataclass(frozen=True, slots=True)
class ClusterBox:
    """Bounding box for drawing cluster groups on the logical topology map."""

    cluster: str
    x0: float
    x1: float
    y0: float
    y1: float
    label_x: float
    label_y: float


@dataclass(frozen=True, slots=True)
class CellSnapshotRow:
    """Point-in-time state and KPIs for one registered cell at a chosen timestamp."""

    cell_id: str
    site_id: str
    cluster: str
    vendor: str
    band_mhz: int
    decommissioned_at: str | None
    topo_x: float
    topo_y: float
    ts_utc: str
    state: str
    avail_sec: int | None
    prb_util_pct: float | None
    traffic_bytes: int | None
    traffic_mb: float | None
    rrc_conn: int | None
    call_attempts: int | None
    drop_calls: int | None


@dataclass(frozen=True, slots=True)
class CellTimePoint:
    """Chronological 5-minute observation for a single selected cell."""

    ts_utc: str
    delta_bytes: int
    traffic_mb: float
    avail_sec: int
    prb_util_pct: float | None
    rrc_conn: int
    call_attempts: int
    drop_calls: int
    is_sleeping: bool


@dataclass(frozen=True, slots=True)
class SleepingDayComparisonPoint:
    """Aligned Day-1 vs Day-2 interval point for sleeping-cell visual evidence."""

    time_of_day: str  # HH:MM UTC
    ts_day2: str
    d1_traffic_mb: float | None
    d2_traffic_mb: float | None
    d1_avail_sec: int | None
    d2_avail_sec: int | None
    d1_rrc_conn: int | None
    d2_rrc_conn: int | None
    d1_prb_pct: float | None
    d2_prb_pct: float | None
    in_sleeping_window: bool


@dataclass(frozen=True, slots=True)
class HourlyPrbPoint:
    """Hourly normalized PRB aggregate."""

    hour_utc: str
    mean_prb_pct: float
    valid_count: int


@dataclass(frozen=True, slots=True)
class PipelineHealthSummary:
    """Ingestion and data-quality telemetry derived from SQLite."""

    raw_rows: int | None
    clean_rows: int
    duplicate_rows: int | None
    counter_resets: int
    null_prb_rows: int
    valid_prb_rows: int
    expected_active_readings: int
    observed_active_readings: int
    missing_active_readings: int
    latest_run_workers: int | None
    latest_run_elapsed_sec: float | None
    latest_run_rows_per_sec: float | None
    ingest_history: list[dict[str, object]]


def parse_utc(ts_str: str) -> datetime:
    """Parse UTC ISO string into an aware UTC datetime."""
    raw = ts_str.strip()
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    return datetime.fromisoformat(normalized).astimezone(timezone.utc)


def format_utc(dt: datetime) -> str:
    """Format an aware datetime as ISO-8601 UTC."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_utc_and_ist(ts_utc: str) -> str:
    """Format a UTC timestamp alongside IST (+05:30) for NOC handover clarity."""
    dt_utc = parse_utc(ts_utc)
    dt_ist = dt_utc.astimezone(IST_TIMEZONE)
    return f"{dt_utc.strftime('%Y-%m-%d %H:%M UTC')} ({dt_ist.strftime('%Y-%m-%d %H:%M IST')})"


def load_cells_with_topology(
    conn: sqlite3.Connection,
) -> tuple[list[CellTopologyNode], list[ClusterBox]]:
    """Load all registered cells and assign stable logical coordinates grouped by cluster and site.

    No geographic coordinates exist in the dataset; coordinates represent a deterministic
    cluster -> site -> sector grid (2 cluster columns x 4 cluster rows, up to 5x4 sites per cluster).
    """
    rows = conn.execute(
        """
        SELECT cell_id, site_id, cluster, vendor, band_mhz, status, decommissioned_at
        FROM cells
        ORDER BY cluster ASC, site_id ASC, cell_id ASC;
        """
    ).fetchall()

    if not rows:
        return [], []

    clusters = sorted({str(r["cluster"]) for r in rows})
    sites_by_cluster: dict[str, list[str]] = {cl: [] for cl in clusters}
    cells_by_site: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        cl = str(r["cluster"])
        sid = str(r["site_id"])
        if sid not in cells_by_site:
            sites_by_cluster[cl].append(sid)
            cells_by_site[sid] = []
        cells_by_site[sid].append(r)

    sites_per_row = 5
    cell_pitch_x = 1.0
    site_gap_x = 0.8
    site_width = 3 * cell_pitch_x + site_gap_x
    cluster_gap_x = 2.2
    cluster_width = sites_per_row * site_width + cluster_gap_x

    max_sites_in_cluster = max(len(v) for v in sites_by_cluster.values())
    site_rows_per_cluster = max(1, (max_sites_in_cluster + sites_per_row - 1) // sites_per_row)
    site_pitch_y = 1.35
    cluster_gap_y = 2.0
    cluster_height = site_rows_per_cluster * site_pitch_y + cluster_gap_y

    nodes: list[CellTopologyNode] = []
    boxes: list[ClusterBox] = []

    for cl_idx, cl in enumerate(clusters):
        cl_col = cl_idx % 2
        cl_row = cl_idx // 2
        origin_x = cl_col * cluster_width
        origin_y = -cl_row * cluster_height

        min_x = float("inf")
        max_x = float("-inf")
        min_y = float("inf")
        max_y = float("-inf")

        for s_idx, sid in enumerate(sites_by_cluster[cl]):
            s_col = s_idx % sites_per_row
            s_row = s_idx // sites_per_row
            site_x = origin_x + s_col * site_width
            site_y = origin_y - s_row * site_pitch_y

            for c_idx, r in enumerate(cells_by_site[sid]):
                x = site_x + c_idx * cell_pitch_x
                y = site_y
                min_x = min(min_x, x)
                max_x = max(max_x, x)
                min_y = min(min_y, y)
                max_y = max(max_y, y)
                nodes.append(
                    CellTopologyNode(
                        cell_id=str(r["cell_id"]),
                        site_id=sid,
                        cluster=cl,
                        vendor=str(r["vendor"]),
                        band_mhz=int(r["band_mhz"]),
                        status=str(r["status"]),
                        decommissioned_at=r["decommissioned_at"],
                        topo_x=x,
                        topo_y=y,
                    )
                )

        boxes.append(
            ClusterBox(
                cluster=cl,
                x0=min_x - 0.65,
                x1=max_x + 0.65,
                y0=min_y - 0.55,
                y1=max_y + 0.75,
                label_x=min_x - 0.45,
                label_y=max_y + 0.58,
            )
        )

    return nodes, boxes


def list_feed_timestamps(
    conn: sqlite3.Connection,
    *,
    interval_seconds: int = 300,
) -> list[str]:
    """Return every 5-minute UTC timestamp spanning the ingested dataset."""
    bounds = conn.execute(
        "SELECT MIN(ts) AS min_ts, MAX(ts) AS max_ts FROM kpi_readings;"
    ).fetchone()
    if not bounds or bounds["min_ts"] is None or bounds["max_ts"] is None:
        return []

    cur = parse_utc(str(bounds["min_ts"]))
    end = parse_utc(str(bounds["max_ts"]))
    step = timedelta(seconds=interval_seconds)
    out: list[str] = []
    while cur <= end:
        out.append(format_utc(cur))
        cur += step
    return out


def extract_sleeping_windows_map(
    runs: Sequence[SleepingCellCandidate],
    high_confidence_cell_ids: set[str],
) -> dict[str, list[tuple[str, str]]]:
    """Map each high-confidence sleeping cell to all its detected [start, end) windows."""
    windows: dict[str, list[tuple[str, str]]] = {}
    for run in runs:
        if run.cell_id in high_confidence_cell_ids:
            windows.setdefault(run.cell_id, []).append((run.start_utc, run.end_utc))
    for cid in windows:
        windows[cid].sort()
    return windows


def is_timestamp_in_windows(
    ts_utc: str,
    windows: Sequence[tuple[str, str]],
) -> bool:
    """Return True iff ts_utc lies inside any half-open [start, end) window."""
    return any(start <= ts_utc < end for start, end in windows)


def classify_cell_state(
    *,
    ts_utc: str,
    decommissioned_at: str | None,
    avail_sec: int | None,
    in_sleeping_window: bool,
    interval_seconds: int = 300,
    down_avail_sec_threshold: int = 0,
) -> str:
    """Classify a cell's state at ts_utc using mandatory precedence:

    1. Decommissioned (ts >= decommissioned_at)
    2. Missing (no reading at interval for active cell)
    3. Down (avail_sec == 0)
    4. Sleeping (inside detected high-confidence sleeping window)
    5. Partial (0 < avail_sec < interval_seconds)
    6. Available (avail_sec == interval_seconds and not sleeping)
    """
    if decommissioned_at is not None and ts_utc >= decommissioned_at:
        return "Decommissioned"
    if avail_sec is None:
        return "Missing"
    if avail_sec <= down_avail_sec_threshold:
        return "Down"
    if in_sleeping_window:
        return "Sleeping"
    if avail_sec < interval_seconds:
        return "Partial"
    return "Available"


def get_topology_snapshot(
    conn: sqlite3.Connection,
    *,
    ts_utc: str,
    cells: Sequence[CellTopologyNode],
    sleeping_windows: dict[str, list[tuple[str, str]]],
    interval_seconds: int = 300,
    down_avail_sec_threshold: int = 0,
) -> list[CellSnapshotRow]:
    """Fetch point-in-time KPI readings for all registered cells using indexed lookups."""
    rows = conn.execute(
        """
        SELECT
            cur.cell_id,
            cur.dl_bytes_total,
            (
                SELECT prev.dl_bytes_total
                FROM kpi_readings prev
                WHERE prev.cell_id = cur.cell_id AND prev.ts < cur.ts
                ORDER BY prev.ts DESC
                LIMIT 1
            ) AS prev_dl_bytes,
            cur.prb_util_pct,
            cur.rrc_conn,
            cur.call_attempts,
            cur.drop_calls,
            cur.avail_sec
        FROM kpi_readings cur
        WHERE cur.ts = ?;
        """,
        (ts_utc,),
    ).fetchall()

    by_cell = {str(r["cell_id"]): r for r in rows}
    snapshot: list[CellSnapshotRow] = []

    for cell in cells:
        obs = by_cell.get(cell.cell_id)
        avail_sec: int | None = None
        prb_pct: float | None = None
        traffic_bytes: int | None = None
        traffic_mb: float | None = None
        rrc_conn: int | None = None
        call_attempts: int | None = None
        drop_calls: int | None = None

        if obs is not None:
            avail_sec = int(obs["avail_sec"])
            prb_pct = float(obs["prb_util_pct"]) if obs["prb_util_pct"] is not None else None
            rrc_conn = int(obs["rrc_conn"])
            call_attempts = int(obs["call_attempts"])
            drop_calls = int(obs["drop_calls"])

            dl = int(obs["dl_bytes_total"])
            prev_dl = obs["prev_dl_bytes"]
            if prev_dl is None:
                traffic_bytes = 0
            elif dl >= int(prev_dl):
                traffic_bytes = dl - int(prev_dl)
            else:
                traffic_bytes = dl
            traffic_mb = traffic_bytes / 1_000_000.0

        in_sleep = is_timestamp_in_windows(
            ts_utc, sleeping_windows.get(cell.cell_id, ())
        )
        state = classify_cell_state(
            ts_utc=ts_utc,
            decommissioned_at=cell.decommissioned_at,
            avail_sec=avail_sec,
            in_sleeping_window=in_sleep,
            interval_seconds=interval_seconds,
            down_avail_sec_threshold=down_avail_sec_threshold,
        )

        snapshot.append(
            CellSnapshotRow(
                cell_id=cell.cell_id,
                site_id=cell.site_id,
                cluster=cell.cluster,
                vendor=cell.vendor,
                band_mhz=cell.band_mhz,
                decommissioned_at=cell.decommissioned_at,
                topo_x=cell.topo_x,
                topo_y=cell.topo_y,
                ts_utc=ts_utc,
                state=state,
                avail_sec=avail_sec,
                prb_util_pct=prb_pct,
                traffic_bytes=traffic_bytes,
                traffic_mb=traffic_mb,
                rrc_conn=rrc_conn,
                call_attempts=call_attempts,
                drop_calls=drop_calls,
            )
        )

    return snapshot


def find_default_topology_timestamp(
    conn: sqlite3.Connection,
    timestamps: Sequence[str],
    sleeping_windows: dict[str, list[tuple[str, str]]],
) -> str | None:
    """Pick the most operationally informative timestamp (max down + sleeping cells)."""
    if not timestamps:
        return None

    down_counts: Counter[str] = Counter()
    for r in conn.execute(
        "SELECT ts, COUNT(*) AS cnt FROM kpi_readings WHERE avail_sec = 0 GROUP BY ts;"
    ):
        down_counts[str(r["ts"])] = int(r["cnt"])

    sleep_counts: Counter[str] = Counter()
    step = timedelta(minutes=5)
    for windows in sleeping_windows.values():
        for start_s, end_s in windows:
            cur = parse_utc(start_s)
            end_dt = parse_utc(end_s)
            while cur < end_dt:
                sleep_counts[format_utc(cur)] += 1
                cur += step

    best_ts = timestamps[0]
    best_score = -1
    for ts in timestamps:
        score = down_counts[ts] * 2 + sleep_counts[ts] * 3
        if score > best_score:
            best_score = score
            best_ts = ts
    return best_ts


def filter_topology_snapshot(
    snapshot: Sequence[CellSnapshotRow],
    *,
    clusters: Sequence[str] | None = None,
    vendors: Sequence[str] | None = None,
    sites: Sequence[str] | None = None,
    states: Sequence[str] | None = None,
) -> list[CellSnapshotRow]:
    """Filter cell snapshot rows by cluster, vendor, site, and state."""
    cl_set = set(clusters) if clusters else None
    v_set = set(vendors) if vendors else None
    s_set = set(sites) if sites else None
    st_set = set(states) if states else None

    return [
        row
        for row in snapshot
        if (cl_set is None or row.cluster in cl_set)
        and (v_set is None or row.vendor in v_set)
        and (s_set is None or row.site_id in s_set)
        and (st_set is None or row.state in st_set)
    ]


def summarize_states(snapshot: Sequence[CellSnapshotRow]) -> dict[str, int]:
    """Count cells in each state in fixed display order."""
    counts = {state: 0 for state in CELL_STATE_ORDER}
    for row in snapshot:
        counts[row.state] = counts.get(row.state, 0) + 1
    return counts


def get_cell_timeseries(
    conn: sqlite3.Connection,
    *,
    cell_id: str,
    sleeping_windows: Sequence[tuple[str, str]] = (),
) -> list[CellTimePoint]:
    """Fetch full 48h KPI and traffic series for a single cell using PK range scan."""
    rows = conn.execute(
        """
        SELECT ts, dl_bytes_total, prb_util_pct, rrc_conn, call_attempts, drop_calls, avail_sec
        FROM kpi_readings
        WHERE cell_id = ?
        ORDER BY ts ASC;
        """,
        (cell_id,),
    ).fetchall()

    out: list[CellTimePoint] = []
    prev_dl: int | None = None
    for r in rows:
        ts_utc = str(r["ts"])
        dl = int(r["dl_bytes_total"])
        if prev_dl is None:
            delta = 0
        elif dl >= prev_dl:
            delta = dl - prev_dl
        else:
            delta = dl
        prev_dl = dl

        out.append(
            CellTimePoint(
                ts_utc=ts_utc,
                delta_bytes=delta,
                traffic_mb=delta / 1_000_000.0,
                avail_sec=int(r["avail_sec"]),
                prb_util_pct=float(r["prb_util_pct"]) if r["prb_util_pct"] is not None else None,
                rrc_conn=int(r["rrc_conn"]),
                call_attempts=int(r["call_attempts"]),
                drop_calls=int(r["drop_calls"]),
                is_sleeping=is_timestamp_in_windows(ts_utc, sleeping_windows),
            )
        )
    return out


def get_sleeping_cell_comparison(
    conn: sqlite3.Connection,
    *,
    cell_id: str,
    sleeping_windows: Sequence[tuple[str, str]],
    sc_cfg: SleepingCellConfig | None = None,
) -> list[SleepingDayComparisonPoint]:
    """Align Day-1 and Day-2 observations on matching UTC time-of-day for a suspect cell."""
    cfg = sc_cfg or SleepingCellConfig()
    series = get_cell_timeseries(conn, cell_id=cell_id, sleeping_windows=sleeping_windows)

    d1_by_tod: dict[str, CellTimePoint] = {}
    d2_by_tod: dict[str, CellTimePoint] = {}
    for pt in series:
        tod = pt.ts_utc[11:16]  # HH:MM
        if pt.ts_utc.startswith(cfg.day1_date):
            d1_by_tod[tod] = pt
        elif pt.ts_utc.startswith(cfg.day2_date):
            d2_by_tod[tod] = pt

    all_tods = sorted(set(d1_by_tod) | set(d2_by_tod))
    aligned: list[SleepingDayComparisonPoint] = []
    for tod in all_tods:
        p1 = d1_by_tod.get(tod)
        p2 = d2_by_tod.get(tod)
        ts_day2 = p2.ts_utc if p2 is not None else f"{cfg.day2_date}T{tod}:00Z"
        aligned.append(
            SleepingDayComparisonPoint(
                time_of_day=tod,
                ts_day2=ts_day2,
                d1_traffic_mb=p1.traffic_mb if p1 is not None else None,
                d2_traffic_mb=p2.traffic_mb if p2 is not None else None,
                d1_avail_sec=p1.avail_sec if p1 is not None else None,
                d2_avail_sec=p2.avail_sec if p2 is not None else None,
                d1_rrc_conn=p1.rrc_conn if p1 is not None else None,
                d2_rrc_conn=p2.rrc_conn if p2 is not None else None,
                d1_prb_pct=p1.prb_util_pct if p1 is not None else None,
                d2_prb_pct=p2.prb_util_pct if p2 is not None else None,
                in_sleeping_window=is_timestamp_in_windows(ts_day2, sleeping_windows),
            )
        )
    return aligned


def get_hourly_prb_trend(conn: sqlite3.Connection) -> list[HourlyPrbPoint]:
    """Compute hourly mean normalized PRB across clean non-NULL readings."""
    rows = conn.execute(
        """
        SELECT
            substr(ts, 1, 13) || ':00:00Z' AS hour_utc,
            AVG(prb_util_pct) AS mean_prb,
            COUNT(prb_util_pct) AS valid_count
        FROM kpi_readings
        WHERE prb_util_pct IS NOT NULL
        GROUP BY hour_utc
        ORDER BY hour_utc ASC;
        """
    ).fetchall()

    return [
        HourlyPrbPoint(
            hour_utc=str(r["hour_utc"]),
            mean_prb_pct=float(r["mean_prb"]),
            valid_count=int(r["valid_count"]),
        )
        for r in rows
    ]


def filter_incidents(
    incidents: Sequence[SiteIncident],
    *,
    classifications: Sequence[str] | None = None,
    clusters: Sequence[str] | None = None,
    sites: Sequence[str] | None = None,
    start_utc_min: str | None = None,
    end_utc_max: str | None = None,
    min_duration_min: int = 0,
    max_duration_min: int | None = None,
) -> list[SiteIncident]:
    """Filter merged site incidents by classification, cluster, site, time range, and duration."""
    cls_set = {c.lower() for c in classifications} if classifications else None
    cl_set = set(clusters) if clusters else None
    site_set = set(sites) if sites else None

    return [
        inc
        for inc in incidents
        if (cls_set is None or inc.classification.lower() in cls_set)
        and (cl_set is None or inc.cluster in cl_set)
        and (site_set is None or inc.site_id in site_set)
        and (start_utc_min is None or inc.end_utc > start_utc_min)
        and (end_utc_max is None or inc.start_utc < end_utc_max)
        and inc.duration_minutes >= min_duration_min
        and (max_duration_min is None or inc.duration_minutes <= max_duration_min)
    ]


def get_all_maintenance_windows(conn: sqlite3.Connection) -> dict[str, MaintenanceWindow]:
    """Return maintenance windows keyed by ticket ID."""
    by_site = load_verified_maintenance_windows(conn)
    by_ticket: dict[str, MaintenanceWindow] = {}
    for entries in by_site.values():
        for mw, _, _ in entries:
            by_ticket[mw.ticket] = mw
    return by_ticket


def compute_expected_vs_observed_active_readings(
    conn: sqlite3.Connection,
    timestamps: Sequence[str],
) -> tuple[int, int, int]:
    """Compute expected, observed, and missing active-cell readings accounting for decommissioning.

    Decommissioned cells are expected to report only strictly before decommissioned_at.
    """
    if not timestamps:
        return 0, 0, 0

    cell_rows = conn.execute(
        "SELECT cell_id, decommissioned_at FROM cells;"
    ).fetchall()

    expected_active = 0
    for cell in cell_rows:
        decomm = cell["decommissioned_at"]
        if decomm is None:
            expected_active += len(timestamps)
        else:
            expected_active += sum(1 for ts in timestamps if ts < decomm)

    obs_row = conn.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM kpi_readings k
        JOIN cells c ON c.cell_id = k.cell_id
        WHERE c.decommissioned_at IS NULL OR k.ts < c.decommissioned_at;
        """
    ).fetchone()
    observed_active = int(obs_row["cnt"])
    missing_active = max(0, expected_active - observed_active)
    return expected_active, observed_active, missing_active


def get_pipeline_health(
    conn: sqlite3.Connection,
    *,
    timestamps: Sequence[str],
    counter_resets: int,
    valid_prb_rows: int,
    null_prb_rows: int,
) -> PipelineHealthSummary:
    """Gather data-quality and ingestion telemetry from SQLite."""
    clean_rows = count_clean_readings(conn)
    runs = conn.execute(
        """
        SELECT run_id, started_at_utc, finished_at_utc, workers, batch_size,
               raw_rows, clean_rows, duplicate_rows, elapsed_sec, rows_per_sec
        FROM ingest_runs
        ORDER BY run_id DESC;
        """
    ).fetchall()

    history = [dict(r) for r in runs]
    latest = history[0] if history else None
    expected_act, observed_act, missing_act = compute_expected_vs_observed_active_readings(
        conn, timestamps
    )

    return PipelineHealthSummary(
        raw_rows=int(latest["raw_rows"]) if latest else None,
        clean_rows=clean_rows,
        duplicate_rows=int(latest["duplicate_rows"]) if latest else None,
        counter_resets=counter_resets,
        null_prb_rows=null_prb_rows,
        valid_prb_rows=valid_prb_rows,
        expected_active_readings=expected_act,
        observed_active_readings=observed_act,
        missing_active_readings=missing_act,
        latest_run_workers=int(latest["workers"]) if latest else None,
        latest_run_elapsed_sec=float(latest["elapsed_sec"]) if latest else None,
        latest_run_rows_per_sec=float(latest["rows_per_sec"]) if latest else None,
        ingest_history=history,
    )


def get_db_cache_token(db_path: Path) -> tuple[str, int, int, int, int]:
    """Return file + WAL stats so Streamlit caches auto-invalidate on any DB update."""
    if not db_path.exists():
        return (str(db_path), 0, 0, 0, 0)
    st = db_path.stat()
    wal_path = Path(f"{db_path}-wal")
    if wal_path.exists():
        wst = wal_path.stat()
        return (str(db_path), st.st_mtime_ns, st.st_size, wst.st_mtime_ns, wst.st_size)
    return (str(db_path), st.st_mtime_ns, st.st_size, 0, 0)


def open_readonly_or_existing(config: AppConfig) -> sqlite3.Connection:
    """Open short-lived SQLite connection for cached query execution."""
    return connect_db(config.db_path)
