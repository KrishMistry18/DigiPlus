"""Focused tests for Phase 9 Change Request: incremental late rows and 3-interval outages."""

from __future__ import annotations

import csv
from pathlib import Path

from src.analytics import run_analytics
from src.config import AppConfig
from src.db import connect_db, init_schema, record_ingest_run, upsert_cells, upsert_kpi_batch
from src.incidents import detect_incidents
from src.ingest import ingest_incremental_csv
from src.traffic import calculate_traffic_summary


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def test_incremental_late_rows_gap_fill_replace_ignore_and_idempotent(tmp_path: Path) -> None:
    """Late CSV fills gaps, replaces lower ingest_seq, ignores stale, and stays idempotent."""
    db_path = tmp_path / "inc.db"
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [
                ("C1", "S1", "CL-01", "ALPHA", 700, "active", None),
                ("C2", "S1", "CL-01", "CHARLIE", 2300, "active", None),
            ],
        )
        # Baseline readings: C1 has 00:00 and 00:10 (missing 00:05 gap); C2 has 00:00 (seq 100)
        upsert_kpi_batch(
            conn,
            [
                ("C1", "2026-12-08T00:00:00Z", 10, 1000, 20.0, 20.0, 5, 0, 10, 300),
                ("C1", "2026-12-08T00:10:00Z", 12, 2500, 30.0, 30.0, 5, 0, 10, 300),
                ("C2", "2026-12-08T00:00:00Z", 100, 5000, 0.4, 40.0, 8, 0, 12, 300),
            ],
        )
        record_ingest_run(
            conn,
            started_at_utc="2026-12-08T00:00:00Z",
            finished_at_utc="2026-12-08T00:00:01Z",
            workers=4,
            batch_size=100,
            raw_rows=3,
            clean_rows=3,
            duplicate_rows=0,
            elapsed_sec=0.1,
            rows_per_sec=30.0,
        )
    finally:
        conn.close()

    late_csv = tmp_path / "kpi_late.csv"
    _write_csv(
        late_csv,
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
        [
            # Gap fill at 00:05 for C1 (does not increase total delta 1000->2500 = 1500, split 500+1000)
            {
                "ingest_seq": 50,
                "ts": "2026-12-08T00:05:00Z",
                "cell_id": "C1",
                "dl_bytes_total": 1500,
                "prb_util": "25.0",
                "rrc_conn": 6,
                "drop_calls": 0,
                "call_attempts": 11,
                "avail_sec": 300,
            },
            # Higher ingest_seq replaces C2 at 00:00 (5000 -> 9000, CHARLIE scaled x100 -> 50.0)
            {
                "ingest_seq": 150,
                "ts": "2026-12-08T00:00:00Z",
                "cell_id": "C2",
                "dl_bytes_total": 9000,
                "prb_util": "0.50",
                "rrc_conn": 9,
                "drop_calls": 0,
                "call_attempts": 15,
                "avail_sec": 300,
            },
            # Stale lower ingest_seq for C1 at 00:10 must be ignored
            {
                "ingest_seq": 11,
                "ts": "2026-12-08T00:10:00Z",
                "cell_id": "C1",
                "dl_bytes_total": 999999,
                "prb_util": "99.0",
                "rrc_conn": 99,
                "drop_calls": 0,
                "call_attempts": 99,
                "avail_sec": 0,
            },
        ],
    )

    cfg = AppConfig(db_path=db_path)
    res1 = ingest_incremental_csv(cfg, late_csv=late_csv)
    assert res1.late_rows_received == 3
    assert res1.inserted_rows == 1
    assert res1.replaced_rows == 1
    assert res1.ignored_stale_rows == 1
    assert res1.clean_rows_before == 3
    assert res1.clean_rows_after == 4
    assert res1.missing_active_before == 3
    assert res1.missing_active_after == 2

    # Verify idempotent second execution and preserved ingest_runs history
    res2 = ingest_incremental_csv(cfg, late_csv=late_csv)
    assert res2.inserted_rows == 0
    assert res2.replaced_rows == 0
    assert res2.ignored_stale_rows == 3
    assert res2.clean_rows_after == 4

    conn_ro = connect_db(db_path)
    try:
        runs = conn_ro.execute("SELECT COUNT(*) FROM ingest_runs;").fetchone()[0]
        assert runs == 1
        traffic = calculate_traffic_summary(conn_ro)
        # C1 deltas: 0 + 500 + 1000 = 1500; C2 first reading: 0
        assert traffic.total_bytes == 1500
    finally:
        conn_ro.close()


def test_three_interval_incident_threshold_and_reproducible_baseline(tmp_path: Path) -> None:
    """2 down intervals fail 3-interval CR; 3 consecutive pass; gap breaks 3-run; 2-baseline reproducible."""
    db_path = tmp_path / "incidents3.db"
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [
                ("S1-1", "S1", "CL-01", "ALPHA", 700, "active", None),  # 2 down (fails 3, passes 2)
                ("S2-1", "S2", "CL-01", "ALPHA", 700, "active", None),  # 3 down (passes 3)
                ("S3-1", "S3", "CL-01", "ALPHA", 700, "active", None),  # 2 down + missing + 1 down
            ],
        )
        upsert_kpi_batch(
            conn,
            [
                # S1-1: exactly 2 consecutive down intervals
                ("S1-1", "2026-12-08T01:00:00Z", 1, 100, 10.0, 10.0, 0, 0, 0, 0),
                ("S1-1", "2026-12-08T01:05:00Z", 2, 100, 10.0, 10.0, 0, 0, 0, 0),
                ("S1-1", "2026-12-08T01:10:00Z", 3, 200, 20.0, 20.0, 5, 0, 10, 300),
                # S2-1: 3 consecutive down intervals -> 15 min
                ("S2-1", "2026-12-08T02:00:00Z", 4, 100, 10.0, 10.0, 0, 0, 0, 0),
                ("S2-1", "2026-12-08T02:05:00Z", 5, 100, 10.0, 10.0, 0, 0, 0, 0),
                ("S2-1", "2026-12-08T02:10:00Z", 6, 100, 10.0, 10.0, 0, 0, 0, 0),
                # S3-1: 2 down, 03:10 missing, 03:15 down -> broken run, does not qualify
                ("S3-1", "2026-12-08T03:00:00Z", 7, 100, 10.0, 10.0, 0, 0, 0, 0),
                ("S3-1", "2026-12-08T03:05:00Z", 8, 100, 10.0, 10.0, 0, 0, 0, 0),
                ("S3-1", "2026-12-08T03:15:00Z", 9, 100, 10.0, 10.0, 0, 0, 0, 0),
            ],
        )

        cr_report = detect_incidents(conn, min_consecutive_intervals=3)
        assert cr_report.total_site_incidents == 1
        assert cr_report.site_incidents[0].site_id == "S2"
        assert cr_report.site_incidents[0].duration_minutes == 15

        baseline_report = detect_incidents(conn, min_consecutive_intervals=2)
        assert baseline_report.total_site_incidents == 3
        assert {i.site_id for i in baseline_report.site_incidents} == {"S1", "S2", "S3"}
    finally:
        conn.close()

    # Default AppConfig uses the Phase 9 3-interval rule automatically
    summary = run_analytics(AppConfig(db_path=db_path))
    assert summary.incidents.total_site_incidents == 1
    assert summary.incidents.unplanned_count == 1

