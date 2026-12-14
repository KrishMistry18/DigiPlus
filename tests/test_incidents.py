"""Synthetic unit tests for outage runs, site merging, and maintenance classification (R4-R6 / A3)."""

from __future__ import annotations

from pathlib import Path

from src.db import (
    connect_db,
    init_schema,
    upsert_cells,
    upsert_kpi_batch,
    upsert_maintenance_windows,
)
from src.incidents import detect_incidents


def _setup_site_db(db_path: Path):
    conn = connect_db(db_path)
    init_schema(conn)
    upsert_cells(
        conn,
        [
            ("S1-1", "S1", "CL-01", "ALPHA", 700, "active", None),
            ("S1-2", "S1", "CL-01", "ALPHA", 1800, "active", None),
            ("S1-3", "S1", "CL-01", "ALPHA", 2300, "active", None),
            ("S2-1", "S2", "CL-01", "BRAVO", 700, "active", None),
        ],
    )
    return conn


def _row(cell_id: str, ts: str, seq: int, avail_sec: int):
    return (cell_id, ts, seq, 1000, 10.0, 10.0, 1, 0, 1, avail_sec)


def test_single_down_missing_and_partial_avail_break_runs(tmp_path: Path) -> None:
    """Single down interval ignored; missing interval and partial avail break down runs."""
    conn = _setup_site_db(tmp_path / "inc1.db")
    try:
        upsert_kpi_batch(
            conn,
            [
                # Single down reading on S1-1 -> ignored
                _row("S1-1", "2026-12-07T00:00:00Z", 1, 0),
                _row("S1-1", "2026-12-07T00:05:00Z", 2, 300),
                # Partial availability (150s) breaks down run on S1-2
                _row("S1-2", "2026-12-07T01:00:00Z", 3, 0),
                _row("S1-2", "2026-12-07T01:05:00Z", 4, 150),
                _row("S1-2", "2026-12-07T01:10:00Z", 5, 0),
                # Missing 02:05 breaks run on S1-3; 02:10+02:15 qualifies as 2-interval run
                _row("S1-3", "2026-12-07T02:00:00Z", 6, 0),
                _row("S1-3", "2026-12-07T02:10:00Z", 7, 0),
                _row("S1-3", "2026-12-07T02:15:00Z", 8, 0),
            ],
        )

        report = detect_incidents(conn)
        assert report.total_cell_incidents == 1
        assert report.total_site_incidents == 1
        assert report.unplanned_count == 1
        ci = report.cell_incidents[0]
        assert ci.cell_id == "S1-3"
        assert ci.start_utc == "2026-12-07T02:10:00Z"
        assert ci.end_utc == "2026-12-07T02:20:00Z"
        assert ci.duration_minutes == 10
    finally:
        conn.close()


def test_transitive_merge_adjacent_separation_and_cross_site_isolation(
    tmp_path: Path,
) -> None:
    """Overlapping & transitive overlaps merge; adjacent [start==prev_end) and different sites stay separate."""
    conn = _setup_site_db(tmp_path / "inc2.db")
    try:
        upsert_kpi_batch(
            conn,
            [
                # S1-1: [00:00, 00:15)
                _row("S1-1", "2026-12-07T00:00:00Z", 1, 0),
                _row("S1-1", "2026-12-07T00:05:00Z", 2, 0),
                _row("S1-1", "2026-12-07T00:10:00Z", 3, 0),
                # S1-2: [00:10, 00:25) -> overlaps S1-1
                _row("S1-2", "2026-12-07T00:10:00Z", 4, 0),
                _row("S1-2", "2026-12-07T00:15:00Z", 5, 0),
                _row("S1-2", "2026-12-07T00:20:00Z", 6, 0),
                # S1-3: [00:20, 00:35) -> overlaps S1-2 (transitive overlap with S1-1!)
                _row("S1-3", "2026-12-07T00:20:00Z", 7, 0),
                _row("S1-3", "2026-12-07T00:25:00Z", 8, 0),
                _row("S1-3", "2026-12-07T00:30:00Z", 9, 0),
                # S1-1 adjacent: [00:35, 00:45) -> starts exactly at 00:35, MUST NOT merge
                _row("S1-1", "2026-12-07T00:35:00Z", 10, 0),
                _row("S1-1", "2026-12-07T00:40:00Z", 11, 0),
                # S2-1 overlapping in time [00:00, 00:15) -> different site, MUST NOT merge
                _row("S2-1", "2026-12-07T00:00:00Z", 12, 0),
                _row("S2-1", "2026-12-07T00:05:00Z", 13, 0),
                _row("S2-1", "2026-12-07T00:10:00Z", 14, 0),
            ],
        )

        report = detect_incidents(conn)
        assert report.total_cell_incidents == 5
        assert report.total_site_incidents == 3

        s1_incidents = [i for i in report.site_incidents if i.site_id == "S1"]
        assert len(s1_incidents) == 2

        merged = s1_incidents[0]
        assert merged.start_utc == "2026-12-07T00:00:00Z"
        assert merged.end_utc == "2026-12-07T00:35:00Z"
        assert merged.duration_minutes == 35
        assert merged.affected_cell_ids == ("S1-1", "S1-2", "S1-3")
        assert merged.affected_cell_count == 3

        adjacent = s1_incidents[1]
        assert adjacent.start_utc == "2026-12-07T00:35:00Z"
        assert adjacent.end_utc == "2026-12-07T00:45:00Z"
        assert adjacent.affected_cell_ids == ("S1-1",)

        s2_incidents = [i for i in report.site_incidents if i.site_id == "S2"]
        assert len(s2_incidents) == 1
        assert s2_incidents[0].start_utc == "2026-12-07T00:00:00Z"
        assert s2_incidents[0].end_utc == "2026-12-07T00:15:00Z"
    finally:
        conn.close()


