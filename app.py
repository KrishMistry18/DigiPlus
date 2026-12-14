"""Night Shift Handover — Mobile Network Operations Centre Console."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from src.analytics import NetworkAnalyticsSummary, run_analytics
from src.config import AppConfig
from src.dashboard_data import (
    CELL_STATE_COLORS,
    CELL_STATE_ORDER,
    CELL_STATE_SYMBOLS,
    CellTopologyNode,
    ClusterBox,
    PipelineHealthSummary,
    filter_incidents,
    filter_topology_snapshot,
    find_default_topology_timestamp,
    format_utc_and_ist,
    get_all_maintenance_windows,
    get_cell_timeseries,
    get_db_cache_token,
    get_hourly_prb_trend,
    get_pipeline_health,
    get_sleeping_cell_comparison,
    get_topology_snapshot,
    list_feed_timestamps,
    load_cells_with_topology,
    open_readonly_or_existing,
    summarize_states,
)
from src.incidents import MaintenanceWindow, SiteIncident
from src.traffic import (
    get_traffic_by_day,
    get_traffic_by_hour,
    get_traffic_by_site,
    get_traffic_by_vendor,
)

st.set_page_config(
    page_title="Night Shift Handover | Mobile NOC",
    layout="wide",
    initial_sidebar_state="expanded",
)

NOC_CSS = """
<style>
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2rem;
    }
    .noc-header {
        border-left: 4px solid #06B6D4;
        padding: 0.35rem 0 0.35rem 0.9rem;
        margin-bottom: 0.75rem;
    }
    .noc-title {
        font-size: 1.65rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        color: #F8FAFC;
        margin: 0;
    }
    .noc-subtitle {
        font-size: 0.92rem;
        color: #94A3B8;
        margin: 0.1rem 0 0 0;
    }
    .noc-banner {
        background-color: #111827;
        border: 1px solid #1E293B;
        border-radius: 6px;
        padding: 0.55rem 0.9rem;
        color: #CBD5E1;
        font-size: 0.85rem;
        margin-bottom: 1rem;
    }
    div[data-testid="stMetric"] {
        background-color: #111827;
        border: 1px solid #1E293B;
        border-radius: 8px;
        padding: 0.65rem 0.85rem;
    }
