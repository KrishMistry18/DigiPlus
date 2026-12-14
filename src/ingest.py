"""Streaming KPI ingestion, multiprocessing parsing, and R1 deduplication."""

from __future__ import annotations

import argparse
import csv
import logging
import time
from concurrent.futures import (
    ALL_COMPLETED,
    FIRST_COMPLETED,
    Future,
    ProcessPoolExecutor,
    wait,
)
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import AppConfig, IST_TIMEZONE, configure_logging
from src.db import (
    connect_db,
    count_clean_readings,
    init_schema,
    record_ingest_run,
    reset_database,
    upsert_cells,
    upsert_kpi_batch,
    upsert_maintenance_windows,
)

logger = logging.getLogger(__name__)

# Process-local state initialized once per worker process to avoid repeated pickling.
_WORKER_VENDOR_MAP: dict[str, str] = {}
_WORKER_PRB_SCALE: dict[str, float] = {}

KpiRowTuple = tuple[
    str, str, int, int, float | None, float | None, int, int, int, int
]


@dataclass(frozen=True, slots=True)
class VendorProfile:
    """Aggregated streaming profile for a vendor's raw prb_util values."""

    vendor: str
    total_rows: int
    empty_rows: int
    non_empty_rows: int
    min_raw: float | None
    max_raw: float | None
    mean_raw: float | None
    gt_1_count: int
    gt_100_count: int
    lt_0_count: int
    inferred_unit: str


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """Summary metrics produced by an ingestion run."""

    raw_rows: int
    clean_rows: int
    duplicate_rows: int
    net_new_rows: int
    elapsed_sec: float
    rows_per_sec: float
    workers: int
    batch_size: int
    vendor_profiles: dict[str, VendorProfile]


def parse_utc_timestamp(ts_str: str) -> str:
    """Parse an ISO-8601 timestamp with timezone/Z and normalize to UTC ISO string."""
    raw = ts_str.strip()
    if not raw:
        raise ValueError("Empty UTC timestamp")
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp missing timezone info: {ts_str!r}")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ist_to_utc(ts_str: str) -> str:
    """Parse an IST local timestamp (R6) and convert it to UTC ISO string."""
    raw = ts_str.strip()
    if not raw:
        raise ValueError("Empty IST timestamp")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST_TIMEZONE)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_cells_metadata(
    cells_csv: Path,
) -> tuple[list[tuple[str, str, str, str, int, str, str | None]], dict[str, str]]:
    """Stream cells.csv into DB row tuples and a cell_id -> vendor lookup map."""
    if not cells_csv.exists():
        raise FileNotFoundError(f"Cells metadata CSV not found: {cells_csv}")

    rows: list[tuple[str, str, str, str, int, str, str | None]] = []
    vendor_map: dict[str, str] = {}

    with cells_csv.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for rec in reader:
            cell_id = rec["cell_id"].strip()
            site_id = rec["site_id"].strip()
            cluster = rec["cluster"].strip()
            vendor = rec["vendor"].strip()
            band_mhz = int(rec["band_mhz"])
            status = rec["status"].strip()
            decomm_raw = (rec.get("decommissioned_at") or "").strip()
            decomm_utc = parse_utc_timestamp(decomm_raw) if decomm_raw else None

            rows.append(
                (cell_id, site_id, cluster, vendor, band_mhz, status, decomm_utc)
            )
            vendor_map[cell_id] = vendor

    return rows, vendor_map


def load_maintenance_metadata(
    maintenance_csv: Path,
) -> list[tuple[str, str, str, str, str, str, str]]:
    """Stream maintenance.csv and convert IST windows to UTC (R6)."""
    if not maintenance_csv.exists():
        raise FileNotFoundError(
            f"Maintenance windows CSV not found: {maintenance_csv}"
        )

    rows: list[tuple[str, str, str, str, str, str, str]] = []
    with maintenance_csv.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for rec in reader:
            ticket = rec["ticket"].strip()
            site_id = rec["site_id"].strip()
            activity = rec["activity"].strip()
            start_ist = rec["start_ist"].strip()
            end_ist = rec["end_ist"].strip()
            start_utc = parse_ist_to_utc(start_ist)
            end_utc = parse_ist_to_utc(end_ist)
            rows.append(
                (ticket, site_id, activity, start_ist, end_ist, start_utc, end_utc)
            )
    return rows


