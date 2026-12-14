"""Network analytics aggregation (A1-A5), PRB summary (A4), and CLI entry point."""

from __future__ import annotations

import argparse
import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from src.config import AppConfig, configure_logging
from src.db import connect_db, count_clean_readings
from src.incidents import IncidentReport, detect_incidents
from src.sleeping_cells import SleepingCellReport, detect_sleeping_cells
from src.traffic import TrafficSummary, calculate_traffic_summary

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class VendorPrbSummary:
    """Normalized PRB utilization summary for a single vendor."""

    vendor: str
    cell_count: int
    valid_count: int
    null_count: int
    min_pct: float | None
    max_pct: float | None
    mean_pct: float | None


@dataclass(frozen=True, slots=True)
class PrbSummary:
    """Network-wide normalized PRB utilization metrics (A4)."""

    mean_prb_pct: float
    mean_prb_rounded: float
    valid_count: int
    null_count: int
    vendor_summaries: list[VendorPrbSummary]


@dataclass(frozen=True, slots=True)
class NetworkAnalyticsSummary:
    """Complete Phase 2 analytics bundle for CLI and Streamlit dashboard."""

    clean_readings_count: int  # A1
    traffic: TrafficSummary  # A2
    incidents: IncidentReport  # A3
    prb: PrbSummary  # A4
    sleeping_cells: SleepingCellReport  # A5


def compute_prb_summary(conn: sqlite3.Connection) -> PrbSummary:
    """Compute arithmetic mean of normalized PRB across all clean non-NULL readings (A4)."""
    agg = conn.execute(
        """
        SELECT
            AVG(prb_util_pct) AS mean_prb,
            COUNT(prb_util_pct) AS valid_count,
            SUM(CASE WHEN prb_util_pct IS NULL THEN 1 ELSE 0 END) AS null_count
        FROM kpi_readings;
        """
    ).fetchone()

    valid_count = int(agg["valid_count"] or 0)
    null_count = int(agg["null_count"] or 0)
    mean_prb = float(agg["mean_prb"]) if agg["mean_prb"] is not None else 0.0

    vendor_rows = conn.execute(
        """
        SELECT
            c.vendor AS vendor,
            COUNT(DISTINCT k.cell_id) AS cell_count,
            COUNT(k.prb_util_pct) AS valid_count,
            SUM(CASE WHEN k.prb_util_pct IS NULL THEN 1 ELSE 0 END) AS null_count,
            MIN(k.prb_util_pct) AS min_pct,
            MAX(k.prb_util_pct) AS max_pct,
            AVG(k.prb_util_pct) AS mean_pct
        FROM kpi_readings k
        JOIN cells c ON c.cell_id = k.cell_id
        GROUP BY c.vendor
        ORDER BY c.vendor ASC;
        """
    ).fetchall()

    vendor_summaries = [
        VendorPrbSummary(
            vendor=str(r["vendor"]),
            cell_count=int(r["cell_count"]),
            valid_count=int(r["valid_count"] or 0),
            null_count=int(r["null_count"] or 0),
            min_pct=float(r["min_pct"]) if r["min_pct"] is not None else None,
            max_pct=float(r["max_pct"]) if r["max_pct"] is not None else None,
            mean_pct=float(r["mean_pct"]) if r["mean_pct"] is not None else None,
        )
        for r in vendor_rows
    ]

    return PrbSummary(
        mean_prb_pct=mean_prb,
        mean_prb_rounded=round(mean_prb, 2),
        valid_count=valid_count,
        null_count=null_count,
        vendor_summaries=vendor_summaries,
    )


def run_analytics(config: AppConfig) -> NetworkAnalyticsSummary:
    """Execute all analytics directly against the existing SQLite database."""
    if not config.db_path.exists():
        raise FileNotFoundError(
            f"SQLite database not found: {config.db_path}. Run python -m src.ingest first."
        )

    conn = connect_db(config.db_path)
    try:
        clean_count = count_clean_readings(conn)
        traffic_summary = calculate_traffic_summary(
            conn, bytes_per_gb=config.bytes_per_gb
        )
        incident_report = detect_incidents(
            conn,
            interval_seconds=config.interval_seconds,
            down_avail_sec_threshold=config.down_avail_sec_threshold,
            min_consecutive_intervals=config.min_incident_consecutive_intervals,
        )
        prb_summary = compute_prb_summary(conn)
        sleeping_report = detect_sleeping_cells(
            conn,
            sc_cfg=config.sleeping_cell,
            interval_seconds=config.interval_seconds,
            bytes_per_gb=config.bytes_per_gb,
        )
        return NetworkAnalyticsSummary(
            clean_readings_count=clean_count,
            traffic=traffic_summary,
            incidents=incident_report,
            prb=prb_summary,
            sleeping_cells=sleeping_report,
        )
    finally:
        conn.close()


