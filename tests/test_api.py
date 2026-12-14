"""Focused synthetic tests for the Night Shift Handover FastAPI backend."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import BackendSettings
from backend.main import create_app
from src.db import (
    connect_db,
    init_schema,
    record_ingest_run,
    upsert_cells,
    upsert_kpi_batch,
    upsert_maintenance_windows,
)


def _ts_seq(start_iso: str, count: int) -> list[str]:
    dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    return [(dt + timedelta(minutes=5 * i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(count)]


def _build_synthetic_db(db_path: Path) -> None:
    conn = connect_db(db_path)
    try:
        init_schema(conn)
        upsert_cells(
            conn,
            [
                ("S1-1", "S1", "CL-01", "ALPHA", 700, "active", None),
                ("S1-2", "S1", "CL-01", "BRAVO", 1800, "active", None),
                ("S2-1", "S2", "CL-02", "CHARLIE", 2300, "active", None),
                ("S2-2", "S2", "CL-02", "ALPHA", 700, "decommissioned", "2026-12-08T08:15:00Z"),
            ],
        )
        upsert_maintenance_windows(
            conn,
            [
                (
                    "CHG-100",
                    "S2",
                    "Antenna swap",
                    "2026-12-08 06:30",
                    "2026-12-08 08:30",
                    "2026-12-08T01:00:00Z",
                    "2026-12-08T03:00:00Z",
                )
            ],
        )

        d1_times = _ts_seq("2026-12-07T08:00:00Z", 14)
        d2_times = _ts_seq("2026-12-08T08:00:00Z", 14)
        rows = []
        seq = 1

        # S1-1: sleeping on Day 2 (13 zero-delta full-avail intervals) vs busy Day 1
        c1 = 1_000_000_000
        for idx, ts in enumerate(d1_times):
            if idx > 0:
                c1 += 100_000_000
            rows.append(("S1-1", ts, seq, c1, 50.0, 50.0, 20, 0, 40, 300))
            seq += 1
        c1 += 500_000_000
        for ts in d2_times:
            rows.append(("S1-1", ts, seq, c1, 2.0, 2.0, 0, 0, 0, 300))
            seq += 1

        # S1-2: unplanned 3-interval outage on Day 1 [08:00Z, 08:15Z)
        rows.append(("S1-2", "2026-12-07T08:00:00Z", seq, 100_000_000, 0.0, 0.0, 0, 0, 0, 0))
        seq += 1
        rows.append(("S1-2", "2026-12-07T08:05:00Z", seq, 100_000_000, 0.0, 0.0, 0, 0, 0, 0))
        seq += 1
        rows.append(("S1-2", "2026-12-07T08:10:00Z", seq, 100_000_000, 0.0, 0.0, 0, 0, 0, 0))
        seq += 1
        rows.append(("S1-2", "2026-12-08T08:00:00Z", seq, 250_000_000, 30.0, 30.0, 5, 0, 10, 300))
        seq += 1

        # S2-1: planned 3-interval outage inside CHG-100 [01:30Z, 01:45Z), plus partial avail at 08:00Z
        rows.append(("S2-1", "2026-12-08T01:30:00Z", seq, 300_000_000, 0.0, 0.0, 0, 0, 0, 0))
        seq += 1
        rows.append(("S2-1", "2026-12-08T01:35:00Z", seq, 300_000_000, 0.0, 0.0, 0, 0, 0, 0))
        seq += 1
        rows.append(("S2-1", "2026-12-08T01:40:00Z", seq, 300_000_000, 0.0, 0.0, 0, 0, 0, 0))
        seq += 1
        rows.append(("S2-1", "2026-12-08T08:00:00Z", seq, 400_000_000, None, None, 2, 0, 3, 180))
        seq += 1

        # S2-2: decommissioned at 08:15Z (absent at 08:15Z -> Decommissioned)
        rows.append(("S2-2", "2026-12-08T08:00:00Z", seq, 100_000_000, 20.0, 20.0, 2, 0, 4, 300))

        upsert_kpi_batch(conn, rows)
        record_ingest_run(
            conn,
            started_at_utc="2026-12-09T00:00:00Z",
            finished_at_utc="2026-12-09T00:00:01Z",
            workers=1,
            batch_size=1000,
            raw_rows=len(rows) + 2,
            clean_rows=len(rows),
            duplicate_rows=2,
            elapsed_sec=0.5,
            rows_per_sec=70.0,
        )
    finally:
        conn.close()


def test_missing_database_handling(tmp_path: Path) -> None:
    """Missing DB reports degraded health and returns HTTP 503 on analytics routes."""
    app = create_app(BackendSettings(db_path=tmp_path / "missing.db"))
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "degraded"
    assert body["database_available"] is False

    overview = client.get("/api/overview")
    assert overview.status_code == 503
    assert "not found" in overview.json()["detail"].lower()


def test_empty_database_handling(tmp_path: Path) -> None:
    """Initialized empty database returns clean empty payloads with HTTP 200."""
    db_path = tmp_path / "empty.db"
    conn = connect_db(db_path)
    init_schema(conn)
    conn.close()

    client = TestClient(create_app(BackendSettings(db_path=db_path)))
    assert client.get("/api/health").json()["clean_readings"] == 0
    ov = client.get("/api/overview")
    assert ov.status_code == 200
    assert ov.json()["clean_readings"] == 0
    assert ov.json()["total_traffic_gb"] == 0.0
    assert client.get("/api/incidents").json()["filtered_count"] == 0
    assert client.get("/api/sleeping-cells").json()["high_confidence_count"] == 0


def test_overview_traffic_prb_sites_and_pipeline_health(tmp_path: Path) -> None:
    """Verify overview, hourly/daily traffic, vendor PRB, top sites, and pipeline health."""
    db_path = tmp_path / "synthetic.db"
    _build_synthetic_db(db_path)
    client = TestClient(create_app(BackendSettings(db_path=db_path)))

    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"
    assert h.json()["clean_readings"] == 37

    ov = client.get("/api/overview")
    assert ov.status_code == 200
    data = ov.json()
    assert data["registered_cells"] == 4
    assert data["total_sites"] == 2
    assert data["clean_readings"] == 37
    assert data["unplanned_incidents"] == 1
    assert data["planned_incidents"] == 1
    assert data["sleeping_cell_ids"] == ["S1-1"]

    hourly = client.get("/api/traffic/hourly")
    assert hourly.status_code == 200
    assert len(hourly.json()) >= 2

    daily = client.get("/api/traffic/daily")
    assert daily.status_code == 200
    assert [d["day_utc"] for d in daily.json()] == ["2026-12-07", "2026-12-08"]

    prb = client.get("/api/prb/vendors")
    assert prb.status_code == 200
    assert prb.json()["null_count"] == 1
    assert len(prb.json()["vendors"]) == 3

    sites = client.get("/api/sites/top", params={"limit": 1, "cluster": "CL-01"})
    assert sites.status_code == 200
    assert len(sites.json()) == 1
    assert sites.json()[0]["site_id"] == "S1"

    pipe = client.get("/api/pipeline/health")
    assert pipe.status_code == 200
    assert pipe.json()["raw_rows"] == 39
    assert pipe.json()["duplicate_rows"] == 2


def test_topology_snapshots_and_invalid_inputs(tmp_path: Path) -> None:
    """Verify topology metadata, snapshot filters, state precedence, and 400/404 errors."""
    db_path = tmp_path / "topo.db"
    _build_synthetic_db(db_path)
    client = TestClient(create_app(BackendSettings(db_path=db_path)))

    topo = client.get("/api/topology")
    assert topo.status_code == 200
    assert topo.json()["total_cells"] == 4

    # At 2026-12-08T08:15:00Z: S1-1=Sleeping, S1-2=Missing, S2-1=Missing, S2-2=Decommissioned
    snap = client.get("/api/topology/snapshot", params={"ts": "2026-12-08T08:15:00Z"})
    assert snap.status_code == 200
    by_id = {c["cell_id"]: c for c in snap.json()["cells"]}
    assert by_id["S1-1"]["state"] == "Sleeping"
    assert by_id["S1-2"]["state"] == "Missing"
    assert by_id["S2-2"]["state"] == "Decommissioned"

    # Filtered snapshot by state=Sleeping
    sleep_snap = client.get(
        "/api/topology/snapshot",
        params={"ts": "2026-12-08T08:15:00Z", "state": "Sleeping"},
    )
    assert sleep_snap.status_code == 200
    assert [c["cell_id"] for c in sleep_snap.json()["cells"]] == ["S1-1"]

    # Invalid timestamps -> 400
    assert client.get("/api/topology/snapshot", params={"ts": "bad-ts"}).status_code == 400
    assert (
        client.get("/api/topology/snapshot", params={"ts": "2026-12-08T08:02:00Z"}).status_code
        == 400
    )
    assert (
        client.get("/api/topology/snapshot", params={"state": "Bogus"}).status_code == 400
    )

    # Unknown cell ID -> 404
    assert client.get("/api/cells/UNKNOWN-99/history").status_code == 404
    hist = client.get("/api/cells/S1-1/history")
    assert hist.status_code == 200
    assert hist.json()["total_points"] == 28


def test_incidents_maintenance_and_sleeping_cells_endpoints(tmp_path: Path) -> None:
    """Verify incident filtering, maintenance windows, and sleeping-cell detail endpoints."""
    db_path = tmp_path / "inc_sleep.db"
    _build_synthetic_db(db_path)
    client = TestClient(create_app(BackendSettings(db_path=db_path)))

    all_inc = client.get("/api/incidents")
    assert all_inc.status_code == 200
    assert all_inc.json()["total_site_incidents"] == 2

    planned = client.get("/api/incidents", params={"classification": "planned"})
    assert planned.status_code == 200
    assert planned.json()["filtered_count"] == 1
    assert planned.json()["incidents"][0]["maintenance_ticket"] == "CHG-100"

    assert client.get("/api/incidents", params={"classification": "invalid"}).status_code == 400

    maint = client.get("/api/maintenance")
    assert maint.status_code == 200
    assert maint.json()["count"] == 1
    assert maint.json()["windows"][0]["start_utc"] == "2026-12-08T01:00:00Z"

    sc = client.get("/api/sleeping-cells")
    assert sc.status_code == 200
    assert sc.json()["sleeping_cell_ids"] == ["S1-1"]

    detail = client.get("/api/sleeping-cells/S1-1")
    assert detail.status_code == 200
    assert detail.json()["suspect"]["cell_id"] == "S1-1"
    assert detail.json()["total_points"] == 14

    # Non-sleeping or unknown cell -> 404
    assert client.get("/api/sleeping-cells/S1-2").status_code == 404
    assert client.get("/api/sleeping-cells/UNKNOWN-1").status_code == 404


def test_cache_invalidates_when_database_changes(tmp_path: Path) -> None:
    """Cache refreshes automatically when SQLite DB is modified on disk."""
    db_path = tmp_path / "cache.db"
    _build_synthetic_db(db_path)
    client = TestClient(create_app(BackendSettings(db_path=db_path)))

    assert client.get("/api/overview").json()["clean_readings"] == 37

    conn = connect_db(db_path)
    try:
        upsert_kpi_batch(
            conn,
            [("S1-2", "2026-12-08T08:05:00Z", 999, 260_000_000, 31.0, 31.0, 4, 0, 8, 300)],
        )
    finally:
        conn.close()

    assert client.get("/api/overview").json()["clean_readings"] == 38