def init_worker(vendor_map: dict[str, str], vendor_prb_scale: dict[str, float]) -> None:
    """Initialize process-local lookup maps for a multiprocessing worker."""
    global _WORKER_VENDOR_MAP, _WORKER_PRB_SCALE
    _WORKER_VENDOR_MAP = vendor_map
    _WORKER_PRB_SCALE = vendor_prb_scale


def _empty_vendor_acc() -> dict[str, Any]:
    return {
        "total": 0,
        "empty": 0,
        "sum_raw": 0.0,
        "min_raw": None,
        "max_raw": None,
        "gt_1": 0,
        "gt_100": 0,
        "lt_0": 0,
    }


def parse_kpi_batch(
    batch: list[dict[str, str]],
) -> tuple[list[KpiRowTuple], dict[str, dict[str, Any]]]:
    """Parse, validate, and normalize a bounded batch of raw KPI CSV rows."""
    parsed: list[KpiRowTuple] = []
    stats: dict[str, dict[str, Any]] = {}

    for rec in batch:
        cell_id = rec["cell_id"].strip()
        vendor = _WORKER_VENDOR_MAP.get(cell_id)
        if vendor is None:
            raise ValueError(f"Unknown cell_id {cell_id!r} absent from cells metadata")

        scale = _WORKER_PRB_SCALE.get(vendor)
        if scale is None:
            raise ValueError(f"No PRB scale configured for vendor {vendor!r}")

        ts_utc = parse_utc_timestamp(rec["ts"])
        ingest_seq = int(rec["ingest_seq"])
        dl_bytes_total = int(rec["dl_bytes_total"])
        rrc_conn = int(rec["rrc_conn"])
        drop_calls = int(rec["drop_calls"])
        call_attempts = int(rec["call_attempts"])
        avail_sec = int(rec["avail_sec"])

        prb_str = (rec.get("prb_util") or "").strip()
        vstat = stats.setdefault(vendor, _empty_vendor_acc())
        vstat["total"] += 1

        if prb_str == "":
            prb_raw: float | None = None
            prb_pct: float | None = None
            vstat["empty"] += 1
        else:
            prb_raw = float(prb_str)
            prb_pct = prb_raw * scale
            if not (0.0 <= prb_pct <= 100.0):
                raise ValueError(
                    f"Normalized prb_util out of [0, 100]: cell={cell_id} "
                    f"vendor={vendor} raw={prb_raw} pct={prb_pct}"
                )
            vstat["sum_raw"] += prb_raw
            vstat["min_raw"] = (
                prb_raw if vstat["min_raw"] is None else min(vstat["min_raw"], prb_raw)
            )
            vstat["max_raw"] = (
                prb_raw if vstat["max_raw"] is None else max(vstat["max_raw"], prb_raw)
            )
            if prb_raw > 1.0:
                vstat["gt_1"] += 1
            if prb_raw > 100.0:
                vstat["gt_100"] += 1
            if prb_raw < 0.0:
                vstat["lt_0"] += 1

        parsed.append(
            (
                cell_id,
                ts_utc,
                ingest_seq,
                dl_bytes_total,
                prb_raw,
                prb_pct,
                rrc_conn,
                drop_calls,
                call_attempts,
                avail_sec,
            )
        )

    return parsed, stats


def _merge_vendor_stats(
    acc: dict[str, dict[str, Any]],
    batch_stats: dict[str, dict[str, Any]],
) -> None:
    for vendor, bs in batch_stats.items():
        cur = acc.setdefault(vendor, _empty_vendor_acc())
        cur["total"] += bs["total"]
        cur["empty"] += bs["empty"]
        cur["sum_raw"] += bs["sum_raw"]
        if bs["min_raw"] is not None:
            cur["min_raw"] = (
                bs["min_raw"]
                if cur["min_raw"] is None
                else min(cur["min_raw"], bs["min_raw"])
            )
        if bs["max_raw"] is not None:
            cur["max_raw"] = (
                bs["max_raw"]
                if cur["max_raw"] is None
                else max(cur["max_raw"], bs["max_raw"])
            )
        cur["gt_1"] += bs["gt_1"]
        cur["gt_100"] += bs["gt_100"]
        cur["lt_0"] += bs["lt_0"]


def _build_vendor_profiles(acc: dict[str, dict[str, Any]]) -> dict[str, VendorProfile]:
    profiles: dict[str, VendorProfile] = {}
    for vendor, s in sorted(acc.items()):
        non_empty = s["total"] - s["empty"]
        mean_raw = (s["sum_raw"] / non_empty) if non_empty > 0 else None
        inferred = "percentage (0-100)" if s["gt_1"] > 0 else "ratio (0-1)"
        profiles[vendor] = VendorProfile(
            vendor=vendor,
            total_rows=s["total"],
            empty_rows=s["empty"],
            non_empty_rows=non_empty,
            min_raw=s["min_raw"],
            max_raw=s["max_raw"],
            mean_raw=mean_raw,
            gt_1_count=s["gt_1"],
            gt_100_count=s["gt_100"],
            lt_0_count=s["lt_0"],
            inferred_unit=inferred,
        )
    return profiles