def print_analytics_report(summary: NetworkAnalyticsSummary) -> None:
    """Print formatted A1-A5 answers and supporting evidence."""
    print("\n=== Night Shift Handover — Analytics Summary ===")
    print(f"A1 (Clean readings)          : {summary.clean_readings_count}")
    print(
        f"A2 (Total traffic, GB)       : {summary.traffic.total_gb_rounded:.2f} "
        f"(exact bytes={summary.traffic.total_bytes:,}, resets={summary.traffic.reset_count})"
    )
    print(
        f"A3 (Unplanned incidents)     : {summary.incidents.unplanned_count} "
        f"(total site={summary.incidents.total_site_incidents}, "
        f"planned={summary.incidents.planned_count}, "
        f"cell-level={summary.incidents.total_cell_incidents})"
    )
    print(
        f"A4 (Mean normalized PRB, %)  : {summary.prb.mean_prb_rounded:.2f} "
        f"(exact={summary.prb.mean_prb_pct:.6f}, valid={summary.prb.valid_count:,}, "
        f"null={summary.prb.null_count:,})"
    )
    print(
        f"A5 (Sleeping cell IDs)       : {summary.sleeping_cells.sleeping_cell_ids_csv or '(none)'}"
    )

    print("\n--- Vendor Normalized PRB Summary ---")
    for v in summary.prb.vendor_summaries:
        mean_str = f"{v.mean_pct:.2f}%" if v.mean_pct is not None else "N/A"
        print(
            f"  {v.vendor:7s}: cells={v.cell_count:3d}, valid={v.valid_count:6d}, "
            f"null={v.null_count:4d}, min={v.min_pct}, max={v.max_pct}, mean={mean_str}"
        )

    print("\n--- Incident Breakdown ---")
    print(
        f"  Cell-level incidents : {summary.incidents.total_cell_incidents}\n"
        f"  Merged site incidents: {summary.incidents.total_site_incidents}\n"
        f"  Planned              : {summary.incidents.planned_count}\n"
        f"  Unplanned (A3)       : {summary.incidents.unplanned_count}"
    )

    print("\n--- Sleeping-Cell High-Confidence Suspects ---")
    if not summary.sleeping_cells.high_confidence:
        print("  (none)")
    for c in summary.sleeping_cells.high_confidence:
        b_prb = f"{c.baseline_avg_prb:.2f}%" if c.baseline_avg_prb is not None else "N/A"
        a_prb = f"{c.actual_avg_prb:.2f}%" if c.actual_avg_prb is not None else "N/A"
        print(
            f"  {c.cell_id} (site={c.site_id}, vendor={c.vendor}): "
            f"{c.start_utc}..{c.end_utc} ({c.duration_minutes}m, avail={c.availability_pct:.1f}%) | "
            f"D1={c.baseline_gb:.2f}GB (RRC={c.baseline_rrc_conn}, calls={c.baseline_call_attempts}, PRB={b_prb}) | "
            f"D2={c.actual_gb:.2f}GB (RRC={c.actual_rrc_conn}, calls={c.actual_call_attempts}, PRB={a_prb})"
        )
        print(f"    Rationale: {c.detection_rationale}")

    print("\n--- Sleeping-Cell Borderline Candidates ---")
    if not summary.sleeping_cells.borderline:
        print("  (none)")
    for c in summary.sleeping_cells.borderline:
        print(
            f"  {c.cell_id} (site={c.site_id}): {c.start_utc}..{c.end_utc} "
            f"({c.duration_minutes}m) D1={c.baseline_gb:.2f}GB D2={c.actual_gb:.2f}GB"
        )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Night Shift Handover — Run analytics on existing SQLite DB."
    )
    parser.add_argument("--db-path", type=Path, default=Path("night_shift.db"))
    parser.add_argument(
        "--min-down-intervals",
        type=int,
        default=None,
        help="Override consecutive avail_sec=0 interval threshold (default from AppConfig=3).",
    )
    return parser


def main() -> None:
    configure_logging()
    args = _build_arg_parser().parse_args()
    if args.min_down_intervals is not None:
        if args.min_down_intervals < 1:
            raise ValueError("--min-down-intervals must be >= 1")
        cfg = AppConfig(
            db_path=args.db_path,
            min_incident_consecutive_intervals=args.min_down_intervals,
        )
    else:
        cfg = AppConfig(db_path=args.db_path)
    summary = run_analytics(cfg)
    print_analytics_report(summary)


if __name__ == "__main__":
    main()

