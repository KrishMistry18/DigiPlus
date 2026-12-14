"""Reproducible documentation chart generator using actual SQLite analytics.

Generates dark-themed NOC visualizations into `docs/assets/` directly from
`night_shift.db` and live ingestion benchmark runs. Never fabricates data.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timezone

from src.analytics import run_analytics
from src.config import AppConfig
from src.dashboard_data import (
    get_pipeline_health,
    get_sleeping_cell_comparison,
    list_feed_timestamps,
)
from src.db import connect_db
from src.ingest import run_ingestion
from src.traffic import get_traffic_by_hour

# Consistent NOC color palette: navy, cyan, green, amber, red, slate
BG_NAVY = "#0B1120"
PANEL_NAVY = "#111827"
GRID_SLATE = "#1E293B"
TEXT_LIGHT = "#E2E8F0"
TEXT_MUTED = "#94A3B8"
CYAN = "#06B6D4"
GREEN = "#22C55E"
AMBER = "#F59E0B"
RED = "#EF4444"
SLATE = "#64748B"


def _style_ax(ax: plt.Axes, title: str, ylabel: str = "", xlabel: str = "") -> None:
    ax.set_facecolor(PANEL_NAVY)
    ax.set_title(title, color=TEXT_LIGHT, fontsize=12, fontweight="bold", pad=10)
    if xlabel:
        ax.set_xlabel(xlabel, color=TEXT_MUTED, fontsize=10)
    if ylabel:
        ax.set_ylabel(ylabel, color=TEXT_MUTED, fontsize=10)
    ax.tick_params(colors=TEXT_MUTED, labelsize=9)
    for spine in ax.spines.values():
        spine.set_color(GRID_SLATE)
    ax.grid(color=GRID_SLATE, linestyle="--", linewidth=0.6, alpha=0.8)


def _save_fig(fig: plt.Figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160, facecolor=BG_NAVY, bbox_inches="tight")
    plt.close(fig)


def generate_all_charts(
    *,
    db_path: Path,
    out_dir: Path,
    kpi_csv: Path,
    cells_csv: Path,
    maintenance_csv: Path,
) -> list[tuple[Path, dict[str, float]]]:
    """Generate all 6 documentation charts from actual analytics and benchmark runs."""
    cfg = AppConfig(
        kpi_csv=kpi_csv,
        cells_csv=cells_csv,
        maintenance_csv=maintenance_csv,
        db_path=db_path,
    )
    summary = run_analytics(cfg)

    conn = connect_db(db_path)
    try:
        timestamps = list_feed_timestamps(conn, interval_seconds=cfg.interval_seconds)
        hourly_traffic = get_traffic_by_hour(conn, bytes_per_gb=cfg.bytes_per_gb)
        health = get_pipeline_health(
            conn,
            timestamps=timestamps,
            counter_resets=summary.traffic.reset_count,
            valid_prb_rows=summary.prb.valid_count,
            null_prb_rows=summary.prb.null_count,
        )

        top_suspect = max(
            summary.sleeping_cells.high_confidence,
            key=lambda c: c.baseline_bytes,
        )
        suspect_windows = [
            (r.start_utc, r.end_utc)
            for r in summary.sleeping_cells.all_qualifying_runs
            if r.cell_id == top_suspect.cell_id
        ]
        comp = get_sleeping_cell_comparison(
            conn,
            cell_id=top_suspect.cell_id,
            sleeping_windows=suspect_windows,
            sc_cfg=cfg.sleeping_cell,
        )
    finally:
        conn.close()

    generated: list[tuple[Path, dict[str, float]]] = []

    # 1. Ingestion Quality
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2), facecolor=BG_NAVY)
    raw_rows = health.raw_rows or summary.clean_readings_count
    dup_rows = health.duplicate_rows or 0
    cats = ["Raw Stream", "Clean (A1)", "Duplicates (R1)"]
    vals = [raw_rows, summary.clean_readings_count, dup_rows]
    bars = ax1.bar(cats, vals, color=[CYAN, GREEN, AMBER], width=0.55)
    _style_ax(ax1, "KPI Ingestion & R1 Deduplication", ylabel="Row Count")
    for b, v in zip(bars, vals):
        ax1.text(
            b.get_x() + b.get_width() / 2,
            v + max(vals) * 0.02,
            f"{v:,}",
            ha="center",
            color=TEXT_LIGHT,
            fontsize=9,
            fontweight="bold",
        )
    ax1.set_ylim(0, max(vals) * 1.15)

    q_cats = ["Valid PRB", "NULL PRB", "Expected Active", "Observed Active"]
    q_vals = [
        health.valid_prb_rows,
        health.null_prb_rows,
        health.expected_active_readings,
        health.observed_active_readings,
    ]
    bars2 = ax2.bar(q_cats, q_vals, color=[GREEN, SLATE, CYAN, "#38BDF8"], width=0.55)
    _style_ax(ax2, "Data Completeness & PRB Coverage", ylabel="Reading Count")
    for b, v in zip(bars2, q_vals):
        ax2.text(
            b.get_x() + b.get_width() / 2,
            v + max(q_vals) * 0.02,
            f"{v:,}",
            ha="center",
            color=TEXT_LIGHT,
            fontsize=8.5,
            fontweight="bold",
        )
    ax2.set_ylim(0, max(q_vals) * 1.15)
    ax2.tick_params(axis="x", rotation=12)
    p1 = out_dir / "01_ingestion_quality.png"
    _save_fig(fig, p1)
    generated.append((p1, {}))

    # 2. Hourly Network Traffic (48h)
    fig, ax = plt.subplots(figsize=(11, 4.2), facecolor=BG_NAVY)
    hrs = [
        datetime.fromisoformat(r.key.replace("Z", "+00:00")).astimezone(timezone.utc)
        for r in hourly_traffic
    ]
    gbs = [r.total_gb for r in hourly_traffic]
    ax.fill_between(hrs, gbs, color=CYAN, alpha=0.22)
    ax.plot(hrs, gbs, color=CYAN, linewidth=2.0, label="Hourly Traffic (GB)")
    if hrs:
        midnight = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
        ax.axvline(midnight, color=AMBER, linestyle="--", linewidth=1.2, label="Day 1 / Day 2 UTC Boundary")
    _style_ax(ax, f"48-Hour Network Traffic Profile (Total A2: {summary.traffic.total_gb_rounded:,.2f} GB)", ylabel="Traffic (GB)", xlabel="UTC Time")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=6))
    fig.autofmt_xdate(rotation=25)
    ax.legend(facecolor=PANEL_NAVY, edgecolor=GRID_SLATE, labelcolor=TEXT_LIGHT)
    p2 = out_dir / "02_hourly_traffic.png"
    _save_fig(fig, p2)
    generated.append((p2, {}))

    # 3. Planned vs Unplanned Incident Distribution
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2), facecolor=BG_NAVY)
    inc_cats = ["Unplanned (A3)", "Planned"]
    inc_vals = [summary.incidents.unplanned_count, summary.incidents.planned_count]
    bars = ax1.bar(inc_cats, inc_vals, color=[RED, CYAN], width=0.48)
    _style_ax(
        ax1,
        f"Merged Site Incidents ({summary.incidents.total_site_incidents} Total from {summary.incidents.total_cell_incidents} Cell Runs)",
        ylabel="Site Incident Count",
    )
    for b, v in zip(bars, inc_vals):
        ax1.text(
            b.get_x() + b.get_width() / 2,
            v + 0.5,
            str(v),
            ha="center",
            color=TEXT_LIGHT,
            fontsize=11,
            fontweight="bold",
        )
    ax1.set_ylim(0, max(inc_vals) * 1.25)

    unplanned_durs = [
        i.duration_minutes for i in summary.incidents.site_incidents if i.classification == "unplanned"
    ]
    planned_durs = [
        i.duration_minutes for i in summary.incidents.site_incidents if i.classification == "planned"
    ]
    ax2.hist(
        [unplanned_durs, planned_durs],
        bins=range(10, 95, 10),
        color=[RED, CYAN],
        label=["Unplanned", "Planned"],
        alpha=0.85,
        edgecolor=BG_NAVY,
    )
    _style_ax(ax2, "Incident Duration Distribution (Minutes)", ylabel="Count", xlabel="Duration (min)")
    ax2.legend(facecolor=PANEL_NAVY, edgecolor=GRID_SLATE, labelcolor=TEXT_LIGHT)
    p3 = out_dir / "03_incident_distribution.png"
    _save_fig(fig, p3)
    generated.append((p3, {}))

    # 4. Normalized PRB Comparison by Vendor
    fig, ax = plt.subplots(figsize=(9, 4.2), facecolor=BG_NAVY)
    vendors = [v.vendor for v in summary.prb.vendor_summaries]
    means = [v.mean_pct or 0.0 for v in summary.prb.vendor_summaries]
    v_bars = ax.bar(vendors, means, color=[CYAN, GREEN, "#38BDF8"], width=0.45)
    ax.axhline(
        summary.prb.mean_prb_pct,
        color=AMBER,
        linestyle="--",
        linewidth=1.5,
        label=f"Global Unweighted Mean A4 = {summary.prb.mean_prb_rounded:.2f}%",
    )
    _style_ax(ax, "Normalized PRB Utilization by Vendor (R7 Corrected)", ylabel="Mean PRB (%)")
    for b, v in zip(v_bars, summary.prb.vendor_summaries):
        m = v.mean_pct or 0.0
        note = "ratio x100" if v.vendor == "CHARLIE" else "native %"
        ax.text(
            b.get_x() + b.get_width() / 2,
            m + 1.2,
            f"{m:.2f}%\n({v.valid_count:,} valid, {note})",
            ha="center",
            color=TEXT_LIGHT,
            fontsize=9,
            fontweight="bold",
        )
    ax.set_ylim(0, 58)
    ax.legend(facecolor=PANEL_NAVY, edgecolor=GRID_SLATE, labelcolor=TEXT_LIGHT)
    p4 = out_dir / "04_vendor_prb.png"
    _save_fig(fig, p4)
    generated.append((p4, {}))

    # 5. Sleeping-Cell Day-1 vs Day-2 Traffic Comparison
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.4), facecolor=BG_NAVY)
    suspects = sorted(summary.sleeping_cells.high_confidence, key=lambda s: s.baseline_bytes, reverse=True)
    s_ids = [s.cell_id for s in suspects]
    d1_gbs = [s.baseline_gb for s in suspects]
    d2_gbs = [s.actual_gb for s in suspects]
    x_idx = range(len(s_ids))
    ax1.bar([i - 0.18 for i in x_idx], d1_gbs, width=0.35, color=CYAN, label="Day-1 Baseline (GB)")
    ax1.bar([i + 0.18 for i in x_idx], d2_gbs, width=0.35, color=AMBER, label="Day-2 Actual (GB)")
    ax1.set_xticks(list(x_idx))
    ax1.set_xticklabels(s_ids, rotation=15)
    _style_ax(ax1, "All 5 Sleeping-Cell Suspects (Window Totals)", ylabel="Traffic (GB)")
    ax1.legend(facecolor=PANEL_NAVY, edgecolor=GRID_SLATE, labelcolor=TEXT_LIGHT)

    tods = [p.time_of_day for p in comp]
    d1_mb = [p.d1_traffic_mb if p.d1_traffic_mb is not None else float("nan") for p in comp]
    d2_mb = [p.d2_traffic_mb if p.d2_traffic_mb is not None else float("nan") for p in comp]
    ax2.plot(range(len(tods)), d1_mb, color=CYAN, linewidth=1.6, label="Day-1 Baseline (MB)")
    ax2.plot(range(len(tods)), d2_mb, color=AMBER, linewidth=1.6, label="Day-2 Actual (MB)")
    sleep_indices = [i for i, p in enumerate(comp) if p.in_sleeping_window]
    if sleep_indices:
        ax2.axvspan(min(sleep_indices), max(sleep_indices), color=AMBER, alpha=0.18, label="Detected Sleeping Window")
    tick_step = max(1, len(tods) // 8)
    ax2.set_xticks(list(range(0, len(tods), tick_step)))
    ax2.set_xticklabels([tods[i] for i in range(0, len(tods), tick_step)], rotation=25)
    _style_ax(ax2, f"{top_suspect.cell_id} Aligned Day-1 vs Day-2 Profile", ylabel="5-min Traffic (MB)", xlabel="UTC Time of Day")
    ax2.legend(facecolor=PANEL_NAVY, edgecolor=GRID_SLATE, labelcolor=TEXT_LIGHT, fontsize=8.5)
    p5 = out_dir / "05_sleeping_cell_comparison.png"
    _save_fig(fig, p5)
    generated.append((p5, {}))

    # 6. Live Benchmark: 1-worker vs 4-worker Ingestion Throughput
    # Runs inside an isolated temporary directory so the main application DB is untouched.
    bench_stats: dict[str, float] = {}
    with tempfile.TemporaryDirectory() as tmp_dir:
        for w in (1, 4):
            bench_db = Path(tmp_dir) / f"bench_{w}.db"
            if bench_db.resolve() == db_path.resolve():
                raise RuntimeError("Benchmark database path must be isolated from main DB")
            b_cfg = AppConfig(
                kpi_csv=kpi_csv,
                cells_csv=cells_csv,
                maintenance_csv=maintenance_csv,
                db_path=bench_db,
                workers=w,
                batch_size=cfg.batch_size,
                max_in_flight=cfg.max_in_flight,
            )
            res = run_ingestion(b_cfg, reset=True)
            bench_stats[f"w{w}_rps"] = res.rows_per_sec
            bench_stats[f"w{w}_sec"] = res.elapsed_sec

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4.0), facecolor=BG_NAVY)
    w_labels = ["1 Worker", "4 Workers"]
    rps_vals = [bench_stats["w1_rps"], bench_stats["w4_rps"]]
    sec_vals = [bench_stats["w1_sec"], bench_stats["w4_sec"]]

    b_rps = ax1.bar(w_labels, rps_vals, color=[GREEN, CYAN], width=0.45)
    _style_ax(ax1, "Measured Ingestion Throughput", ylabel="Rows / Second")
    for b, v in zip(b_rps, rps_vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + max(rps_vals) * 0.02, f"{v:,.1f} rows/s", ha="center", color=TEXT_LIGHT, fontweight="bold")
    ax1.set_ylim(0, max(rps_vals) * 1.18)

    b_sec = ax2.bar(w_labels, sec_vals, color=[GREEN, CYAN], width=0.45)
    _style_ax(ax2, "Total Ingestion Elapsed Time", ylabel="Seconds")
    for b, v in zip(b_sec, sec_vals):
        ax2.text(b.get_x() + b.get_width() / 2, v + max(sec_vals) * 0.02, f"{v:.3f} s", ha="center", color=TEXT_LIGHT, fontweight="bold")
    ax2.set_ylim(0, max(sec_vals) * 1.18)

    p6 = out_dir / "06_ingest_throughput.png"
    _save_fig(fig, p6)
    generated.append((p6, bench_stats))

    return generated


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate reproducible NOC documentation charts from SQLite analytics."
    )
    parser.add_argument("--db-path", type=Path, default=Path("night_shift.db"))
    parser.add_argument("--out-dir", type=Path, default=Path("docs/assets"))
    parser.add_argument("--kpi-csv", type=Path, default=Path("data/kpi_5min.csv"))
    parser.add_argument("--cells-csv", type=Path, default=Path("data/cells.csv"))
    parser.add_argument("--maintenance-csv", type=Path, default=Path("data/maintenance.csv"))
    args = parser.parse_args()

    outputs = generate_all_charts(
        db_path=args.db_path,
        out_dir=args.out_dir,
        kpi_csv=args.kpi_csv,
        cells_csv=args.cells_csv,
        maintenance_csv=args.maintenance_csv,
    )
    for path, extra in outputs:
        print(f"Generated: {path}")
        if extra:
            print(
                f"  Live benchmark -> 1w: {extra['w1_sec']:.3f}s ({extra['w1_rps']:,.1f} rows/s) | "
                f"4w: {extra['w4_sec']:.3f}s ({extra['w4_rps']:,.1f} rows/s)"
            )


if __name__ == "__main__":
    main()

