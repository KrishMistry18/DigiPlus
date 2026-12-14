"""Focused tests for dashboard state classification, topology, and filters."""

from __future__ import annotations

from pathlib import Path

from src.dashboard_data import (
    classify_cell_state,
    compute_expected_vs_observed_active_readings,
    extract_sleeping_windows_map,
    filter_incidents,
    filter_topology_snapshot,
    get_topology_snapshot,
    is_timestamp_in_windows,
    load_cells_with_topology,
    summarize_states,
)
from src.db import connect_db, init_schema, upsert_cells, upsert_kpi_batch
from src.incidents import CellIncident, SiteIncident
from src.sleeping_cells import SleepingCellCandidate


def test_classify_cell_state_precedence_and_all_six_states() -> None:
    """Verify state precedence: Decommissioned > Missing > Down > Sleeping > Partial > Available."""
    assert (
        classify_cell_state(
            ts_utc="2026-12-08T10:00:00Z",
            decommissioned_at="2026-12-08T10:00:00Z",
            avail_sec=None,
            in_sleeping_window=True,
        )
        == "Decommissioned"
    )
    assert (
        classify_cell_state(
            ts_utc="2026-12-08T09:55:00Z",
            decommissioned_at="2026-12-08T10:00:00Z",
            avail_sec=None,
            in_sleeping_window=False,
        )
        == "Missing"
    )
    assert (
        classify_cell_state(
            ts_utc="2026-12-08T09:55:00Z",
            decommissioned_at=None,
            avail_sec=0,
            in_sleeping_window=True,
        )
        == "Down"
    )
    assert (
        classify_cell_state(
            ts_utc="2026-12-08T09:55:00Z",
            decommissioned_at=None,
            avail_sec=300,
            in_sleeping_window=True,
        )
        == "Sleeping"
    )
    assert (
        classify_cell_state(
            ts_utc="2026-12-08T09:55:00Z",
            decommissioned_at=None,
            avail_sec=180,
            in_sleeping_window=False,
        )
        == "Partial"
    )
    assert (
        classify_cell_state(
            ts_utc="2026-12-08T09:55:00Z",
            decommissioned_at=None,
            avail_sec=300,
            in_sleeping_window=False,
        )
        == "Available"
    )


def test_sleeping_interval_half_open_boundaries() -> None:
    """Sleeping interval [start, end) includes start and excludes end."""
    windows = [("2026-12-08T04:45:00Z", "2026-12-08T06:55:00Z")]
    assert not is_timestamp_in_windows("2026-12-08T04:40:00Z", windows)
    assert is_timestamp_in_windows("2026-12-08T04:45:00Z", windows)
    assert is_timestamp_in_windows("2026-12-08T06:50:00Z", windows)
    assert not is_timestamp_in_windows("2026-12-08T06:55:00Z", windows)

    cand_main = SleepingCellCandidate(
        cell_id="C1",
        site_id="S1",
        cluster="CL-01",
        vendor="ALPHA",
        start_utc="2026-12-08T06:35:00Z",
        end_utc="2026-12-08T08:40:00Z",
        duration_minutes=125,
        interval_count=25,
        baseline_matched_intervals=25,
        baseline_bytes=10_000_000_000,
        baseline_gb=10.0,
        actual_bytes=0,
        actual_gb=0.0,
        availability_pct=100.0,
        baseline_rrc_conn=100,
        actual_rrc_conn=0,
        baseline_call_attempts=200,
        actual_call_attempts=0,
        baseline_avg_prb=50.0,
        actual_avg_prb=2.0,
        confidence="high",
        detection_rationale="test",
    )
    cand_comp = SleepingCellCandidate(
        cell_id="C1",
        site_id="S1",
        cluster="CL-01",
        vendor="ALPHA",
        start_utc="2026-12-08T05:40:00Z",
        end_utc="2026-12-08T06:30:00Z",
        duration_minutes=50,
        interval_count=10,
        baseline_matched_intervals=10,
        baseline_bytes=5_000_000_000,
        baseline_gb=5.0,
        actual_bytes=0,
        actual_gb=0.0,
        availability_pct=100.0,
        baseline_rrc_conn=50,
        actual_rrc_conn=0,
        baseline_call_attempts=100,
        actual_call_attempts=0,
        baseline_avg_prb=50.0,
        actual_avg_prb=2.0,
        confidence="borderline",
        detection_rationale="companion",
    )
    wmap = extract_sleeping_windows_map([cand_main, cand_comp], {"C1"})
    assert wmap == {
        "C1": [
            ("2026-12-08T05:40:00Z", "2026-12-08T06:30:00Z"),
            ("2026-12-08T06:35:00Z", "2026-12-08T08:40:00Z"),
        ]
    }


