"""Synthetic unit tests for R3 / A2 traffic calculation."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.config import AppConfig
from src.db import connect_db, init_schema, upsert_cells, upsert_kpi_batch
from src.ingest import run_ingestion
from src.traffic import (
    calculate_traffic_summary,
    get_traffic_by_cell,
    get_traffic_by_day,
    get_traffic_by_hour,
    get_traffic_by_site,
    get_traffic_by_vendor,
)


def _seed_cells(db_path: Path) -> None:
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [
                ("C1-1", "S1", "CL-01", "ALPHA", 700, "active", None),
                ("C2-1", "S2", "CL-01", "CHARLIE", 1800, "active", None),
            ],
        )
    finally:
        conn.close()


def test_traffic_first_reading_increments_resets_missing_and_midnight(
    tmp_path: Path,
) -> None:
    """Verify first reading=0, increments, resets, missing interval bridging, and midnight crossing."""
    db_path = tmp_path / "traffic.db"
    _seed_cells(db_path)

    conn = connect_db(db_path)
    try:
        upsert_kpi_batch(
            conn,
            [
                # C1-1:
                # 23:45Z: first reading -> 0
                ("C1-1", "2026-12-07T23:45:00Z", 1, 1_000_000_000, 10.0, 10.0, 1, 0, 1, 300),
                # 23:55Z (23:50 missing!): 1.5B - 1.0B = 500M
                ("C1-1", "2026-12-07T23:55:00Z", 2, 1_500_000_000, 10.0, 10.0, 1, 0, 1, 300),
                # 00:00Z (across midnight, NO reset!): 2.2B - 1.5B = 700M
                ("C1-1", "2026-12-08T00:00:00Z", 3, 2_200_000_000, 10.0, 10.0, 1, 0, 1, 300),
                # 00:05Z (counter reset: 300M < 2.2B -> +300M)
                ("C1-1", "2026-12-08T00:05:00Z", 4, 300_000_000, 10.0, 10.0, 1, 0, 1, 300),
                # C2-1:
                # 23:55Z: first reading -> 0
                ("C2-1", "2026-12-07T23:55:00Z", 5, 5_000_000_000, 0.2, 20.0, 1, 0, 1, 300),
                # 00:00Z: 5.5B - 5.0B = 500M
                ("C2-1", "2026-12-08T00:00:00Z", 6, 5_500_000_000, 0.2, 20.0, 1, 0, 1, 300),
            ],
        )

        summary = calculate_traffic_summary(conn)
        # Total = (0 + 500M + 700M + 300M) + (0 + 500M) = 2,000,000,000 bytes = 2.00 GB
        assert summary.total_bytes == 2_000_000_000
        assert summary.total_gb == pytest.approx(2.0)
        assert summary.total_gb_rounded == 2.0
        assert summary.reset_count == 1
        assert summary.reading_count == 6

        by_day = {r.key: r.total_bytes for r in get_traffic_by_day(conn)}
        assert by_day == {
            "2026-12-07": 500_000_000,
            "2026-12-08": 1_500_000_000,
        }

        by_cell = {r.key: r.total_bytes for r in get_traffic_by_cell(conn)}
        assert by_cell == {"C1-1": 1_500_000_000, "C2-1": 500_000_000}

        by_site = {r.key: r.total_bytes for r in get_traffic_by_site(conn)}
        assert by_site == {"S1": 1_500_000_000, "S2": 500_000_000}

        by_vendor = {r.key: r.total_bytes for r in get_traffic_by_vendor(conn)}
        assert by_vendor == {"ALPHA": 1_500_000_000, "CHARLIE": 500_000_000}

        by_hour = {r.key: r.total_bytes for r in get_traffic_by_hour(conn)}
        assert by_hour == {
            "2026-12-07T23:00:00Z": 500_000_000,
            "2026-12-08T00:00:00Z": 1_500_000_000,
        }
    finally:
        conn.close()


def test_traffic_after_duplicate_correction(tmp_path: Path) -> None:
    """Duplicate row with higher ingest_seq corrects counter before traffic delta."""
    cells_csv = tmp_path / "cells.csv"
    maint_csv = tmp_path / "maintenance.csv"
    kpi_csv = tmp_path / "kpi.csv"
    db_path = tmp_path / "dup_traffic.db"

    with cells_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f, ["cell_id", "site_id", "cluster", "vendor", "band_mhz", "status", "decommissioned_at"]
        )
        w.writeheader()
        w.writerow(
            {
                "cell_id": "C1-1",
                "site_id": "S1",
                "cluster": "CL-01",
                "vendor": "ALPHA",
                "band_mhz": 700,
                "status": "active",
                "decommissioned_at": "",
            }
        )

    with maint_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["ticket", "site_id", "activity", "start_ist", "end_ist"])
        w.writeheader()

    with kpi_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            [
                "ingest_seq",
                "ts",
                "cell_id",
                "dl_bytes_total",
                "prb_util",
                "rrc_conn",
                "drop_calls",
                "call_attempts",
                "avail_sec",
            ],
        )
        w.writeheader()
        w.writerows(
            [
                {
                    "ingest_seq": 1,
                    "ts": "2026-12-07T00:00:00Z",
                    "cell_id": "C1-1",
                    "dl_bytes_total": 1_000_000_000,
                    "prb_util": "10.0",
                    "rrc_conn": 1,
                    "drop_calls": 0,
                    "call_attempts": 1,
                    "avail_sec": 300,
                },
                # Corrupted reading (lower ingest_seq)
                {
                    "ingest_seq": 2,
                    "ts": "2026-12-07T00:05:00Z",
                    "cell_id": "C1-1",
                    "dl_bytes_total": 99_000_000_000,
                    "prb_util": "10.0",
                    "rrc_conn": 1,
                    "drop_calls": 0,
                    "call_attempts": 1,
                    "avail_sec": 300,
                },
                # Corrected reading (higher ingest_seq)
                {
                    "ingest_seq": 10,
                    "ts": "2026-12-07T00:05:00Z",
                    "cell_id": "C1-1",
                    "dl_bytes_total": 1_250_000_000,
                    "prb_util": "10.0",
                    "rrc_conn": 1,
                    "drop_calls": 0,
                    "call_attempts": 1,
                    "avail_sec": 300,
                },
            ]
        )

    cfg = AppConfig(
        kpi_csv=kpi_csv,
        cells_csv=cells_csv,
        maintenance_csv=maint_csv,
        db_path=db_path,
        workers=1,
        batch_size=10,
    )
    run_ingestion(cfg, reset=True)

    conn = connect_db(db_path)
    try:
        summary = calculate_traffic_summary(conn)
        assert summary.total_bytes == 250_000_000
        assert summary.total_gb_rounded == 0.25
    finally:
        conn.close()

