"""Focused Phase 1 tests for streaming ingestion, R1 deduplication, and PRB rules."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.config import AppConfig
from src.db import connect_db
from src.ingest import parse_ist_to_utc, parse_utc_timestamp, run_ingestion


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _create_base_metadata(tmp_path: Path) -> tuple[Path, Path]:
    cells_csv = tmp_path / "cells.csv"
    maint_csv = tmp_path / "maintenance.csv"

    _write_csv(
        cells_csv,
        ["cell_id", "site_id", "cluster", "vendor", "band_mhz", "status", "decommissioned_at"],
        [
            {
                "cell_id": "MH1001-1",
                "site_id": "MH1001",
                "cluster": "CL-01",
                "vendor": "ALPHA",
                "band_mhz": 700,
                "status": "active",
                "decommissioned_at": "",
            },
            {
                "cell_id": "MH1001-2",
                "site_id": "MH1001",
                "cluster": "CL-01",
                "vendor": "BRAVO",
                "band_mhz": 1800,
                "status": "active",
                "decommissioned_at": "",
            },
            {
                "cell_id": "MH1001-3",
                "site_id": "MH1001",
                "cluster": "CL-01",
                "vendor": "CHARLIE",
                "band_mhz": 2300,
                "status": "active",
                "decommissioned_at": "",
            },
        ],
    )

    _write_csv(
        maint_csv,
        ["ticket", "site_id", "activity", "start_ist", "end_ist"],
        [
            {
                "ticket": "CHG-1001",
                "site_id": "MH1001",
                "activity": "Software upgrade",
                "start_ist": "2026-12-08 01:30",
                "end_ist": "2026-12-08 04:30",
            }
        ],
    )
    return cells_csv, maint_csv


KPI_FIELDS = [
    "ingest_seq",
    "ts",
    "cell_id",
    "dl_bytes_total",
    "prb_util",
    "rrc_conn",
    "drop_calls",
    "call_attempts",
    "avail_sec",
]


def test_deduplication_highest_ingest_seq_wins_across_batches(tmp_path: Path) -> None:
    """R1: Highest ingest_seq wins even when lower ingest_seq arrives later."""
    cells_csv, maint_csv = _create_base_metadata(tmp_path)
    kpi_csv = tmp_path / "kpi.csv"
    db_path = tmp_path / "test.db"

    _write_csv(
        kpi_csv,
        KPI_FIELDS,
        [
            # Higher ingest_seq arrives first
            {
                "ingest_seq": 200,
                "ts": "2026-12-07T00:05:00Z",
                "cell_id": "MH1001-1",
                "dl_bytes_total": 42000000001,
                "prb_util": "55.5",
                "rrc_conn": 12,
                "drop_calls": 1,
                "call_attempts": 20,
                "avail_sec": 300,
            },
            # Unrelated row
            {
                "ingest_seq": 201,
                "ts": "2026-12-07T00:05:00Z",
                "cell_id": "MH1001-2",
                "dl_bytes_total": 1000,
                "prb_util": "10.0",
                "rrc_conn": 2,
                "drop_calls": 0,
                "call_attempts": 4,
                "avail_sec": 300,
            },
            # Stale duplicate (lower ingest_seq) arrives later in a separate batch
            {
                "ingest_seq": 150,
                "ts": "2026-12-07T00:05:00Z",
                "cell_id": "MH1001-1",
                "dl_bytes_total": 99999999999,
                "prb_util": "99.0",
                "rrc_conn": 99,
                "drop_calls": 9,
                "call_attempts": 99,
                "avail_sec": 0,
            },
            # Even newer duplicate for MH1001-2
            {
                "ingest_seq": 305,
                "ts": "2026-12-07T00:05:00Z",
                "cell_id": "MH1001-2",
                "dl_bytes_total": 5000,
                "prb_util": "22.5",
                "rrc_conn": 5,
                "drop_calls": 0,
                "call_attempts": 8,
                "avail_sec": 300,
            },
        ],
    )

    cfg = AppConfig(
        kpi_csv=kpi_csv,
        cells_csv=cells_csv,
        maintenance_csv=maint_csv,
        db_path=db_path,
        workers=2,
        batch_size=1,
        max_in_flight=4,
    )
    res = run_ingestion(cfg, reset=True)

    assert res.raw_rows == 4
    assert res.clean_rows == 2
    assert res.duplicate_rows == 2

    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM kpi_readings ORDER BY cell_id, ts;"
        ).fetchall()
        assert len(rows) == 2

        r1 = rows[0]
        assert r1["cell_id"] == "MH1001-1"
        assert r1["ingest_seq"] == 200
        assert r1["dl_bytes_total"] == 42000000001
        assert r1["prb_util_pct"] == pytest.approx(55.5)
        assert r1["avail_sec"] == 300

        r2 = rows[1]
        assert r2["cell_id"] == "MH1001-2"
        assert r2["ingest_seq"] == 305
        assert r2["dl_bytes_total"] == 5000
        assert r2["prb_util_pct"] == pytest.approx(22.5)
    finally:
        conn.close()


def test_late_arrivals_and_reconciliation_on_rerun(tmp_path: Path) -> None:
    """R2 + disk-backed reconciliation: out-of-order late rows merge cleanly."""
    cells_csv, maint_csv = _create_base_metadata(tmp_path)
    kpi_csv = tmp_path / "kpi_batch1.csv"
    db_path = tmp_path / "reconcile.db"

    _write_csv(
        kpi_csv,
        KPI_FIELDS,
        [
            {
                "ingest_seq": 10,
                "ts": "2026-12-07T02:00:00Z",
                "cell_id": "MH1001-1",
                "dl_bytes_total": 300,
                "prb_util": "30.0",
                "rrc_conn": 3,
                "drop_calls": 0,
                "call_attempts": 5,
                "avail_sec": 300,
            },
        ],
    )

    cfg1 = AppConfig(
        kpi_csv=kpi_csv,
        cells_csv=cells_csv,
        maintenance_csv=maint_csv,
        db_path=db_path,
        workers=1,
        batch_size=10,
    )
    res1 = run_ingestion(cfg1, reset=True)
    assert res1.clean_rows == 1

    # Second arrival file: 2-hour late row for 00:00Z + higher ingest_seq update for 02:00Z
    kpi_late_csv = tmp_path / "kpi_batch2.csv"
    _write_csv(
        kpi_late_csv,
        KPI_FIELDS,
        [
            {
                "ingest_seq": 50,
                "ts": "2026-12-07T00:00:00Z",
                "cell_id": "MH1001-1",
                "dl_bytes_total": 100,
                "prb_util": "10.0",
                "rrc_conn": 1,
                "drop_calls": 0,
                "call_attempts": 2,
                "avail_sec": 300,
            },
            {
                "ingest_seq": 51,
                "ts": "2026-12-07T02:00:00Z",
                "cell_id": "MH1001-1",
                "dl_bytes_total": 350,
                "prb_util": "35.0",
                "rrc_conn": 4,
                "drop_calls": 0,
                "call_attempts": 6,
                "avail_sec": 300,
            },
        ],
    )

    cfg2 = AppConfig(
        kpi_csv=kpi_late_csv,
        cells_csv=cells_csv,
        maintenance_csv=maint_csv,
        db_path=db_path,
        workers=2,
        batch_size=10,
    )
    res2 = run_ingestion(cfg2, reset=False)
    assert res2.clean_rows == 2

    # Idempotent rerun of the exact same batch produces identical state
    res3 = run_ingestion(cfg2, reset=False)
    assert res3.clean_rows == 2
    assert res3.net_new_rows == 0

    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            "SELECT ts, ingest_seq, dl_bytes_total FROM kpi_readings "
            "WHERE cell_id = 'MH1001-1' ORDER BY ts;"
        ).fetchall()
        assert [(r["ts"], r["ingest_seq"], r["dl_bytes_total"]) for r in rows] == [
            ("2026-12-07T00:00:00Z", 50, 100),
            ("2026-12-07T02:00:00Z", 51, 350),
        ]
    finally:
        conn.close()


def test_empty_prb_values_and_vendor_normalization(tmp_path: Path) -> None:
    """R7: Empty PRB values become NULL and are excluded from averages; CHARLIE scales x100."""
    cells_csv, maint_csv = _create_base_metadata(tmp_path)
    kpi_csv = tmp_path / "kpi_prb.csv"
    db_path = tmp_path / "prb.db"

    _write_csv(
        kpi_csv,
        KPI_FIELDS,
        [
            {
                "ingest_seq": 1,
                "ts": "2026-12-07T00:00:00Z",
                "cell_id": "MH1001-1",  # ALPHA -> %
                "dl_bytes_total": 1000,
                "prb_util": "40.0",
                "rrc_conn": 1,
                "drop_calls": 0,
                "call_attempts": 1,
                "avail_sec": 300,
            },
            {
                "ingest_seq": 2,
                "ts": "2026-12-07T00:00:00Z",
                "cell_id": "MH1001-2",  # BRAVO -> % (dictionary discrepancy verified)
                "dl_bytes_total": 2000,
                "prb_util": "",
                "rrc_conn": 0,
                "drop_calls": 0,
                "call_attempts": 0,
                "avail_sec": 300,
            },
            {
                "ingest_seq": 3,
                "ts": "2026-12-07T00:00:00Z",
                "cell_id": "MH1001-3",  # CHARLIE -> ratio (x100)
                "dl_bytes_total": 3000,
                "prb_util": "0.50",
                "rrc_conn": 2,
                "drop_calls": 0,
                "call_attempts": 3,
                "avail_sec": 300,
            },
        ],
    )

    cfg = AppConfig(
        kpi_csv=kpi_csv,
        cells_csv=cells_csv,
        maintenance_csv=maint_csv,
        db_path=db_path,
        workers=1,
        batch_size=10,
    )
    res = run_ingestion(cfg, reset=True)

    assert res.vendor_profiles["BRAVO"].empty_rows == 1
    assert res.vendor_profiles["CHARLIE"].inferred_unit == "ratio (0-1)"

    conn = connect_db(db_path)
    try:
        bravo_row = conn.execute(
            "SELECT prb_util_raw, prb_util_pct FROM kpi_readings WHERE cell_id = 'MH1001-2';"
        ).fetchone()
        assert bravo_row["prb_util_raw"] is None
        assert bravo_row["prb_util_pct"] is None

        charlie_row = conn.execute(
            "SELECT prb_util_raw, prb_util_pct FROM kpi_readings WHERE cell_id = 'MH1001-3';"
        ).fetchone()
        assert charlie_row["prb_util_raw"] == pytest.approx(0.50)
        assert charlie_row["prb_util_pct"] == pytest.approx(50.0)

        avg_row = conn.execute(
            "SELECT AVG(prb_util_pct) AS mean_prb, COUNT(prb_util_pct) AS cnt FROM kpi_readings;"
        ).fetchone()
        assert avg_row["cnt"] == 2
        assert avg_row["mean_prb"] == pytest.approx(45.0)
    finally:
        conn.close()


def test_timestamp_normalization_ist_to_utc() -> None:
    """R6: Maintenance IST timestamps convert accurately to UTC (-05:30)."""
    assert parse_ist_to_utc("2026-12-08 01:30") == "2026-12-07T20:00:00Z"
    assert parse_ist_to_utc("2026-12-08 04:30") == "2026-12-07T23:00:00Z"
    assert parse_utc_timestamp("2026-12-07T00:00:00+00:00") == "2026-12-07T00:00:00Z"
    with pytest.raises(ValueError):
        parse_utc_timestamp("2026-12-07T00:00:00")


def test_intrabatch_duplicate_and_unknown_cell_rejected(tmp_path: Path) -> None:
    """R1 intra-batch highest ingest_seq wins and unknown cell_ids fail loudly."""
    cells_csv, maint_csv = _create_base_metadata(tmp_path)
    kpi_csv = tmp_path / "kpi_intra.csv"
    db_path = tmp_path / "intra.db"

    _write_csv(
        kpi_csv,
        KPI_FIELDS,
        [
            {
                "ingest_seq": 900,
                "ts": "2026-12-07T01:00:00Z",
                "cell_id": "MH1001-1",
                "dl_bytes_total": 500000000000,
                "prb_util": "60.0",
                "rrc_conn": 10,
                "drop_calls": 0,
                "call_attempts": 15,
                "avail_sec": 300,
            },
            {
                "ingest_seq": 400,
                "ts": "2026-12-07T01:00:00Z",
                "cell_id": "MH1001-1",
                "dl_bytes_total": 123,
                "prb_util": "10.0",
                "rrc_conn": 1,
                "drop_calls": 0,
                "call_attempts": 1,
                "avail_sec": 0,
            },
        ],
    )

    cfg = AppConfig(
        kpi_csv=kpi_csv,
        cells_csv=cells_csv,
        maintenance_csv=maint_csv,
        db_path=db_path,
        workers=1,
        batch_size=10,
    )
    res = run_ingestion(cfg, reset=True)
    assert res.clean_rows == 1
    assert res.duplicate_rows == 1

    conn = connect_db(db_path)
    try:
        row = conn.execute("SELECT ingest_seq, dl_bytes_total FROM kpi_readings;").fetchone()
        assert row["ingest_seq"] == 900
        assert row["dl_bytes_total"] == 500000000000
    finally:
        conn.close()

    # Unknown cell_id must raise ValueError
    bad_kpi = tmp_path / "kpi_bad.csv"
    _write_csv(
        bad_kpi,
        KPI_FIELDS,
        [
            {
                "ingest_seq": 1,
                "ts": "2026-12-07T01:00:00Z",
                "cell_id": "UNKNOWN-99",
                "dl_bytes_total": 100,
                "prb_util": "10.0",
                "rrc_conn": 0,
                "drop_calls": 0,
                "call_attempts": 0,
                "avail_sec": 300,
            }
        ],
    )
    bad_cfg = AppConfig(
        kpi_csv=bad_kpi,
        cells_csv=cells_csv,
        maintenance_csv=maint_csv,
        db_path=tmp_path / "bad.db",
        workers=1,
        batch_size=10,
    )
    with pytest.raises(ValueError, match="Unknown cell_id"):
        run_ingestion(bad_cfg, reset=True)