def test_topology_snapshot_represents_all_cells_and_excludes_decomm_from_missing(
    tmp_path: Path,
) -> None:
    """All registered cells appear at any timestamp; missing != down; decomm excluded from expected."""
    db_path = tmp_path / "dash.db"
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [
                ("S1-1", "S1", "CL-01", "ALPHA", 700, "active", None),
                ("S1-2", "S1", "CL-01", "BRAVO", 1800, "active", None),
                ("S1-3", "S1", "CL-01", "CHARLIE", 2300, "active", None),
                ("S2-1", "S2", "CL-02", "ALPHA", 700, "active", None),
                ("S2-2", "S2", "CL-02", "BRAVO", 1800, "active", None),
                ("S2-3", "S2", "CL-02", "ALPHA", 2300, "decommissioned", "2026-12-08T01:00:00Z"),
            ],
        )
        upsert_kpi_batch(
            conn,
            [
                # Timestamp 01:00Z:
                # S1-1: Available (delta 500M)
                ("S1-1", "2026-12-08T00:55:00Z", 1, 1_000_000_000, 10.0, 10.0, 1, 0, 1, 300),
                ("S1-1", "2026-12-08T01:00:00Z", 2, 1_500_000_000, 15.0, 15.0, 2, 0, 3, 300),
                # S1-2: Sleeping
                ("S1-2", "2026-12-08T01:00:00Z", 3, 2_000_000_000, 2.0, 2.0, 0, 0, 0, 300),
                # S1-3: Partial
                ("S1-3", "2026-12-08T01:00:00Z", 4, 2_000_000_000, 0.2, 20.0, 1, 0, 1, 180),
                # S2-1: Down
                ("S2-1", "2026-12-08T01:00:00Z", 5, 2_000_000_000, 0.0, 0.0, 0, 0, 0, 0),
                # S2-2: Missing at 01:00Z (no row)
                # S2-3: Decommissioned at 01:00Z (no row, decomm_at=01:00Z)
                ("S2-3", "2026-12-08T00:55:00Z", 6, 500_000_000, 10.0, 10.0, 1, 0, 1, 300),
            ],
        )

        nodes, boxes = load_cells_with_topology(conn)
        assert len(nodes) == 6
        assert len(boxes) == 2

        snap = get_topology_snapshot(
            conn,
            ts_utc="2026-12-08T01:00:00Z",
            cells=nodes,
            sleeping_windows={"S1-2": [("2026-12-08T00:30:00Z", "2026-12-08T02:00:00Z")]},
        )
        assert len(snap) == 6
        by_id = {r.cell_id: r for r in snap}
        assert by_id["S1-1"].state == "Available"
        assert by_id["S1-1"].traffic_bytes == 500_000_000
        assert by_id["S1-2"].state == "Sleeping"
        assert by_id["S1-3"].state == "Partial"
        assert by_id["S2-1"].state == "Down"
        assert by_id["S2-2"].state == "Missing"
        assert by_id["S2-3"].state == "Decommissioned"

        counts = summarize_states(snap)
        assert counts == {
            "Available": 1,
            "Sleeping": 1,
            "Partial": 1,
            "Down": 1,
            "Missing": 1,
            "Decommissioned": 1,
        }

        filtered = filter_topology_snapshot(
            snap, clusters=["CL-01"], vendors=["ALPHA", "BRAVO"]
        )
        assert [r.cell_id for r in filtered] == ["S1-1", "S1-2"]

        # Expected active readings over 2 timestamps [00:55Z, 01:00Z]:
        # 5 active cells * 2 = 10 + 1 decommissioned cell active only at 00:55Z = 11 expected.
        # Observed active readings = 6 (S1-1 x2, S1-2, S1-3, S2-1, S2-3@00:55Z).
        expected, observed, missing = compute_expected_vs_observed_active_readings(
            conn, ["2026-12-08T00:55:00Z", "2026-12-08T01:00:00Z"]
        )
        assert expected == 11
        assert observed == 6
        assert missing == 5
    finally:
        conn.close()


def test_filter_incidents() -> None:
    """Incident filters slice cleanly by classification, cluster, site, time, and duration."""
    ci = CellIncident("S1-1", "S1", "CL-01", "2026-12-07T01:00:00Z", "2026-12-07T01:30:00Z", 6, 30)
    inc1 = SiteIncident(
        "INC-1", "S1", "CL-01", "2026-12-07T01:00:00Z", "2026-12-07T01:30:00Z",
        30, ("S1-1",), 1, "unplanned", None, (ci,),
    )
    inc2 = SiteIncident(
        "INC-2", "S2", "CL-02", "2026-12-08T02:00:00Z", "2026-12-08T03:00:00Z",
        60, ("S2-1",), 1, "planned", "CHG-1", (ci,),
    )

    assert len(filter_incidents([inc1, inc2], classifications=["planned"])) == 1
    assert len(filter_incidents([inc1, inc2], clusters=["CL-01"], min_duration_min=20)) == 1
    assert filter_incidents([inc1, inc2], min_duration_min=45) == [inc2]
    assert filter_incidents([inc1, inc2], sites=["S2"], end_utc_max="2026-12-08T00:00:00Z") == []

