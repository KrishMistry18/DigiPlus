"""Traffic calculation (R3 / A2) using chronological counter deltas in SQLite."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Iterator

TRAFFIC_CTE_SQL = """
WITH ordered_readings AS (
    SELECT
        k.cell_id,
        c.site_id,
        c.cluster,
        c.vendor,
        c.status,
        c.decommissioned_at,
        k.ts,
        k.dl_bytes_total,
        LAG(k.dl_bytes_total) OVER (
            PARTITION BY k.cell_id
            ORDER BY k.ts
        ) AS prev_dl_bytes,
        k.prb_util_pct,
        k.rrc_conn,
        k.drop_calls,
        k.call_attempts,
        k.avail_sec
    FROM kpi_readings k
    JOIN cells c ON c.cell_id = k.cell_id
),
reading_traffic AS (
    SELECT
        cell_id,
        site_id,
        cluster,
        vendor,
        status,
        decommissioned_at,
        ts,
        dl_bytes_total,
        prev_dl_bytes,
        CASE
            WHEN prev_dl_bytes IS NULL THEN 0
            WHEN dl_bytes_total >= prev_dl_bytes THEN dl_bytes_total - prev_dl_bytes
            ELSE dl_bytes_total
        END AS delta_bytes,
        CASE
            WHEN prev_dl_bytes IS NOT NULL AND dl_bytes_total < prev_dl_bytes THEN 1
            ELSE 0
        END AS is_counter_reset,
        prb_util_pct,
        rrc_conn,
        drop_calls,
        call_attempts,
        avail_sec
    FROM ordered_readings
)
"""


@dataclass(frozen=True, slots=True)
class TrafficSummary:
    """Network-wide traffic totals (A2)."""

    total_bytes: int
    total_gb: float
    total_gb_rounded: float
    reading_count: int
    reset_count: int


@dataclass(frozen=True, slots=True)
class ReadingTraffic:
    """Per-reading traffic and KPI observation."""

    cell_id: str
    site_id: str
    cluster: str
    vendor: str
    decommissioned_at: str | None
    ts: str
    dl_bytes_total: int
    delta_bytes: int
    is_counter_reset: bool
    prb_util_pct: float | None
    rrc_conn: int
    drop_calls: int
    call_attempts: int
    avail_sec: int


@dataclass(frozen=True, slots=True)
class TrafficGroupRow:
    """Aggregated traffic row for a grouping dimension (hour, day, cell, site, vendor)."""

    key: str
    total_bytes: int
    total_gb: float
    reading_count: int
    reset_count: int


def calculate_traffic_summary(
    conn: sqlite3.Connection,
    *,
    bytes_per_gb: int = 1_000_000_000,
) -> TrafficSummary:
    """Compute total network traffic across all deduplicated readings in integer bytes."""
    if bytes_per_gb <= 0:
        raise ValueError(f"bytes_per_gb must be positive, got {bytes_per_gb}")

    row = conn.execute(
        f"""
        {TRAFFIC_CTE_SQL}
        SELECT
            COALESCE(SUM(delta_bytes), 0) AS total_bytes,
            COUNT(*) AS reading_count,
            COALESCE(SUM(is_counter_reset), 0) AS reset_count
        FROM reading_traffic;
        """
    ).fetchone()

    total_bytes = int(row["total_bytes"])
    total_gb = total_bytes / bytes_per_gb
    return TrafficSummary(
        total_bytes=total_bytes,
        total_gb=total_gb,
        total_gb_rounded=round(total_gb, 2),
        reading_count=int(row["reading_count"]),
        reset_count=int(row["reset_count"]),
    )


def iter_reading_traffic(
    conn: sqlite3.Connection,
    *,
    chunk_size: int = 10_000,
) -> Iterator[ReadingTraffic]:
    """Stream per-reading traffic ordered by (cell_id, ts) in bounded memory."""
    cursor = conn.execute(
        f"""
        {TRAFFIC_CTE_SQL}
        SELECT
            cell_id, site_id, cluster, vendor, decommissioned_at, ts,
            dl_bytes_total, delta_bytes, is_counter_reset,
            prb_util_pct, rrc_conn, drop_calls, call_attempts, avail_sec
        FROM reading_traffic
        ORDER BY cell_id, ts;
        """
    )
    while True:
        batch = cursor.fetchmany(chunk_size)
        if not batch:
            break
        for r in batch:
            yield ReadingTraffic(
                cell_id=r["cell_id"],
                site_id=r["site_id"],
                cluster=r["cluster"],
                vendor=r["vendor"],
                decommissioned_at=r["decommissioned_at"],
                ts=r["ts"],
                dl_bytes_total=int(r["dl_bytes_total"]),
                delta_bytes=int(r["delta_bytes"]),
                is_counter_reset=bool(r["is_counter_reset"]),
                prb_util_pct=r["prb_util_pct"],
                rrc_conn=int(r["rrc_conn"]),
                drop_calls=int(r["drop_calls"]),
                call_attempts=int(r["call_attempts"]),
                avail_sec=int(r["avail_sec"]),
            )


def _query_grouped_traffic(
    conn: sqlite3.Connection,
    group_expr: str,
    *,
    bytes_per_gb: int = 1_000_000_000,
    order_by_key: bool = True,
) -> list[TrafficGroupRow]:
    order_clause = "ORDER BY group_key ASC" if order_by_key else "ORDER BY total_bytes DESC, group_key ASC"
    rows = conn.execute(
        f"""
        {TRAFFIC_CTE_SQL}
        SELECT
            {group_expr} AS group_key,
            COALESCE(SUM(delta_bytes), 0) AS total_bytes,
            COUNT(*) AS reading_count,
            COALESCE(SUM(is_counter_reset), 0) AS reset_count
        FROM reading_traffic
        GROUP BY group_key
        {order_clause};
        """
    ).fetchall()

    return [
        TrafficGroupRow(
            key=str(r["group_key"]),
            total_bytes=int(r["total_bytes"]),
            total_gb=int(r["total_bytes"]) / bytes_per_gb,
            reading_count=int(r["reading_count"]),
            reset_count=int(r["reset_count"]),
        )
        for r in rows
    ]


def get_traffic_by_hour(
    conn: sqlite3.Connection, *, bytes_per_gb: int = 1_000_000_000
) -> list[TrafficGroupRow]:
    """Aggregate network traffic by UTC hour (YYYY-MM-DDTHH:00:00Z)."""
    return _query_grouped_traffic(
        conn, "substr(ts, 1, 13) || ':00:00Z'", bytes_per_gb=bytes_per_gb, order_by_key=True
    )


def get_traffic_by_day(
    conn: sqlite3.Connection, *, bytes_per_gb: int = 1_000_000_000
) -> list[TrafficGroupRow]:
    """Aggregate network traffic by UTC date (YYYY-MM-DD)."""
    return _query_grouped_traffic(
        conn, "substr(ts, 1, 10)", bytes_per_gb=bytes_per_gb, order_by_key=True
    )


def get_traffic_by_cell(
    conn: sqlite3.Connection, *, bytes_per_gb: int = 1_000_000_000
) -> list[TrafficGroupRow]:
    """Aggregate traffic per cell."""
    return _query_grouped_traffic(
        conn, "cell_id", bytes_per_gb=bytes_per_gb, order_by_key=False
    )


def get_traffic_by_site(
    conn: sqlite3.Connection, *, bytes_per_gb: int = 1_000_000_000
) -> list[TrafficGroupRow]:
    """Aggregate traffic per site."""
    return _query_grouped_traffic(
        conn, "site_id", bytes_per_gb=bytes_per_gb, order_by_key=False
    )


def get_traffic_by_vendor(
    conn: sqlite3.Connection, *, bytes_per_gb: int = 1_000_000_000
) -> list[TrafficGroupRow]:
    """Aggregate traffic per vendor."""
    return _query_grouped_traffic(
        conn, "vendor", bytes_per_gb=bytes_per_gb, order_by_key=False
    )

