"""Cell outage run detection, site incident merging, and maintenance classification (R4-R6 / A3)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True, slots=True)
class CellIncident:
    """Qualifying consecutive outage run for a single cell as half-open [start, end)."""

    cell_id: str
    site_id: str
    cluster: str
    start_utc: str
    end_utc: str
    interval_count: int
    duration_minutes: int


@dataclass(frozen=True, slots=True)
class MaintenanceWindow:
    """UTC-normalized approved maintenance window for a site."""

    ticket: str
    site_id: str
    activity: str
    start_utc: str
    end_utc: str


@dataclass(frozen=True, slots=True)
class SiteIncident:
    """Merged site-level outage incident classified as planned or unplanned."""

    incident_id: str
    site_id: str
    cluster: str
    start_utc: str
    end_utc: str
    duration_minutes: int
    affected_cell_ids: tuple[str, ...]
    affected_cell_count: int
    classification: str  # "planned" or "unplanned"
    maintenance_ticket: str | None
    constituent_incidents: tuple[CellIncident, ...]


@dataclass(frozen=True, slots=True)
class IncidentReport:
    """Summary of cell-level and merged site-level incidents (A3)."""

    cell_incidents: list[CellIncident]
    site_incidents: list[SiteIncident]
    total_cell_incidents: int
    total_site_incidents: int
    planned_count: int
    unplanned_count: int


def _parse_verified_utc(ts_str: str) -> datetime:
    """Verify timestamp is UTC-normalized and return an aware UTC datetime."""
    raw = ts_str.strip()
    if not (raw.endswith("Z") or raw.endswith("+00:00")):
        raise ValueError(f"Expected UTC-normalized timestamp, got {ts_str!r}")
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp missing timezone info: {ts_str!r}")
    return dt.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_verified_maintenance_windows(
    conn: sqlite3.Connection,
) -> dict[str, list[tuple[MaintenanceWindow, datetime, datetime]]]:
    """Load maintenance windows and verify UTC normalization (R6)."""
    rows = conn.execute(
        """
        SELECT ticket, site_id, activity, start_utc, end_utc
        FROM maintenance_windows
        ORDER BY site_id, start_utc, ticket;
        """
    ).fetchall()

    by_site: dict[str, list[tuple[MaintenanceWindow, datetime, datetime]]] = defaultdict(
        list
    )
    for r in rows:
        start_dt = _parse_verified_utc(r["start_utc"])
        end_dt = _parse_verified_utc(r["end_utc"])
        if start_dt >= end_dt:
            raise ValueError(
                f"Invalid maintenance window {r['ticket']}: "
                f"start_utc={r['start_utc']} >= end_utc={r['end_utc']}"
            )
        mw = MaintenanceWindow(
            ticket=r["ticket"],
            site_id=r["site_id"],
            activity=r["activity"],
            start_utc=_format_utc(start_dt),
            end_utc=_format_utc(end_dt),
        )
        by_site[mw.site_id].append((mw, start_dt, end_dt))
    return by_site


def detect_cell_incidents(
    conn: sqlite3.Connection,
    *,
    interval_seconds: int = 300,
    down_avail_sec_threshold: int = 0,
    min_consecutive_intervals: int = 2,
) -> list[CellIncident]:
    """Find maximal consecutive down runs per cell (R4-R5)."""
    if interval_seconds <= 0:
        raise ValueError(f"interval_seconds must be positive, got {interval_seconds}")
    if min_consecutive_intervals < 1:
        raise ValueError(
            f"min_consecutive_intervals must be >= 1, got {min_consecutive_intervals}"
        )

    step = timedelta(seconds=interval_seconds)

    # Read deduplicated observations chronologically per cell.
    # Missing intervals and non-down readings (avail_sec > threshold) never appear
    # in a consecutive run because we enforce exact 5-minute spacing.
    cursor = conn.execute(
        """
        SELECT
            k.cell_id,
            c.site_id,
            c.cluster,
            k.ts,
            k.avail_sec
        FROM kpi_readings k
        JOIN cells c ON c.cell_id = k.cell_id
        ORDER BY k.cell_id ASC, k.ts ASC;
        """
    )

    incidents: list[CellIncident] = []
    cur_cell: str | None = None
    cur_site: str = ""
    cur_cluster: str = ""
    run_start: datetime | None = None
    run_last: datetime | None = None
    run_count: int = 0

    def _flush_run() -> None:
        if run_start is not None and run_last is not None and run_count >= min_consecutive_intervals:
            end_dt = run_last + step
            duration_min = int((end_dt - run_start).total_seconds() // 60)
            incidents.append(
                CellIncident(
                    cell_id=cur_cell or "",
                    site_id=cur_site,
                    cluster=cur_cluster,
                    start_utc=_format_utc(run_start),
                    end_utc=_format_utc(end_dt),
                    interval_count=run_count,
                    duration_minutes=duration_min,
                )
            )

    while True:
        batch = cursor.fetchmany(10_000)
        if not batch:
            break
        for row in batch:
            cell_id = row["cell_id"]
            if cell_id != cur_cell:
                _flush_run()
                cur_cell = cell_id
                cur_site = row["site_id"]
                cur_cluster = row["cluster"]
                run_start = None
                run_last = None
                run_count = 0

            is_down = int(row["avail_sec"]) <= down_avail_sec_threshold
            if not is_down:
                _flush_run()
                run_start = None
                run_last = None
                run_count = 0
                continue

            ts_dt = _parse_verified_utc(row["ts"])
            if run_start is None:
                run_start = ts_dt
                run_last = ts_dt
                run_count = 1
            elif run_last is not None and (ts_dt - run_last) == step:
                run_last = ts_dt
                run_count += 1
            else:
                _flush_run()
                run_start = ts_dt
                run_last = ts_dt
                run_count = 1

    _flush_run()
    return incidents


def _build_site_incident(
    *,
    site_id: str,
    cluster: str,
    start_dt: datetime,
    end_dt: datetime,
    constituents: list[CellIncident],
    site_windows: list[tuple[MaintenanceWindow, datetime, datetime]],
) -> SiteIncident:
    start_utc = _format_utc(start_dt)
    end_utc = _format_utc(end_dt)
    duration_minutes = int((end_dt - start_dt).total_seconds() // 60)
    affected_cells = tuple(sorted({c.cell_id for c in constituents}))

    matching_ticket: str | None = None
    for mw, mw_start, mw_end in site_windows:
        if mw_start <= start_dt and end_dt <= mw_end:
            matching_ticket = mw.ticket
            break

    classification = "planned" if matching_ticket is not None else "unplanned"
    incident_id = (
        f"INC-{site_id}-{start_dt.strftime('%Y%m%dT%H%MZ')}-{end_dt.strftime('%Y%m%dT%H%MZ')}"
    )

    return SiteIncident(
        incident_id=incident_id,
        site_id=site_id,
        cluster=cluster,
        start_utc=start_utc,
        end_utc=end_utc,
        duration_minutes=duration_minutes,
        affected_cell_ids=affected_cells,
        affected_cell_count=len(affected_cells),
        classification=classification,
        maintenance_ticket=matching_ticket,
        constituent_incidents=tuple(constituents),
    )


def merge_and_classify_incidents(
    cell_incidents: list[CellIncident],
    maintenance_by_site: dict[str, list[tuple[MaintenanceWindow, datetime, datetime]]],
) -> list[SiteIncident]:
    """Merge strictly overlapping cell incidents per site and classify against maintenance."""
    grouped: dict[str, list[tuple[datetime, datetime, CellIncident]]] = defaultdict(list)
    for ci in cell_incidents:
        grouped[ci.site_id].append(
            (_parse_verified_utc(ci.start_utc), _parse_verified_utc(ci.end_utc), ci)
        )

    site_incidents: list[SiteIncident] = []
    for site_id in sorted(grouped):
        items = sorted(grouped[site_id], key=lambda x: (x[0], x[1], x[2].cell_id))
        site_windows = maintenance_by_site.get(site_id, [])

        cur_start, cur_end, first_ci = items[0]
        cur_cluster = first_ci.cluster
        cur_constituents: list[CellIncident] = [first_ci]

        for start_dt, end_dt, ci in items[1:]:
            # Half-open [start, end): strictly overlapping iff start_dt < cur_end.
            # Adjacent intervals (start_dt == cur_end) are NOT merged.
            if start_dt < cur_end:
                if end_dt > cur_end:
                    cur_end = end_dt
                cur_constituents.append(ci)
            else:
                site_incidents.append(
                    _build_site_incident(
                        site_id=site_id,
                        cluster=cur_cluster,
                        start_dt=cur_start,
                        end_dt=cur_end,
                        constituents=cur_constituents,
                        site_windows=site_windows,
                    )
                )
                cur_start = start_dt
                cur_end = end_dt
                cur_cluster = ci.cluster
                cur_constituents = [ci]

        site_incidents.append(
            _build_site_incident(
                site_id=site_id,
                cluster=cur_cluster,
                start_dt=cur_start,
                end_dt=cur_end,
                constituents=cur_constituents,
                site_windows=site_windows,
            )
        )

    site_incidents.sort(key=lambda inc: (inc.start_utc, inc.site_id))
    return site_incidents


def detect_incidents(
    conn: sqlite3.Connection,
    *,
    interval_seconds: int = 300,
    down_avail_sec_threshold: int = 0,
    min_consecutive_intervals: int = 2,
) -> IncidentReport:
    """Run full cell-outage detection, site merging, and maintenance classification."""
    maint_by_site = load_verified_maintenance_windows(conn)
    cell_incidents = detect_cell_incidents(
        conn,
        interval_seconds=interval_seconds,
        down_avail_sec_threshold=down_avail_sec_threshold,
        min_consecutive_intervals=min_consecutive_intervals,
    )
    site_incidents = merge_and_classify_incidents(cell_incidents, maint_by_site)
    planned_count = sum(1 for i in site_incidents if i.classification == "planned")
    unplanned_count = sum(1 for i in site_incidents if i.classification == "unplanned")

    return IncidentReport(
        cell_incidents=cell_incidents,
        site_incidents=site_incidents,
        total_cell_incidents=len(cell_incidents),
        total_site_incidents=len(site_incidents),
        planned_count=planned_count,
        unplanned_count=unplanned_count,
    )