def run_ingestion(config: AppConfig, *, reset: bool = False) -> IngestionResult:
    """Stream KPI CSV using bounded batches and multiprocessing into SQLite."""
    if config.workers < 1:
        raise ValueError(f"workers must be >= 1, got {config.workers}")
    if config.batch_size < 1:
        raise ValueError(f"batch_size must be >= 1, got {config.batch_size}")
    if config.max_in_flight < 1:
        raise ValueError(f"max_in_flight must be >= 1, got {config.max_in_flight}")
    if not config.kpi_csv.exists():
        raise FileNotFoundError(f"KPI CSV not found: {config.kpi_csv}")

    started_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t0 = time.perf_counter()

    if reset:
        reset_database(config.db_path)

    cells_rows, vendor_map = load_cells_metadata(config.cells_csv)
    maint_rows = load_maintenance_metadata(config.maintenance_csv)

    conn = connect_db(config.db_path)
    raw_rows = 0
    vendor_acc: dict[str, dict[str, Any]] = {}

    try:
        init_schema(conn)
        upsert_cells(conn, cells_rows)
        upsert_maintenance_windows(conn, maint_rows)
        prior_clean_rows = count_clean_readings(conn)

        logger.info(
            "Starting ingestion db=%s workers=%d batch_size=%d max_in_flight=%d",
            config.db_path,
            config.workers,
            config.batch_size,
            config.max_in_flight,
        )

        with ProcessPoolExecutor(
            max_workers=config.workers,
            initializer=init_worker,
            initargs=(vendor_map, config.vendor_prb_scale),
        ) as executor:
            in_flight: set[Future[tuple[list[KpiRowTuple], dict[str, dict[str, Any]]]]] = set()

            def _drain_completed(wait_all: bool = False) -> None:
                nonlocal in_flight
                if not in_flight:
                    return
                return_when = FIRST_COMPLETED if not wait_all else ALL_COMPLETED
                done, pending = wait(in_flight, return_when=return_when)
                in_flight = set(pending)
                for fut in done:
                    parsed_rows, batch_stats = fut.result()
                    _merge_vendor_stats(vendor_acc, batch_stats)
                    upsert_kpi_batch(conn, parsed_rows)

            try:
                batch: list[dict[str, str]] = []
                with config.kpi_csv.open("r", newline="", encoding="utf-8") as handle:
                    reader = csv.DictReader(handle)
                    for row in reader:
                        raw_rows += 1
                        batch.append(row)
                        if len(batch) >= config.batch_size:
                            in_flight.add(executor.submit(parse_kpi_batch, batch))
                            batch = []
                            if len(in_flight) >= config.max_in_flight:
                                _drain_completed(wait_all=False)

                if batch:
                    in_flight.add(executor.submit(parse_kpi_batch, batch))

                while in_flight:
                    _drain_completed(wait_all=True)
            except Exception:
                for fut in in_flight:
                    fut.cancel()
                raise

        clean_rows = count_clean_readings(conn)
        net_new_rows = clean_rows - prior_clean_rows
        duplicate_rows = raw_rows - net_new_rows
        elapsed_sec = time.perf_counter() - t0
        rows_per_sec = (raw_rows / elapsed_sec) if elapsed_sec > 0 else 0.0
        finished_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        record_ingest_run(
            conn,
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            workers=config.workers,
            batch_size=config.batch_size,
            raw_rows=raw_rows,
            clean_rows=clean_rows,
            duplicate_rows=duplicate_rows,
            elapsed_sec=elapsed_sec,
            rows_per_sec=rows_per_sec,
        )

        logger.info(
            "Completed ingestion raw_rows=%d clean_rows=%d duplicates=%d elapsed=%.3fs throughput=%.1f rows/s",
            raw_rows,
            clean_rows,
            duplicate_rows,
            elapsed_sec,
            rows_per_sec,
        )

        return IngestionResult(
            raw_rows=raw_rows,
            clean_rows=clean_rows,
            duplicate_rows=duplicate_rows,
            net_new_rows=net_new_rows,
            elapsed_sec=elapsed_sec,
            rows_per_sec=rows_per_sec,
            workers=config.workers,
            batch_size=config.batch_size,
            vendor_profiles=_build_vendor_profiles(vendor_acc),
        )
    finally:
        conn.close()


