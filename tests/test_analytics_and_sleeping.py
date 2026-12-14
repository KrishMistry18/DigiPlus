"""Synthetic unit tests for PRB mean (A4) and sleeping-cell detection (A5)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.analytics import compute_prb_summary
from src.config import SleepingCellConfig
from src.db import connect_db, init_schema, upsert_cells, upsert_kpi_batch
from src.sleeping_cells import detect_sleeping_cells


def test_prb_mean_excludes_nulls_includes_zeros_and_does_not_average_vendor_means(
    tmp_path: Path,
) -> None:
    """A4: Exclude NULL, include 0.0, and compute unweighted reading mean across vendors."""
    db_path = tmp_path / "prb_mean.db"
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [
                ("A-1", "SA", "CL-01", "ALPHA", 700, "active", None),
                ("C-1", "SC", "CL-01", "CHARLIE", 700, "active", None),
            ],
        )
        upsert_kpi_batch(
            conn,
            [
                # ALPHA: 3 readings (80, 40, 0) -> vendor mean = 40.0
                ("A-1", "2026-12-07T00:00:00Z", 1, 100, 80.0, 80.0, 1, 0, 1, 300),
                ("A-1", "2026-12-07T00:05:00Z", 2, 200, 40.0, 40.0, 1, 0, 1, 300),
                ("A-1", "2026-12-07T00:10:00Z", 3, 300, 0.0, 0.0, 0, 0, 0, 300),
                # CHARLIE: 1 valid reading (0.80 -> 80%) + 1 NULL reading -> vendor mean = 80.0
                ("C-1", "2026-12-07T00:00:00Z", 4, 100, 0.80, 80.0, 1, 0, 1, 300),
                ("C-1", "2026-12-07T00:05:00Z", 5, 200, None, None, 0, 0, 0, 300),
            ],
        )

        summary = compute_prb_summary(conn)
        # Global mean = (80 + 40 + 0 + 80) / 4 = 50.0 (NOT (40 + 80)/2 = 60.0!)
        assert summary.valid_count == 4
        assert summary.null_count == 1
        assert summary.mean_prb_pct == pytest.approx(50.0)
        assert summary.mean_prb_rounded == 50.0
    finally:
        conn.close()


def _ts_seq(start_iso: str, count: int) -> list[str]:
    dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    return [(dt + timedelta(minutes=5 * i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(count)]


def test_sleeping_cell_vs_idle_missing_and_decommissioned(tmp_path: Path) -> None:
    """Detect sleeping cell; ignore naturally idle, missing-gap, and decommissioned cells."""
    db_path = tmp_path / "sleeping.db"
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [
                ("SLEEP-1", "S1", "CL-01", "ALPHA", 700, "active", None),
                ("IDLE-1", "S2", "CL-01", "BRAVO", 700, "active", None),
                ("MISS-1", "S3", "CL-01", "CHARLIE", 700, "active", None),
                (
                    "DECOMM-1",
                    "S4",
                    "CL-01",
                    "ALPHA",
                    700,
                    "decommissioned",
                    "2026-12-08T08:10:00Z",
                ),
            ],
        )

        d1_times = _ts_seq("2026-12-07T08:00:00Z", 14)
        d2_times = _ts_seq("2026-12-08T08:00:00Z", 14)

        rows = []
        seq = 1

        # 1. SLEEP-1: Day 1 carries 100 MB/interval (1.3 GB total over 13 deltas),
        #    Day 2 is 100% available with 0 delta_bytes for 13 consecutive intervals (65m).
        d1_counter = 1_000_000_000
        for idx, ts in enumerate(d1_times):
            if idx > 0:
                d1_counter += 100_000_000
            rows.append(("SLEEP-1", ts, seq, d1_counter, 50.0, 50.0, 20, 0, 40, 300))
            seq += 1

        d2_counter = d1_counter + 500_000_000  # carries over into Day 2 before sleeping
        for idx, ts in enumerate(d2_times):
            # First reading on Day 2 bumps counter; subsequent 13 readings freeze at same counter!
            rows.append(("SLEEP-1", ts, seq, d2_counter, 2.0, 2.0, 0, 0, 0, 300))
            seq += 1

        # 2. IDLE-1: Naturally idle on Day 1 (0 bytes or tiny 1 MB total) and Day 2 (0 bytes) -> NOT sleeping
        for ts in d1_times:
            rows.append(("IDLE-1", ts, seq, 5_000_000_000, 2.0, 2.0, 0, 0, 0, 300))
            seq += 1
        for ts in d2_times:
            rows.append(("IDLE-1", ts, seq, 5_000_000_000, 2.0, 2.0, 0, 0, 0, 300))
            seq += 1

        # 3. MISS-1: Day 1 busy, Day 2 missing 6 middle readings so neither half reaches 12 intervals
        d1_counter = 2_000_000_000
        for idx, ts in enumerate(d1_times):
            if idx > 0:
                d1_counter += 100_000_000
            rows.append(("MISS-1", ts, seq, d1_counter, 0.5, 50.0, 20, 0, 40, 300))
            seq += 1
        for idx, ts in enumerate(d2_times):
            if 5 <= idx <= 9:
                continue  # Missing readings break runs into <=5 and <=4 intervals
            rows.append(("MISS-1", ts, seq, d1_counter, 0.02, 2.0, 0, 0, 0, 300))
            seq += 1

        # 4. DECOMM-1: Day 1 busy, Day 2 decommissioned at 08:10Z -> only 2 pre-decomm intervals
        d1_counter = 3_000_000_000
        for idx, ts in enumerate(d1_times):
            if idx > 0:
                d1_counter += 100_000_000
            rows.append(("DECOMM-1", ts, seq, d1_counter, 50.0, 50.0, 20, 0, 40, 300))
            seq += 1
        for ts in d2_times:
            rows.append(("DECOMM-1", ts, seq, d1_counter, 2.0, 2.0, 0, 0, 0, 300))
            seq += 1

        upsert_kpi_batch(conn, rows)

        report = detect_sleeping_cells(conn, sc_cfg=SleepingCellConfig())
        assert report.sleeping_cell_ids_csv == "SLEEP-1"
        assert len(report.high_confidence) == 1
        cand = report.high_confidence[0]
        assert cand.cell_id == "SLEEP-1"
        assert cand.actual_bytes == 0
        assert cand.baseline_bytes == 1_300_000_000
        assert cand.availability_pct == 100.0
        assert cand.duration_minutes == 65
        assert report.borderline == []
    finally:
        conn.close()


def test_sleeping_cell_borderline_candidate_and_reset_handling(tmp_path: Path) -> None:
    """Borderline candidate separated from high-confidence; counter reset on Day 1 handled."""
    db_path = tmp_path / "sleeping_borderline.db"
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [("BORD-1", "S5", "CL-02", "BRAVO", 1800, "active", None)],
        )
        d1_times = _ts_seq("2026-12-07T08:00:00Z", 7)
        d2_times = _ts_seq("2026-12-08T08:00:00Z", 7)

        rows = []
        seq = 1
        # Day 1 has 7 intervals with a counter reset at idx=3 (still >= 100MB baseline total!)
        d1_vals = [1_000_000_000, 1_050_000_000, 1_100_000_000, 30_000_000, 60_000_000, 90_000_000, 120_000_000]
        # Deltas: 0 + 50M + 50M + 30M(reset) + 30M + 30M + 30M = 220M (>= 100M borderline, < 500M high)
        for ts, val in zip(d1_times, d1_vals):
            rows.append(("BORD-1", ts, seq, val, 30.0, 30.0, 5, 0, 10, 300))
            seq += 1
        # Day 2 stays frozen at 120M for all 7 intervals (35 min)
        for ts in d2_times:
            rows.append(("BORD-1", ts, seq, 120_000_000, 2.0, 2.0, 0, 0, 0, 300))
            seq += 1

        upsert_kpi_batch(conn, rows)

        report = detect_sleeping_cells(conn, sc_cfg=SleepingCellConfig())
        assert report.high_confidence == []
        assert report.sleeping_cell_ids_csv == ""
        assert len(report.borderline) == 1
        b = report.borderline[0]
        assert b.cell_id == "BORD-1"
        assert b.confidence == "borderline"
        assert b.baseline_bytes == 220_000_000
        assert b.duration_minutes == 35
    finally:
        conn.close()