</style>
"""

PLOTLY_LAYOUT_DEFAULTS: dict[str, Any] = {
    "template": "plotly_dark",
    "paper_bgcolor": "#0B1120",
    "plot_bgcolor": "#111827",
    "font": {"color": "#E2E8F0", "size": 12},
    "margin": {"l": 48, "r": 24, "t": 44, "b": 40},
}


def _apply_dark_layout(fig: go.Figure, title: str = "", height: int = 360) -> go.Figure:
    fig.update_layout(
        title={"text": title, "font": {"size": 14, "color": "#F1F5F9"}},
        height=height,
        **PLOTLY_LAYOUT_DEFAULTS,
    )
    fig.update_xaxes(gridcolor="#1E293B", zerolinecolor="#334155")
    fig.update_yaxes(gridcolor="#1E293B", zerolinecolor="#334155")
    return fig


@st.cache_data(show_spinner="Loading analytics from SQLite...")
def _cached_bundle(
    db_path_str: str,
    cache_token: tuple[str, int, int, int, int],
) -> dict[str, Any]:
    """Load network analytics, metadata, and overview series keyed by DB file state."""
    del cache_token  # Used purely for Streamlit cache invalidation.
    cfg = AppConfig(db_path=Path(db_path_str))
    summary: NetworkAnalyticsSummary = run_analytics(cfg)

    conn = open_readonly_or_existing(cfg)
    try:
        cells, cluster_boxes = load_cells_with_topology(conn)
        timestamps = list_feed_timestamps(conn, interval_seconds=cfg.interval_seconds)
        hourly_traffic = get_traffic_by_hour(conn, bytes_per_gb=cfg.bytes_per_gb)
        daily_traffic = get_traffic_by_day(conn, bytes_per_gb=cfg.bytes_per_gb)
        site_traffic = get_traffic_by_site(conn, bytes_per_gb=cfg.bytes_per_gb)
        vendor_traffic = get_traffic_by_vendor(conn, bytes_per_gb=cfg.bytes_per_gb)
        hourly_prb = get_hourly_prb_trend(conn)
        maint_windows = get_all_maintenance_windows(conn)

        high_ids = {c.cell_id for c in summary.sleeping_cells.high_confidence}
        sleeping_windows: dict[str, list[tuple[str, str]]] = {}
        for run in summary.sleeping_cells.all_qualifying_runs:
            if run.cell_id in high_ids:
                sleeping_windows.setdefault(run.cell_id, []).append(
                    (run.start_utc, run.end_utc)
                )
        for cid in sleeping_windows:
            sleeping_windows[cid].sort()

        default_ts = find_default_topology_timestamp(conn, timestamps, sleeping_windows)
        pipeline_health: PipelineHealthSummary = get_pipeline_health(
            conn,
            timestamps=timestamps,
            counter_resets=summary.traffic.reset_count,
            valid_prb_rows=summary.prb.valid_count,
            null_prb_rows=summary.prb.null_count,
        )
    finally:
        conn.close()

    return {
        "summary": summary,
        "cells": cells,
        "cluster_boxes": cluster_boxes,
        "timestamps": timestamps,
        "default_ts": default_ts,
        "sleeping_windows": sleeping_windows,
        "hourly_traffic": hourly_traffic,
        "daily_traffic": daily_traffic,
        "site_traffic": site_traffic,
        "vendor_traffic": vendor_traffic,
        "hourly_prb": hourly_prb,
        "maint_windows": maint_windows,
        "pipeline_health": pipeline_health,
    }


@st.cache_data(show_spinner=False)
def _cached_snapshot(
    db_path_str: str,
    cache_token: tuple[str, int, int, int, int],
    ts_utc: str,
    cells: tuple[CellTopologyNode, ...],
    sleeping_windows_items: tuple[tuple[str, tuple[tuple[str, str], ...]], ...],
):
    del cache_token
    cfg = AppConfig(db_path=Path(db_path_str))
    sleep_map = {k: list(v) for k, v in sleeping_windows_items}
    conn = open_readonly_or_existing(cfg)
    try:
        return get_topology_snapshot(
            conn,
            ts_utc=ts_utc,
            cells=cells,
            sleeping_windows=sleep_map,
            interval_seconds=cfg.interval_seconds,
            down_avail_sec_threshold=cfg.down_avail_sec_threshold,
        )
    finally:
        conn.close()


@st.cache_data(show_spinner=False)
def _cached_cell_series(
    db_path_str: str,
    cache_token: tuple[str, int, int, int, int],
    cell_id: str,
    windows: tuple[tuple[str, str], ...],
):
    del cache_token
    cfg = AppConfig(db_path=Path(db_path_str))
    conn = open_readonly_or_existing(cfg)
    try:
        return get_cell_timeseries(conn, cell_id=cell_id, sleeping_windows=windows)
    finally:
        conn.close()


@st.cache_data(show_spinner=False)
def _cached_sleeping_comparison(
    db_path_str: str,
    cache_token: tuple[str, int, int, int, int],
    cell_id: str,
    windows: tuple[tuple[str, str], ...],
):
    del cache_token
    cfg = AppConfig(db_path=Path(db_path_str))
    conn = open_readonly_or_existing(cfg)
    try:
        return get_sleeping_cell_comparison(
            conn, cell_id=cell_id, sleeping_windows=windows, sc_cfg=cfg.sleeping_cell
        )
    finally:
        conn.close()


def _render_header(
    timestamps: list[str],
    summary: NetworkAnalyticsSummary,
) -> None:
    st.markdown(NOC_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="noc-header">
            <p class="noc-title">NIGHT SHIFT HANDOVER</p>
            <p class="noc-subtitle">Mobile Network Operations Centre</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if timestamps:
        coverage = f"{timestamps[0]} to {timestamps[-1]} ({len(timestamps)} x 5-min intervals, 48h historical feed)"
    else:
        coverage = "No intervals ingested"

    st.markdown(
        f'<div class="noc-banner"><strong>Dataset Coverage:</strong> {coverage} '
        f'&nbsp;|&nbsp; <strong>Status:</strong> Historical SQLite dataset verified '
        f'({summary.clean_readings_count:,} clean deduplicated readings)</div>',
        unsafe_allow_html=True,
    )


def _render_network_overview(bundle: dict[str, Any]) -> None:
    summary: NetworkAnalyticsSummary = bundle["summary"]
    cells: list[CellTopologyNode] = bundle["cells"]
    total_sites = len({c.site_id for c in cells})

    st.subheader("Network Overview (Full 48-Hour Global Scope)")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Registered Cells", f"{len(cells):,}")
    c2.metric("Total Sites", f"{total_sites:,}")
    c3.metric("Clean Readings (A1)", f"{summary.clean_readings_count:,}")
    c4.metric(
        "Total Traffic (A2)",
        f"{summary.traffic.total_gb_rounded:,.2f} GB",
        delta=f"{summary.traffic.total_bytes / 1_000_000_000_000:.2f} TB",
        delta_color="off",
    )

    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Mean Normalized PRB (A4)", f"{summary.prb.mean_prb_rounded:.2f}%")
    c6.metric("Unplanned Incidents (A3)", f"{summary.incidents.unplanned_count}")
    c7.metric("Planned Incidents", f"{summary.incidents.planned_count}")
    c8.metric("Sleeping-Cell Suspects (A5)", f"{len(summary.sleeping_cells.high_confidence)}")

    # Handover summary banner derived purely from computed results.
    top_site = bundle["site_traffic"][0] if bundle["site_traffic"] else None
    top_site_txt = (
        f"Top traffic site was **{top_site.key}** ({top_site.total_gb:,.2f} GB)."
        if top_site
        else ""
    )
    st.info(
        f"**Handover Summary:** Across {len(cells)} cells ({total_sites} sites), "
        f"{summary.clean_readings_count:,} clean readings carried **{summary.traffic.total_gb_rounded:,.2f} GB** "
        f"({summary.traffic.reset_count} counter resets) at **{summary.prb.mean_prb_rounded:.2f}%** mean PRB. "
        f"Detected **{summary.incidents.total_site_incidents}** merged site incidents "
        f"(**{summary.incidents.unplanned_count} unplanned**, **{summary.incidents.planned_count} planned**) "
        f"and **{len(summary.sleeping_cells.high_confidence)}** high-confidence sleeping cells "
        f"(`{summary.sleeping_cells.sleeping_cell_ids_csv}`). {top_site_txt}"
    )

    col_left, col_right = st.columns(2)
    with col_left:
        hr_df = pd.DataFrame(
            [
                {"hour_utc": r.key, "traffic_gb": r.total_gb}
                for r in bundle["hourly_traffic"]
            ]
        )
        fig_hr = px.area(
            hr_df,
            x="hour_utc",
            y="traffic_gb",
            color_discrete_sequence=["#06B6D4"],
        )
        fig_hr.update_traces(fillcolor="rgba(6, 182, 212, 0.22)", line={"width": 2})
        fig_hr.update_xaxes(title_text="Hour (UTC)")
        fig_hr.update_yaxes(title_text="Traffic (GB)")
        _apply_dark_layout(fig_hr, "Hourly Network Traffic (48h UTC)", height=340)
        st.plotly_chart(fig_hr, width="stretch")

    with col_right:
        prb_df = pd.DataFrame(
            [
                {"hour_utc": r.hour_utc, "mean_prb_pct": r.mean_prb_pct}
                for r in bundle["hourly_prb"]
            ]
        )
        fig_prb = px.line(
            prb_df,
            x="hour_utc",
            y="mean_prb_pct",
            color_discrete_sequence=["#22C55E"],
        )
        fig_prb.add_hline(
            y=summary.prb.mean_prb_pct,
            line_dash="dot",
            line_color="#06B6D4",
            annotation_text=f"Global Mean {summary.prb.mean_prb_rounded:.2f}%",
            annotation_position="top right",
        )
        fig_prb.update_xaxes(title_text="Hour (UTC)")
        fig_prb.update_yaxes(title_text="Normalized PRB (%)")
        _apply_dark_layout(fig_prb, "Hourly Mean Normalized PRB (48h UTC)", height=340)
        st.plotly_chart(fig_prb, width="stretch")

    c_day, c_inc, c_vend = st.columns(3)
    with c_day:
        day_df = pd.DataFrame(
            [
                {
                    "day": r.key,
                    "traffic_gb": round(r.total_gb, 2),
                    "readings": r.reading_count,
                }
                for r in bundle["daily_traffic"]
            ]
        )
        fig_day = px.bar(
            day_df,
            x="day",
            y="traffic_gb",
            text="traffic_gb",
            color_discrete_sequence=["#06B6D4"],
        )
        fig_day.update_traces(texttemplate="%{text:,.1f} GB", textposition="outside")
        fig_day.update_xaxes(title_text="UTC Date")
        fig_day.update_yaxes(title_text="Traffic (GB)", range=[0, day_df["traffic_gb"].max() * 1.18 if not day_df.empty else 1])
        _apply_dark_layout(fig_day, "Day 1 vs Day 2 Traffic", height=320)
        st.plotly_chart(fig_day, width="stretch")

    with c_inc:
        inc_df = pd.DataFrame(
            [
                {"Classification": "Unplanned", "Count": summary.incidents.unplanned_count},
                {"Classification": "Planned", "Count": summary.incidents.planned_count},
            ]
        )
        fig_inc = px.pie(
            inc_df,
            names="Classification",
            values="Count",
            hole=0.55,
            color="Classification",
            color_discrete_map={"Unplanned": "#EF4444", "Planned": "#06B6D4"},
        )
        fig_inc.update_traces(textinfo="label+value")
        _apply_dark_layout(fig_inc, "Merged Site Incidents Breakdown", height=320)
        st.plotly_chart(fig_inc, width="stretch")

    with c_vend:
        vend_df = pd.DataFrame(
            [
                {
                    "Vendor": v.vendor,
                    "Mean PRB (%)": round(v.mean_pct or 0.0, 2),
                    "Valid Readings": v.valid_count,
                    "Cells": v.cell_count,
                }
                for v in summary.prb.vendor_summaries
            ]
        )
        fig_vend = px.bar(
            vend_df,
            x="Vendor",
            y="Mean PRB (%)",
            text="Mean PRB (%)",
            color="Vendor",
            color_discrete_sequence=["#06B6D4", "#3B82F6", "#22C55E"],
        )
        fig_vend.update_traces(texttemplate="%{text:.2f}%", textposition="outside")
        fig_vend.update_yaxes(range=[0, 60])
        _apply_dark_layout(fig_vend, "Normalized PRB by Vendor", height=320)
        st.plotly_chart(fig_vend, width="stretch")

    top_sites_df = pd.DataFrame(
        [
            {
                "site_id": r.key,
                "traffic_gb": round(r.total_gb, 2),
                "resets": r.reset_count,
            }
            for r in bundle["site_traffic"][:15]
        ]
    )
    if not top_sites_df.empty:
        top_sites_df = top_sites_df.sort_values("traffic_gb", ascending=True)
        fig_sites = px.bar(
            top_sites_df,
            x="traffic_gb",
            y="site_id",
            orientation="h",
            text="traffic_gb",
            color_discrete_sequence=["#0EA5E9"],
        )
        fig_sites.update_traces(texttemplate="%{text:,.1f} GB", textposition="outside")
        fig_sites.update_xaxes(title_text="Total 48h Traffic (GB)")
        fig_sites.update_yaxes(title_text="Site ID")
        _apply_dark_layout(fig_sites, "Top 15 Sites by 48-Hour Traffic", height=420)
        st.plotly_chart(fig_sites, width="stretch")


def _render_topology_figure(
    filtered_rows: list[Any],
    cluster_boxes: list[ClusterBox],
    visible_clusters: set[str],
    ts_utc: str,
) -> go.Figure:
    fig = go.Figure()

    for box in cluster_boxes:
        if visible_clusters and box.cluster not in visible_clusters:
            continue
        fig.add_shape(
            type="rect",
            x0=box.x0,
            x1=box.x1,
            y0=box.y0,
            y1=box.y1,
            line={"color": "#1E293B", "width": 1.2},
            fillcolor="rgba(17, 24, 39, 0.55)",
            layer="below",
        )
        fig.add_annotation(
            x=box.label_x,
            y=box.label_y,
            text=f"<b>{box.cluster}</b>",
            showarrow=False,
            xanchor="left",
            font={"size": 11, "color": "#94A3B8"},
        )

    by_state: dict[str, list[Any]] = {s: [] for s in CELL_STATE_ORDER}
    for row in filtered_rows:
        by_state.setdefault(row.state, []).append(row)

    for state in CELL_STATE_ORDER:
        items = by_state.get(state, [])
        if not items:
            continue
        hover_texts = []
        for r in items:
            avail_str = f"{r.avail_sec} s" if r.avail_sec is not None else "N/A (no reading)"
            prb_str = f"{r.prb_util_pct:.2f}%" if r.prb_util_pct is not None else "N/A"
            traf_str = f"{r.traffic_mb:.2f} MB" if r.traffic_mb is not None else "N/A"
            rrc_str = str(r.rrc_conn) if r.rrc_conn is not None else "N/A"
            hover_texts.append(
                f"<b>{r.cell_id}</b> ({r.state})<br>"
                f"Site: {r.site_id} | Cluster: {r.cluster}<br>"
                f"Vendor: {r.vendor} | Band: {r.band_mhz} MHz<br>"
                f"Timestamp: {r.ts_utc}<br>"
                f"Availability: {avail_str}<br>"
                f"PRB Util: {prb_str}<br>"
                f"Traffic: {traf_str}<br>"
                f"RRC Conn Obs: {rrc_str}"
            )

        fig.add_trace(
            go.Scatter(
                x=[r.topo_x for r in items],
                y=[r.topo_y for r in items],
                mode="markers",
                name=f"{state} ({len(items)})",
                marker={
                    "size": 11,
                    "color": CELL_STATE_COLORS[state],
                    "symbol": CELL_STATE_SYMBOLS[state],
                    "line": {"width": 1.0, "color": "#0B1120"},
                },
                text=hover_texts,
                hovertemplate="%{text}<extra></extra>",
            )
        )

    fig.update_layout(
        title={
            "text": f"Logical Cluster/Site Topology Snapshot — {ts_utc}",
            "font": {"size": 14, "color": "#F1F5F9"},
        },
        height=620,
        template="plotly_dark",
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0B1120",
        font={"color": "#E2E8F0", "size": 12},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
        margin={"l": 16, "r": 16, "t": 68, "b": 16},
    )
    fig.update_xaxes(visible=False, showgrid=False)
    fig.update_yaxes(visible=False, showgrid=False, scaleanchor="x", scaleratio=1.15)
    return fig


def _render_cell_topology(
    bundle: dict[str, Any],
    db_path: Path,
    cache_token: tuple[str, int, int, int, int],
) -> None:
    st.subheader("Interactive Logical Cell Topology (480 Registered Cells)")
    st.caption(
        "Logical layout grouped deterministically by Cluster (CL-01..CL-08) -> Site -> Cell sector. "
        "No geographic coordinates are present in the dataset and none are fabricated."
    )

    timestamps: list[str] = bundle["timestamps"]
    cells: list[CellTopologyNode] = bundle["cells"]
    sleeping_windows: dict[str, list[tuple[str, str]]] = bundle["sleeping_windows"]

    if not timestamps or not cells:
        st.warning("No cell or timestamp data available in the database.")
        return

    default_ts = bundle["default_ts"] or timestamps[0]
    selected_ts = st.select_slider(
        "Select 5-Minute Interval (UTC)",
        options=timestamps,
        value=default_ts,
    )
    st.markdown(f"**Selected Interval:** `{format_utc_and_ist(selected_ts)}`")

    sleeping_tuple = tuple((k, tuple(v)) for k, v in sorted(sleeping_windows.items()))
    snapshot = _cached_snapshot(
        str(db_path),
        cache_token,
        selected_ts,
        tuple(cells),
        sleeping_tuple,
    )

    all_clusters = sorted({c.cluster for c in cells})
    all_vendors = sorted({c.vendor for c in cells})
    all_sites = sorted({c.site_id for c in cells})

    f1, f2, f3, f4 = st.columns(4)
    sel_clusters = f1.multiselect("Cluster Filter", all_clusters, default=[])
    sel_vendors = f2.multiselect("Vendor Filter", all_vendors, default=[])
    sel_sites = f3.multiselect("Site Filter", all_sites, default=[])
    sel_states = f4.multiselect("State Filter", list(CELL_STATE_ORDER), default=[])

    filtered = filter_topology_snapshot(
        snapshot,
        clusters=sel_clusters,
        vendors=sel_vendors,
        sites=sel_sites,
        states=sel_states,
    )
    counts = summarize_states(filtered)

    scols = st.columns(6)
    for idx, state in enumerate(CELL_STATE_ORDER):
        scols[idx].metric(state, counts[state])

    if not filtered:
        st.warning("No cells match the active topology filters at this timestamp.")
        return

    visible_clusters = {r.cluster for r in filtered}
    fig_topo = _render_topology_figure(
        filtered, bundle["cluster_boxes"], visible_clusters, selected_ts
    )
    st.plotly_chart(fig_topo, width="stretch")

    with st.expander("State Classification Precedence & Legend"):
        st.markdown(
            "1. **Decommissioned** (`#334155`, open circle): Timestamp is at or after `decommissioned_at`.\n"
            "2. **Missing** (`#64748B`, open square): Expected active cell has no reading at this interval (never counted as Down).\n"
            "3. **Down** (`#EF4444`, X): `avail_sec == 0`.\n"
            "4. **Sleeping** (`#F59E0B`, diamond): Inside a detected high-confidence sleeping window (including companion runs).\n"
            "5. **Partial** (`#FB923C`, triangle): `0 < avail_sec < 300`.\n"
            "6. **Available** (`#22C55E`, circle): `avail_sec == 300` and not sleeping."
        )

    st.markdown("---")
    st.markdown("#### Selected Cell 48-Hour Detail View")

    anomaly_first = sorted(
        filtered,
        key=lambda r: (
            0 if r.state in ("Down", "Sleeping", "Partial") else 1,
            r.cell_id,
        ),
    )
    cell_options = [r.cell_id for r in anomaly_first]
    selected_cell_id = st.selectbox("Inspect Cell 48h Trend", options=cell_options)

    cell_meta = next(c for c in cells if c.cell_id == selected_cell_id)
    cell_windows = tuple(sleeping_windows.get(selected_cell_id, ()))
    series = _cached_cell_series(
        str(db_path), cache_token, selected_cell_id, cell_windows
    )

    st.caption(
        f"Cell `{cell_meta.cell_id}` | Site `{cell_meta.site_id}` | Cluster `{cell_meta.cluster}` | "
        f"Vendor `{cell_meta.vendor}` | Band `{cell_meta.band_mhz} MHz` | Status `{cell_meta.status}`"
        + (f" (decommissioned_at={cell_meta.decommissioned_at})" if cell_meta.decommissioned_at else "")
    )

    if series:
        df_cell = pd.DataFrame(
            [
                {
                    "ts_utc": p.ts_utc,
                    "traffic_mb": p.traffic_mb,
                    "avail_sec": p.avail_sec,
                    "prb_util_pct": p.prb_util_pct,
                }
                for p in series
            ]
        )
        fig_det = make_subplots(
            rows=3,
            cols=1,
            shared_xaxes=True,
            vertical_spacing=0.07,
            subplot_titles=("Traffic per 5m (MB)", "Availability (sec / 300s)", "Normalized PRB (%)"),
        )
        fig_det.add_trace(
            go.Scatter(
                x=df_cell["ts_utc"],
                y=df_cell["traffic_mb"],
                name="Traffic (MB)",
                line={"color": "#06B6D4", "width": 1.8},
            ),
            row=1,
            col=1,
        )
        fig_det.add_trace(
            go.Scatter(
                x=df_cell["ts_utc"],
                y=df_cell["avail_sec"],
                name="Availability (s)",
                line={"color": "#22C55E", "width": 1.6},
            ),
            row=2,
            col=1,
        )
        fig_det.add_trace(
            go.Scatter(
                x=df_cell["ts_utc"],
                y=df_cell["prb_util_pct"],
                name="PRB (%)",
                line={"color": "#38BDF8", "width": 1.5},
                connectgaps=False,
            ),
            row=3,
            col=1,
        )
        for start_s, end_s in cell_windows:
            fig_det.add_vrect(
                x0=start_s,
                x1=end_s,
                fillcolor="rgba(245, 158, 11, 0.22)",
                line_width=0,
            )
        fig_det.add_vline(
            x=selected_ts,
            line_dash="dash",
            line_color="#E2E8F0",
            line_width=1,
        )
        fig_det.update_layout(
            height=520,
            showlegend=False,
            **PLOTLY_LAYOUT_DEFAULTS,
        )
        fig_det.update_xaxes(gridcolor="#1E293B")
        fig_det.update_yaxes(gridcolor="#1E293B")
        st.plotly_chart(fig_det, width="stretch")


def _incidents_to_csv_bytes(incidents: list[SiteIncident]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "incident_id",
            "site_id",
            "cluster",
            "start_utc",
            "end_utc",
            "duration_minutes",
            "affected_cell_ids",
            "affected_cell_count",
            "classification",
            "maintenance_ticket",
        ]
    )
    for inc in incidents:
        writer.writerow(
            [
                inc.incident_id,
                inc.site_id,
                inc.cluster,
                inc.start_utc,
                inc.end_utc,
                inc.duration_minutes,
                ";".join(inc.affected_cell_ids),
                inc.affected_cell_count,
                inc.classification,
                inc.maintenance_ticket or "",
            ]
        )
    return buf.getvalue().encode("utf-8")


def _render_incident_explorer(bundle: dict[str, Any]) -> None:
    st.subheader("Incident Explorer (Merged Site Outages, Half-Open [start, end))")

    report = bundle["summary"].incidents
    incidents: list[SiteIncident] = report.site_incidents
    maint_windows: dict[str, MaintenanceWindow] = bundle["maint_windows"]
    timestamps: list[str] = bundle["timestamps"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Merged Site Incidents", report.total_site_incidents)
    m2.metric("Unplanned (A3)", report.unplanned_count)
    m3.metric("Planned", report.planned_count)
    m4.metric("Constituent Cell Incidents", report.total_cell_incidents)

    all_clusters = sorted({i.cluster for i in incidents})
    all_sites = sorted({i.site_id for i in incidents})
    max_dur = max((i.duration_minutes for i in incidents), default=60)

    f1, f2, f3 = st.columns(3)
    sel_cls = f1.multiselect(
        "Classification", ["unplanned", "planned"], default=["unplanned", "planned"]
    )
    sel_clusters = f2.multiselect("Cluster", all_clusters, default=[])
    sel_sites = f3.multiselect("Site", all_sites, default=[])

    t_col, d_col = st.columns(2)
    if timestamps:
        t_start, t_end = t_col.select_slider(
            "Incident Window Overlap (UTC)",
            options=timestamps,
            value=(timestamps[0], timestamps[-1]),
        )
    else:
        t_start, t_end = None, None

    dur_min, dur_max = d_col.slider(
        "Duration Range (minutes)",
        min_value=0,
        max_value=max(max_dur, 10),
        value=(0, max(max_dur, 10)),
        step=5,
    )

    filtered = filter_incidents(
        incidents,
        classifications=sel_cls,
        clusters=sel_clusters,
        sites=sel_sites,
        start_utc_min=t_start,
        end_utc_max=t_end,
        min_duration_min=dur_min,
        max_duration_min=dur_max,
    )

    st.caption(
        f"Showing **{len(filtered)}** of {len(incidents)} merged site incidents "
        f"(unplanned={sum(1 for i in filtered if i.classification == 'unplanned')}, "
        f"planned={sum(1 for i in filtered if i.classification == 'planned')})."
    )

    if not filtered:
        st.info("No incidents match the selected filters.")
        return

    tl_df = pd.DataFrame(
        [
            {
                "Incident": f"{i.site_id} ({i.cluster})",
                "Incident ID": i.incident_id,
                "Start": i.start_utc,
                "Finish": i.end_utc,
                "Duration (min)": i.duration_minutes,
                "Classification": i.classification.title(),
                "Cells": ", ".join(i.affected_cell_ids),
                "Ticket": i.maintenance_ticket or "None",
            }
            for i in filtered
        ]
    )
    fig_gantt = px.timeline(
        tl_df,
        x_start="Start",
        x_end="Finish",
        y="Incident",
        color="Classification",
        color_discrete_map={"Unplanned": "#EF4444", "Planned": "#06B6D4"},
        hover_data=["Incident ID", "Duration (min)", "Cells", "Ticket"],
    )
    fig_gantt.update_yaxes(autorange="reversed", title_text="Site (Cluster)")
    fig_gantt.update_xaxes(title_text="UTC Time [start, end)")
    _apply_dark_layout(
        fig_gantt,
        "Site Incident Timeline (Half-Open UTC Intervals)",
        height=max(320, min(720, 26 * len(filtered) + 120)),
    )
    st.plotly_chart(fig_gantt, width="stretch")

    table_df = pd.DataFrame(
        [
            {
                "Incident ID": i.incident_id,
                "Site ID": i.site_id,
                "Cluster": i.cluster,
                "Start UTC": i.start_utc,
                "End UTC": i.end_utc,
                "Duration (min)": i.duration_minutes,
                "Affected Cell IDs": ", ".join(i.affected_cell_ids),
                "Affected Cell Count": i.affected_cell_count,
                "Classification": i.classification,
                "Maintenance Ticket": i.maintenance_ticket or "",
            }
            for i in filtered
        ]
    )
    st.dataframe(table_df, width="stretch", hide_index=True)

    st.download_button(
        label="Download Filtered Incidents CSV",
        data=_incidents_to_csv_bytes(filtered),
        file_name="filtered_incidents.csv",
        mime="text/csv",
    )

    planned_tickets = sorted(
        {i.maintenance_ticket for i in filtered if i.maintenance_ticket}
    )
    if planned_tickets:
        st.markdown("#### Approved Maintenance Window Evidence (Planned Incidents)")
        mw_rows = [
            {
                "Ticket": maint_windows[t].ticket,
                "Site ID": maint_windows[t].site_id,
                "Activity": maint_windows[t].activity,
                "Window Start UTC": maint_windows[t].start_utc,
                "Window End UTC": maint_windows[t].end_utc,
            }
            for t in planned_tickets
            if t in maint_windows
        ]
        st.dataframe(pd.DataFrame(mw_rows), width="stretch", hide_index=True)


def _render_sleeping_cells(
    bundle: dict[str, Any],
    db_path: Path,
    cache_token: tuple[str, int, int, int, int],
) -> None:
    st.subheader("Sleeping Cell Analysis (Day-1 Baseline vs Day-2 Anomaly)")
    sc_report = bundle["summary"].sleeping_cells

    c1, c2, c3 = st.columns(3)
    c1.metric("High-Confidence Suspects (A5)", len(sc_report.high_confidence))
    c2.metric("Borderline Candidates", len(sc_report.borderline))
    c3.metric("Total Qualifying Windows", len(sc_report.all_qualifying_runs))

    st.info(
        "**Measured Observations vs Algorithmic Suspects:** Traffic bytes, `avail_sec`, PRB %, "
        "RRC connection counts, and call attempts are confirmed measured observations from SQLite. "
        "The **sleeping-cell classification** is algorithmically inferred where Day-2 sustained "
        "zero-traffic intervals at 100% availability (`avail_sec == 300`) contrast with strong Day-1 "
        "activity (`>= 500 MB`, `>= 50` summed RRC observations, `>= 50` call attempts, `>= 15%` PRB over `>= 60 min`). "
        "Naturally idle overnight cells are excluded because their matching Day-1 baseline carries "
        "`<= 26.01 MB` (`<= 6` summed RRC connection observations). "
        "Note: RRC values represent summed 5-minute connection observations across the interval, not unique users."
    )

    if not sc_report.high_confidence:
        st.warning("No high-confidence sleeping cells detected.")
        return

    ranked_rows = [
        {
            "Cell ID": c.cell_id,
            "Site ID": c.site_id,
            "Cluster": c.cluster,
            "Vendor": c.vendor,
            "Primary Start UTC": c.start_utc,
            "Primary End UTC": c.end_utc,
            "Duration (min)": c.duration_minutes,
            "Avail (%)": round(c.availability_pct, 1),
            "D1 Traffic (GB)": round(c.baseline_gb, 2),
            "D2 Traffic (GB)": round(c.actual_gb, 2),
            "D1 Summed RRC Obs": c.baseline_rrc_conn,
            "D2 Summed RRC Obs": c.actual_rrc_conn,
            "D1 Call Attempts": c.baseline_call_attempts,
            "D2 Call Attempts": c.actual_call_attempts,
            "D1 Avg PRB (%)": round(c.baseline_avg_prb or 0.0, 2),
            "D2 Avg PRB (%)": round(c.actual_avg_prb or 0.0, 2),
            "Detection Rationale": c.detection_rationale,
        }
        for c in sorted(
            sc_report.high_confidence, key=lambda x: x.baseline_bytes, reverse=True
        )
    ]
    st.markdown("#### Ranked High-Confidence Sleeping-Cell Suspects")
    st.dataframe(pd.DataFrame(ranked_rows), width="stretch", hide_index=True)

    with st.expander("All Detected Qualifying Sleeping Windows (Including Companion Runs)"):
        all_runs_df = pd.DataFrame(
            [
                {
                    "Cell ID": r.cell_id,
                    "Site ID": r.site_id,
                    "Window Start UTC": r.start_utc,
                    "Window End UTC": r.end_utc,
                    "Duration (min)": r.duration_minutes,
                    "Confidence": r.confidence,
                    "D1 Traffic (GB)": round(r.baseline_gb, 2),
                    "D2 Traffic (GB)": round(r.actual_gb, 2),
                    "D1 Summed RRC Obs": r.baseline_rrc_conn,
                    "D1 Call Attempts": r.baseline_call_attempts,
                }
                for r in sc_report.all_qualifying_runs
            ]
        )
        st.dataframe(all_runs_df, width="stretch", hide_index=True)

    st.markdown("---")
    suspect_ids = [c.cell_id for c in sc_report.high_confidence]
    selected_suspect = st.selectbox(
        "Select Sleeping-Cell Suspect for Day-1 vs Day-2 Evidence",
        options=suspect_ids,
    )
    suspect_obj = next(c for c in sc_report.high_confidence if c.cell_id == selected_suspect)
    st.markdown(f"**Rationale:** {suspect_obj.detection_rationale}")

    windows = tuple(bundle["sleeping_windows"].get(selected_suspect, ()))
    comp = _cached_sleeping_comparison(
        str(db_path), cache_token, selected_suspect, windows
    )
    if comp:
        comp_df = pd.DataFrame(
            [
                {
                    "tod": p.time_of_day,
                    "d1_mb": p.d1_traffic_mb,
                    "d2_mb": p.d2_traffic_mb,
                    "d2_avail_sec": p.d2_avail_sec,
                    "d1_rrc": p.d1_rrc_conn,
                    "d2_rrc": p.d2_rrc_conn,
                    "d1_prb": p.d1_prb_pct,
                    "d2_prb": p.d2_prb_pct,
                }
                for p in comp
            ]
        )

        fig_cmp = make_subplots(
            rows=3,
            cols=1,
            shared_xaxes=True,
            vertical_spacing=0.07,
            subplot_titles=(
                f"{selected_suspect} — Day 1 vs Day 2 Traffic (MB per 5m)",
                "Day 1 vs Day 2 Summed RRC Connection Observations",
                "Day 1 vs Day 2 Normalized PRB (%) & Day-2 Availability",
            ),
        )
        fig_cmp.add_trace(
            go.Scatter(x=comp_df["tod"], y=comp_df["d1_mb"], name="Day 1 Traffic (MB)", line={"color": "#06B6D4"}),
            row=1,
            col=1,
        )
        fig_cmp.add_trace(
            go.Scatter(x=comp_df["tod"], y=comp_df["d2_mb"], name="Day 2 Traffic (MB)", line={"color": "#F59E0B"}),
            row=1,
            col=1,
        )
        fig_cmp.add_trace(
            go.Scatter(x=comp_df["tod"], y=comp_df["d1_rrc"], name="Day 1 RRC Obs", line={"color": "#38BDF8"}),
            row=2,
            col=1,
        )
        fig_cmp.add_trace(
            go.Scatter(x=comp_df["tod"], y=comp_df["d2_rrc"], name="Day 2 RRC Obs", line={"color": "#FB923C"}),
            row=2,
            col=1,
        )
        fig_cmp.add_trace(
            go.Scatter(x=comp_df["tod"], y=comp_df["d1_prb"], name="Day 1 PRB (%)", line={"color": "#22C55E"}),
            row=3,
            col=1,
        )
        fig_cmp.add_trace(
            go.Scatter(x=comp_df["tod"], y=comp_df["d2_prb"], name="Day 2 PRB (%)", line={"color": "#EF4444"}),
            row=3,
            col=1,
        )

        for start_s, end_s in windows:
            t0_hm = start_s[11:16]
            t1_hm = end_s[11:16]
            fig_cmp.add_vrect(
                x0=t0_hm,
                x1=t1_hm,
                fillcolor="rgba(245, 158, 11, 0.22)",
                line_width=0,
                annotation_text="Sleeping Window" if start_s == windows[0][0] else "",
                annotation_position="top left",
            )

        fig_cmp.update_layout(
            height=600,
            legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
            **PLOTLY_LAYOUT_DEFAULTS,
        )
        fig_cmp.update_xaxes(title_text="Time of Day (UTC HH:MM)", row=3, col=1, gridcolor="#1E293B", nticks=24)
        fig_cmp.update_yaxes(gridcolor="#1E293B")
        st.plotly_chart(fig_cmp, width="stretch")


def _render_pipeline_health(bundle: dict[str, Any]) -> None:
    st.subheader("Pipeline Health & Data Quality")
    health: PipelineHealthSummary = bundle["pipeline_health"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Raw Readings (Latest Run)", f"{health.raw_rows:,}" if health.raw_rows is not None else "N/A")
    c2.metric("Clean Deduplicated Readings", f"{health.clean_rows:,}")
    c3.metric("Duplicates Removed (R1)", f"{health.duplicate_rows:,}" if health.duplicate_rows is not None else "N/A")
    c4.metric("Counter Resets (R3)", f"{health.counter_resets:,}")

    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Valid PRB Readings", f"{health.valid_prb_rows:,}")
    c6.metric("Missing (NULL) PRB Readings", f"{health.null_prb_rows:,}")
    c7.metric("Expected Active Readings", f"{health.expected_active_readings:,}")
    c8.metric(
        "Observed Active Readings",
        f"{health.observed_active_readings:,}",
        delta=f"-{health.missing_active_readings:,} missing",
        delta_color="off",
    )

    st.markdown("#### Vendor PRB Normalization Evidence (R7)")
    st.markdown(
        "Profiling of `data/kpi_5min.csv` proved that the data dictionary swapped **BRAVO** and **CHARLIE**: "
        "**ALPHA** (`max=99.5`) and **BRAVO** (`max=99.5`) report percentages (`scale=1.0`), "
        "whereas **CHARLIE** (`max=0.995`) reports ratios (`scale=100.0`)."
    )

    st.markdown("#### Ingestion Run History & Measured Throughput")
    if health.ingest_history:
        hist_df = pd.DataFrame(health.ingest_history)
        st.dataframe(hist_df, width="stretch", hide_index=True)
    else:
        st.info("No ingest_runs telemetry recorded.")

    st.caption(
        "Documented Phase 1 benchmark on data/kpi_5min.csv (batch_size=10,000, max_in_flight=8): "
        "1 worker = 7.135s (39,044.0 rows/s), 4 workers = 8.790s (31,689.5 rows/s)."
    )


def main() -> None:
    cfg = AppConfig()
    db_path = cfg.db_path

    if not db_path.exists():
        st.markdown(NOC_CSS, unsafe_allow_html=True)
        st.error(
            f"Database `{db_path}` not found. Run Phase 1 ingestion first before launching the console:\n\n"
            "```powershell\npython -m src.ingest --workers 4 --reset\n```"
        )
        st.stop()

    with st.sidebar:
        st.markdown("### NOC Navigation")
        view = st.radio(
            "Select View",
            options=[
                "Network Overview",
                "Cell Topology",
                "Incident Explorer",
                "Sleeping Cell Analysis",
                "Pipeline Health",
            ],
            label_visibility="collapsed",
        )
        st.markdown("---")
        if st.button("Refresh Database Cache"):
            st.cache_data.clear()
            st.rerun()
        st.caption(f"SQLite source: `{db_path}`")

    cache_token = get_db_cache_token(db_path)
    bundle = _cached_bundle(str(db_path), cache_token)

    _render_header(bundle["timestamps"], bundle["summary"])

    if view == "Network Overview":
        _render_network_overview(bundle)
    elif view == "Cell Topology":
        _render_cell_topology(bundle, db_path, cache_token)
    elif view == "Incident Explorer":
        _render_incident_explorer(bundle)
    elif view == "Sleeping Cell Analysis":
        _render_sleeping_cells(bundle, db_path, cache_token)
    elif view == "Pipeline Health":
        _render_pipeline_health(bundle)


if __name__ == "__main__":
    main()