def print_summary(result: IngestionResult, label: str = "Ingestion Summary") -> None:
    """Print human-readable Phase 1 metrics and vendor profiling evidence."""
    print(f"\n=== {label} ===")
    print(f"Workers         : {result.workers} (batch_size={result.batch_size})")
    print(f"Raw row count   : {result.raw_rows}")
    print(f"Clean rows (A1) : {result.clean_rows}")
    print(f"Duplicate rows  : {result.duplicate_rows}")
    print(f"Elapsed time    : {result.elapsed_sec:.3f} s")
    print(f"Throughput      : {result.rows_per_sec:,.1f} rows/s")
    print("Vendor PRB Profiling (raw stream):")
    for vendor, p in result.vendor_profiles.items():
        mean_str = f"{p.mean_raw:.4f}" if p.mean_raw is not None else "N/A"
        print(
            f"  - {vendor:7s}: total={p.total_rows:6d}, empty={p.empty_rows:3d}, "
            f"min={p.min_raw}, max={p.max_raw}, mean={mean_str}, "
            f"gt_1={p.gt_1_count:6d}, inferred={p.inferred_unit}"
        )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Night Shift Handover — Phase 1 streaming KPI ingestion."
    )
    parser.add_argument("--kpi-csv", type=Path, default=Path("data/kpi_5min.csv"))
    parser.add_argument("--cells-csv", type=Path, default=Path("data/cells.csv"))
    parser.add_argument(
        "--maintenance-csv", type=Path, default=Path("data/maintenance.csv")
    )
    parser.add_argument("--db-path", type=Path, default=Path("night_shift.db"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=10_000)
    parser.add_argument("--max-in-flight", type=int, default=8)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Reset existing SQLite database before ingesting.",
    )
    parser.add_argument(
        "--benchmark",
        action="store_true",
        help="Benchmark fresh ingestion with 1 worker and 4 workers.",
    )
    return parser


def main() -> None:
    configure_logging()
    args = _build_arg_parser().parse_args()

    if args.benchmark:
        results: list[IngestionResult] = []
        recorded_runs: list[tuple[Any, ...]] = []
        for worker_count in (1, 4):
            cfg = AppConfig(
                kpi_csv=args.kpi_csv,
                cells_csv=args.cells_csv,
                maintenance_csv=args.maintenance_csv,
                db_path=args.db_path,
                workers=worker_count,
                batch_size=args.batch_size,
                max_in_flight=args.max_in_flight,
            )
            res = run_ingestion(cfg, reset=True)
            results.append(res)
            conn = connect_db(args.db_path)
            try:
                row = conn.execute(
                    """
                    SELECT started_at_utc, finished_at_utc, workers, batch_size,
                           raw_rows, clean_rows, duplicate_rows, elapsed_sec, rows_per_sec
                    FROM ingest_runs
                    ORDER BY run_id DESC
                    LIMIT 1;
                    """
                ).fetchone()
                if row is not None:
                    recorded_runs.append(tuple(row))
            finally:
                conn.close()
            print_summary(res, label=f"Benchmark ({worker_count} worker(s))")

        # Preserve both fresh-DB runs chronologically in ingest_runs after resetting for pass 2.
        if len(recorded_runs) > 1:
            conn = connect_db(args.db_path)
            try:
                with conn:
                    conn.execute("DELETE FROM ingest_runs;")
                    conn.executemany(
                        """
                        INSERT INTO ingest_runs (
                            started_at_utc, finished_at_utc, workers, batch_size,
                            raw_rows, clean_rows, duplicate_rows, elapsed_sec, rows_per_sec
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        recorded_runs,
                    )
            finally:
                conn.close()

        print("\n=== Benchmark Comparison ===")
        for res in results:
            print(
                f"workers={res.workers}: elapsed={res.elapsed_sec:.3f}s, "
                f"throughput={res.rows_per_sec:,.1f} rows/s, A1={res.clean_rows}"
            )
    else:
        cfg = AppConfig(
            kpi_csv=args.kpi_csv,
            cells_csv=args.cells_csv,
            maintenance_csv=args.maintenance_csv,
            db_path=args.db_path,
            workers=args.workers,
            batch_size=args.batch_size,
            max_in_flight=args.max_in_flight,
        )
        res = run_ingestion(cfg, reset=args.reset)
        print_summary(res)


if __name__ == "__main__":
    main()
