"""Independent in-memory CSV reference validation script.

IMPORTANT DISTINCTION FROM PRODUCTION PIPELINE:
- This script reads raw CSV files directly using Python's standard library
  without importing ANY production module from `src/`.
- It stores deduplicated rows in memory solely as an independent cross-check
  oracle against the production bounded-streaming + SQLite pipeline.
- Never hardcode expected answer values in this verification logic.
"""

from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IST_TZ = timezone(timedelta(hours=5, minutes=30), name="IST")
BYTES_PER_GB = 1_000_000_000
STEP_SECONDS = 300


def _parse_utc(ts_str: str) -> datetime:
    raw = ts_str.strip()
    norm = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    return datetime.fromisoformat(norm).astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ist_to_utc(ts_str: str) -> datetime:
    dt = datetime.fromisoformat(ts_str.strip())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST_TZ)
    return dt.astimezone(timezone.utc)


def compute_independent_reference(
    *,
    kpi_csv: Path,
    cells_csv: Path,
    maintenance_csv: Path,
    baseline_db: Path | None = None,
    late_csv: Path | None = None,
    min_down_intervals: int = 2,
) -> dict[str, object]:
    """Independently compute metrics directly from CSVs or baseline SQLite + late CSV."""
    # 1. Load cell metadata
    cells: dict[str, dict[str, str]] = {}
    with cells_csv.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cid = row["cell_id"].strip()
            cells[cid] = {
                "site_id": row["site_id"].strip(),
                "cluster": row["cluster"].strip(),
                "vendor": row["vendor"].strip(),
                "decommissioned_at": (
                    _format_utc(_parse_utc(row["decommissioned_at"]))
                    if (row.get("decommissioned_at") or "").strip()
                    else ""
                ),
            }

    # 2. Load maintenance windows (convert IST -> UTC)
    maint_by_site: dict[str, list[tuple[str, datetime, datetime]]] = defaultdict(list)
    with maintenance_csv.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            maint_by_site[row["site_id"].strip()].append(
                (
                    row["ticket"].strip(),
                    _parse_ist_to_utc(row["start_ist"]),
                    _parse_ist_to_utc(row["end_ist"]),
                )
            )

    # 3. Build deduplicated (cell_id, ts) -> (seq, dl, prb_raw_or_pct_scaled, rrc, drops, calls, avail)
    raw_rows = 0
    dedup: dict[tuple[str, str], tuple[int, int, str, int, int, int, int]] = {}
    vendor_gt_1: dict[str, int] = defaultdict(int)
    vendor_seen: set[str] = set()
    baseline_pre_normalized = baseline_db is not None

    if baseline_db is not None:
        uri = f"{baseline_db.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            for cid, ts_utc, seq, dl, prb_pct_val, rrc, drops, calls, avail in conn.execute(
                "SELECT cell_id, ts, ingest_seq, dl_bytes_total, prb_util_pct, rrc_conn, drop_calls, call_attempts, avail_sec FROM kpi_readings;"
            ):
                vendor = cells[cid]["vendor"]
                vendor_seen.add(vendor)
                prb_s = "" if prb_pct_val is None else repr(float(prb_pct_val))
                dedup[(cid, ts_utc)] = (
                    int(seq),
                    int(dl),
                    prb_s,
                    int(rrc),
                    int(drops),
                    int(calls),
                    int(avail),
                )
            raw_rows = len(dedup)
        finally:
            conn.close()
    else:
        with kpi_csv.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                raw_rows += 1
                cid = row["cell_id"].strip()
                ts_utc = _format_utc(_parse_utc(row["ts"]))
                seq = int(row["ingest_seq"])
                dl = int(row["dl_bytes_total"])
                prb_s = (row.get("prb_util") or "").strip()
                rrc = int(row["rrc_conn"])
                drops = int(row["drop_calls"])
                calls = int(row["call_attempts"])
                avail = int(row["avail_sec"])

                vendor = cells[cid]["vendor"]
                vendor_seen.add(vendor)
                if prb_s != "" and float(prb_s) > 1.0:
                    vendor_gt_1[vendor] += 1

                key = (cid, ts_utc)
                existing = dedup.get(key)
                if existing is None or seq > existing[0]:
                    dedup[key] = (seq, dl, prb_s, rrc, drops, calls, avail)

    # Infer PRB scale dynamically from raw distribution (ratios have 0 values > 1.0)
    if not baseline_pre_normalized:
        vendor_scale = {
            v: (1.0 if vendor_gt_1[v] > 0 else 100.0) for v in vendor_seen
        }
    else:
        # When starting from pre-normalized baseline snapshot, infer late CSV scale from late rows
        late_gt_1: dict[str, int] = defaultdict(int)
        if late_csv is not None:
            with late_csv.open("r", newline="", encoding="utf-8") as lf:
                for lrow in csv.DictReader(lf):
                    prb_s = (lrow.get("prb_util") or "").strip()
                    v = cells[lrow["cell_id"].strip()]["vendor"]
                    if prb_s != "" and float(prb_s) > 1.0:
                        late_gt_1[v] += 1
        vendor_scale = {
            v: (1.0 if late_gt_1[v] > 0 else 100.0) for v in vendor_seen
        }

    late_inserted = 0
    late_replaced = 0
    late_ignored = 0
    if late_csv is not None:
        with late_csv.open("r", newline="", encoding="utf-8") as lf:
            for row in csv.DictReader(lf):
                raw_rows += 1
                cid = row["cell_id"].strip()
                ts_utc = _format_utc(_parse_utc(row["ts"]))
                seq = int(row["ingest_seq"])
                dl = int(row["dl_bytes_total"])
                prb_raw = (row.get("prb_util") or "").strip()
                rrc = int(row["rrc_conn"])
                drops = int(row["drop_calls"])
                calls = int(row["call_attempts"])
                avail = int(row["avail_sec"])
                vendor = cells[cid]["vendor"]

                if baseline_pre_normalized:
                    prb_store = "" if prb_raw == "" else repr(float(prb_raw) * vendor_scale[vendor])
                else:
                    prb_store = prb_raw

                key = (cid, ts_utc)
                existing = dedup.get(key)
                if existing is None:
                    dedup[key] = (seq, dl, prb_store, rrc, drops, calls, avail)
                    late_inserted += 1
                elif seq > existing[0]:
                    dedup[key] = (seq, dl, prb_store, rrc, drops, calls, avail)
                    late_replaced += 1
                else:
                    late_ignored += 1

    clean_rows = len(dedup)
    duplicate_rows = raw_rows - clean_rows

    # 4. Chronological per-cell grouping for Traffic (R3), Outages (R4), PRB (R7), Sleeping (A5)
    by_cell: dict[str, list[tuple[str, int, float | None, int, int, int]]] = defaultdict(list)
    prb_sum = 0.0
    prb_valid = 0
    prb_null = 0

    for (cid, ts_utc), (_, dl, prb_s, rrc, _, calls, avail) in dedup.items():
        vendor = cells[cid]["vendor"]
        if prb_s == "":
            prb_pct: float | None = None
            prb_null += 1
        else:
            prb_pct = float(prb_s) if baseline_pre_normalized else float(prb_s) * vendor_scale[vendor]
            prb_sum += prb_pct
            prb_valid += 1
        by_cell[cid].append((ts_utc, dl, prb_pct, rrc, calls, avail))

    total_bytes = 0
    reset_count = 0
    cell_traffic_map: dict[str, dict[str, tuple[int, float | None, int, int, int]]] = {}
    cell_incidents_by_site: dict[str, list[tuple[datetime, datetime, str]]] = defaultdict(list)
    cell_incident_count = 0

    step = timedelta(seconds=STEP_SECONDS)

    for cid, obs_list in by_cell.items():
        obs_list.sort(key=lambda x: x[0])
        site_id = cells[cid]["site_id"]

        prev_dl: int | None = None
        per_ts: dict[str, tuple[int, float | None, int, int, int]] = {}
        down_start: datetime | None = None
        down_last: datetime | None = None
        down_len = 0

        def _flush_down() -> None:
            nonlocal cell_incident_count
            if down_start is not None and down_last is not None and down_len >= min_down_intervals:
                cell_incident_count += 1
                cell_incidents_by_site[site_id].append(
                    (down_start, down_last + step, cid)
                )

        for ts_utc, dl, prb_pct, rrc, calls, avail in obs_list:
            if prev_dl is None:
                delta = 0
            elif dl >= prev_dl:
                delta = dl - prev_dl
            else:
                delta = dl
                reset_count += 1
            prev_dl = dl
            total_bytes += delta
            per_ts[ts_utc] = (delta, prb_pct, rrc, calls, avail)

            if avail == 0:
                ts_dt = _parse_utc(ts_utc)
                if down_start is None:
                    down_start = ts_dt
                    down_last = ts_dt
                    down_len = 1
                elif down_last is not None and (ts_dt - down_last) == step:
                    down_last = ts_dt
                    down_len += 1
                else:
                    _flush_down()
                    down_start = ts_dt
                    down_last = ts_dt
                    down_len = 1
            else:
                _flush_down()
                down_start = None
                down_last = None
                down_len = 0

        _flush_down()
        cell_traffic_map[cid] = per_ts

    # 5. Merge site incidents (strict overlap start < prev_end) and classify planned vs unplanned
    planned_count = 0
    unplanned_count = 0
    for site_id, ivs in cell_incidents_by_site.items():
        ivs.sort(key=lambda x: (x[0], x[1]))
        cur_s, cur_e, _ = ivs[0]
        merged: list[tuple[datetime, datetime]] = []
        for s, e, _ in ivs[1:]:
            if s < cur_e:
                if e > cur_e:
                    cur_e = e
            else:
                merged.append((cur_s, cur_e))
                cur_s, cur_e = s, e
        merged.append((cur_s, cur_e))

        site_maint = maint_by_site.get(site_id, [])
        for ms, me in merged:
            if any(ws <= ms and me <= we for _, ws, we in site_maint):
                planned_count += 1
            else:
                unplanned_count += 1

    # 6. Independent sleeping-cell detection (Day 2 vs matching Day 1 intervals)
    d1_prefix = "2026-12-07"
    d2_prefix = "2026-12-08"
    day_shift = timedelta(days=(date.fromisoformat(d2_prefix) - date.fromisoformat(d1_prefix)).days)
    sleeping_cells: list[str] = []

    for cid, ts_map in sorted(cell_traffic_map.items()):
        decomm = cells[cid]["decommissioned_at"]
        d2_keys = sorted(
            ts for ts in ts_map if ts.startswith(d2_prefix) and (not decomm or ts < decomm)
        )
        run: list[str] = []
        runs: list[list[str]] = []
        for ts in d2_keys:
            delta, _, _, _, avail = ts_map[ts]
            if delta == 0 and avail == STEP_SECONDS:
                if not run or (_parse_utc(ts) - _parse_utc(run[-1])) == step:
                    run.append(ts)
                else:
                    runs.append(run)
                    run = [ts]
            else:
                if run:
                    runs.append(run)
                    run = []
        if run:
            runs.append(run)

        cell_is_sleeping = False
        for r_keys in runs:
            if len(r_keys) < 12:
                continue
            b_matched = 0
            b_bytes = 0
            b_rrc = 0
            b_calls = 0
            b_prbs: list[float] = []
            for ts2 in r_keys:
                ts1 = _format_utc(_parse_utc(ts2) - day_shift)
                if ts1 in ts_map:
                    d1_delta, d1_prb, d1_rrc, d1_calls, _ = ts_map[ts1]
                    b_matched += 1
                    b_bytes += d1_delta
                    b_rrc += d1_rrc
                    b_calls += d1_calls
                    if d1_prb is not None:
                        b_prbs.append(d1_prb)

            if (
                b_matched >= max(1, len(r_keys) // 2)
                and b_bytes >= 500_000_000
                and b_rrc >= 50
                and b_calls >= 50
                and b_prbs
                and (sum(b_prbs) / len(b_prbs)) >= 15.0
            ):
                cell_is_sleeping = True
                break
        if cell_is_sleeping:
            sleeping_cells.append(cid)

    total_gb_rounded = round(total_bytes / BYTES_PER_GB, 2)
    mean_prb_rounded = round(prb_sum / prb_valid, 2) if prb_valid else 0.0

    return {
        "raw_rows": raw_rows,
        "clean_rows": clean_rows,
        "duplicate_rows": duplicate_rows,
        "total_bytes": total_bytes,
        "total_gb_rounded": total_gb_rounded,
        "reset_count": reset_count,
        "cell_incidents": cell_incident_count,
        "site_incidents": planned_count + unplanned_count,
        "planned_incidents": planned_count,
        "unplanned_incidents": unplanned_count,
        "valid_prb": prb_valid,
        "null_prb": prb_null,
        "mean_prb_rounded": mean_prb_rounded,
        "sleeping_cells_csv": ",".join(sorted(sleeping_cells)),
        "vendor_scale": vendor_scale,
        "late_inserted": late_inserted,
        "late_replaced": late_replaced,
        "late_ignored": late_ignored,
    }


def fetch_production_analytics(
    db_path: Path, min_down_intervals: int | None = None
) -> dict[str, object]:
    """Run `python -m src.analytics` in a subprocess and parse reported metrics."""
    cmd = [sys.executable, "-m", "src.analytics", "--db-path", str(db_path)]
    if min_down_intervals is not None:
        cmd.extend(["--min-down-intervals", str(min_down_intervals)])
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
    )
    out = proc.stdout

    a1_m = re.search(r"A1 \(Clean readings\)\s*:\s*(\d+)", out)
    a2_m = re.search(
        r"A2 \(Total traffic, GB\)\s*:\s*([\d.]+)\s*\(exact bytes=([\d,]+),\s*resets=(\d+)\)",
        out,
    )
    a3_m = re.search(
        r"A3 \(Unplanned incidents\)\s*:\s*(\d+)\s*\(total site=(\d+),\s*planned=(\d+),\s*cell-level=(\d+)\)",
        out,
    )
    a4_m = re.search(
        r"A4 \(Mean normalized PRB, %\)\s*:\s*([\d.]+)\s*\(exact=[\d.]+,\s*valid=([\d,]+),\s*null=([\d,]+)\)",
        out,
    )
    a5_m = re.search(r"A5 \(Sleeping cell IDs\)\s*:\s*(.+)", out)

    if not all((a1_m, a2_m, a3_m, a4_m, a5_m)):
        raise RuntimeError(f"Could not parse production analytics output:\n{out}")

    assert a1_m and a2_m and a3_m and a4_m and a5_m
    a5_val = a5_m.group(1).strip()
    if a5_val == "(none)":
        a5_val = ""

    return {
        "clean_rows": int(a1_m.group(1)),
        "total_gb_rounded": float(a2_m.group(1)),
        "total_bytes": int(a2_m.group(2).replace(",", "")),
        "reset_count": int(a2_m.group(3)),
        "unplanned_incidents": int(a3_m.group(1)),
        "site_incidents": int(a3_m.group(2)),
        "planned_incidents": int(a3_m.group(3)),
        "cell_incidents": int(a3_m.group(4)),
        "mean_prb_rounded": float(a4_m.group(1)),
        "valid_prb": int(a4_m.group(2).replace(",", "")),
        "null_prb": int(a4_m.group(3).replace(",", "")),
        "sleeping_cells_csv": a5_val,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Independent CSV reference verification against production analytics."
    )
    parser.add_argument("--kpi-csv", type=Path, default=Path("data/kpi_5min.csv"))
    parser.add_argument("--cells-csv", type=Path, default=Path("data/cells.csv"))
    parser.add_argument("--maintenance-csv", type=Path, default=Path("data/maintenance.csv"))
    parser.add_argument("--db-path", type=Path, default=Path("night_shift.db"))
    parser.add_argument("--baseline-db", type=Path, default=None)
    parser.add_argument("--late-csv", type=Path, default=None)
    parser.add_argument("--min-down-intervals", type=int, default=None)
    args = parser.parse_args()

    effective_min_down = args.min_down_intervals if args.min_down_intervals is not None else 2
    ref_kwargs: dict[str, object] = {
        "kpi_csv": args.kpi_csv,
        "cells_csv": args.cells_csv,
        "maintenance_csv": args.maintenance_csv,
    }
    if args.baseline_db is not None:
        ref_kwargs["baseline_db"] = args.baseline_db
    if args.late_csv is not None:
        ref_kwargs["late_csv"] = args.late_csv
    if args.min_down_intervals is not None:
        ref_kwargs["min_down_intervals"] = args.min_down_intervals

    ref = compute_independent_reference(**ref_kwargs)  # type: ignore[arg-type]
    prod = (
        fetch_production_analytics(args.db_path)
        if args.min_down_intervals is None
        else fetch_production_analytics(args.db_path, min_down_intervals=effective_min_down)
    )

    checks = [
        ("A1 (Clean readings)", "clean_rows"),
        ("A2 (Total traffic GB)", "total_gb_rounded"),
        ("A2 exact integer bytes", "total_bytes"),
        ("A2 counter resets", "reset_count"),
        ("A3 (Unplanned incidents)", "unplanned_incidents"),
        ("A3 planned incidents", "planned_incidents"),
        ("A3 merged site incidents", "site_incidents"),
        ("A3 cell-level incidents", "cell_incidents"),
        ("A4 (Mean normalized PRB %)", "mean_prb_rounded"),
        ("A4 valid PRB readings", "valid_prb"),
        ("A4 NULL PRB readings", "null_prb"),
        ("A5 (Sleeping cell IDs)", "sleeping_cells_csv"),
    ]

    print("\n=== Independent Reference vs Production Pipeline Verification ===")
    print(f"Inferred vendor PRB scales (independent): {ref['vendor_scale']}")
    if args.late_csv is not None:
        print(
            f"Late CSV changes: inserted={ref['late_inserted']}, "
            f"replaced={ref['late_replaced']}, ignored={ref['late_ignored']}"
        )
    print(f"Raw CSV rows: {ref['raw_rows']:,} | Duplicates removed: {ref['duplicate_rows']:,}\n")

    all_passed = True
    for label, key in checks:
        r_val = ref[key]
        p_val = prod[key]
        passed = r_val == p_val
        if not passed:
            all_passed = False
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {label:30s} | ref={r_val} | prod={p_val}")

    print("\nOverall Verification:", "PASS" if all_passed else "FAIL")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