def test_maintenance_containment_exact_boundaries_and_partial_overlap(
    tmp_path: Path,
) -> None:
    """Exact/contained maintenance -> planned; partial overlap or split across windows -> unplanned."""
    conn = _setup_site_db(tmp_path / "inc3.db")
    try:
        upsert_maintenance_windows(
            conn,
            [
                # Exact window [20:00Z, 21:00Z) on S1
                (
                    "CHG-EXACT",
                    "S1",
                    "Upgrade",
                    "2026-12-08 01:30",
                    "2026-12-08 02:30",
                    "2026-12-07T20:00:00Z",
                    "2026-12-07T21:00:00Z",
                ),
                # Adjacent second window [21:00Z, 22:00Z) on S1
                (
                    "CHG-NEXT",
                    "S1",
                    "Audit",
                    "2026-12-08 02:30",
                    "2026-12-08 03:30",
                    "2026-12-07T21:00:00Z",
                    "2026-12-07T22:00:00Z",
                ),
                # Window [20:00Z, 21:00Z) on S2
                (
                    "CHG-S2",
                    "S2",
                    "Swap",
                    "2026-12-08 01:30",
                    "2026-12-08 02:30",
                    "2026-12-07T20:00:00Z",
                    "2026-12-07T21:00:00Z",
                ),
            ],
        )

        # S1-1: Exact boundary match [20:00Z, 21:00Z) -> PLANNED
        s1_exact = [
            _row("S1-1", f"2026-12-07T20:{m:02d}:00Z", idx + 1, 0)
            for idx, m in enumerate(range(0, 60, 5))
        ]
        # S1-2: Spans 20:55Z..21:10Z across CHG-EXACT and CHG-NEXT -> UNPLANNED
        # Use S1-1? No, keep separate from S1-1 by testing on S2 or later time on S1:
        # Wait: 20:55 overlaps 20:00..21:00! So put the boundary-spillover test on S2:
        # S2-1: [19:55Z, 20:10Z) partially overlaps CHG-S2 [20:00Z, 21:00Z) -> UNPLANNED
        s2_partial = [
            _row("S2-1", "2026-12-07T19:55:00Z", 100, 0),
            _row("S2-1", "2026-12-07T20:00:00Z", 101, 0),
            _row("S2-1", "2026-12-07T20:05:00Z", 102, 0),
        ]
        # S1-3: Contained inside CHG-NEXT [21:10Z, 21:20Z) -> PLANNED
        s1_contained = [
            _row("S1-3", "2026-12-07T21:10:00Z", 200, 0),
            _row("S1-3", "2026-12-07T21:15:00Z", 201, 0),
        ]

        upsert_kpi_batch(conn, s1_exact + s2_partial + s1_contained)

        report = detect_incidents(conn)
        assert report.total_site_incidents == 3
        assert report.planned_count == 2
        assert report.unplanned_count == 1

        by_key = {(i.site_id, i.start_utc): i for i in report.site_incidents}
        exact_inc = by_key[("S1", "2026-12-07T20:00:00Z")]
        assert exact_inc.end_utc == "2026-12-07T21:00:00Z"
        assert exact_inc.classification == "planned"
        assert exact_inc.maintenance_ticket == "CHG-EXACT"

        cont_inc = by_key[("S1", "2026-12-07T21:10:00Z")]
        assert cont_inc.classification == "planned"
        assert cont_inc.maintenance_ticket == "CHG-NEXT"

        part_inc = by_key[("S2", "2026-12-07T19:55:00Z")]
        assert part_inc.classification == "unplanned"
        assert part_inc.maintenance_ticket is None
    finally:
        conn.close()

