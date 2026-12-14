import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, nocApi } from "../api/client";
import { ChartTooltip } from "../components/ChartTooltip";
import { KpiCard } from "../components/KpiCard";
import { EmptyState, ErrorBanner, PageSkeleton } from "../components/LoadingSkeleton";
import { useNoc } from "../context/NocContext";
import type {
  DailyTrafficPoint,
  HourlyTrafficPoint,
  PipelineHealthResponse,
  TopSiteSchema,
  VendorPrbResponse,
} from "../types/api";
import { formatNumber, formatUtcShort } from "../utils/format";

type HourlyWindow = "all" | "2026-12-07" | "2026-12-08";

export const NetworkOverviewPage: React.FC = () => {
  const navigate = useNavigate();
  const { overview, loading: headerLoading, error: headerError, refreshTick, refreshAll } =
    useNoc();

  const [hourly, setHourly] = useState<HourlyTrafficPoint[]>([]);
  const [daily, setDaily] = useState<DailyTrafficPoint[]>([]);
  const [vendorPrb, setVendorPrb] = useState<VendorPrbResponse | null>(null);
  const [topSites, setTopSites] = useState<TopSiteSchema[]>([]);
  const [pipelineHealth, setPipelineHealth] = useState<PipelineHealthResponse | null>(null);
  const [hourlyWindow, setHourlyWindow] = useState<HourlyWindow>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [hr, dy, vp, sites, ph] = await Promise.all([
        nocApi.getHourlyTraffic(undefined, signal),
        nocApi.getDailyTraffic(signal),
        nocApi.getVendorPrb(signal),
        nocApi.getTopSites({ limit: 15 }, signal),
        nocApi.getPipelineHealth(signal),
      ]);
      setHourly(hr);
      setDaily(dy);
      setVendorPrb(vp);
      setTopSites(sites);
      setPipelineHealth(ph);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof ApiError ? err.message : "Failed to load overview charts.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, [loadData, refreshTick]);

  const filteredHourly = useMemo(() => {
    if (hourlyWindow === "all") return hourly;
    return hourly.filter((h) => h.hour_utc.startsWith(hourlyWindow));
  }, [hourly, hourlyWindow]);

  const peakTrafficHour = useMemo(() => {
    if (!filteredHourly.length) return null;
    return filteredHourly.reduce(
      (best, cur) => (cur.total_gb > best.total_gb ? cur : best),
      filteredHourly[0],
    );
  }, [filteredHourly]);

  const peakPrbHour = useMemo(() => {
    const valid = filteredHourly.filter((h) => h.mean_prb_pct !== null);
    if (!valid.length) return null;
    return valid.reduce(
      (best, cur) =>
        (cur.mean_prb_pct ?? -1) > (best.mean_prb_pct ?? -1) ? cur : best,
      valid[0],
    );
  }, [filteredHourly]);

  const dayDiffPct = useMemo(() => {
    if (daily.length < 2 || daily[0].total_bytes === 0) return null;
    return ((daily[1].total_bytes - daily[0].total_bytes) / daily[0].total_bytes) * 100;
  }, [daily]);

  const dailyYAxisMax = useMemo(() => {
    if (!daily.length) return 100;
    const maxGb = Math.max(...daily.map((d) => d.total_gb), 1);
    return Math.ceil((maxGb * 1.25) / 5000) * 5000;
  }, [daily]);

  if (headerLoading || (loading && !overview)) {
    return <PageSkeleton cards={8} rows={3} />;
  }

  if (headerError && !overview) {
    return (
      <ErrorBanner
        title="Network Overview Unavailable"
        message={headerError}
        onRetry={refreshAll}
      />
    );
  }

  if (!overview) {
    return (
      <EmptyState
        title="No Network Overview Available"
        description="Run ingestion into the SQLite database and refresh to inspect the 48-hour overview."
      />
    );
  }

  const totalIncidents = overview.total_site_incidents;
  const incidentDist = [
    {
      name: "Unplanned",
      classification: "unplanned",
      value: overview.unplanned_incidents,
      pct: totalIncidents > 0 ? (overview.unplanned_incidents / totalIncidents) * 100 : 0,
      color: "#EF4444",
    },
    {
      name: "Planned",
      classification: "planned",
      value: overview.planned_incidents,
      pct: totalIncidents > 0 ? (overview.planned_incidents / totalIncidents) * 100 : 0,
      color: "#06B6D4",
    },
  ];

  // Top 15 sites ordered highest -> lowest (Recharts layout="vertical" places index 0 at top)
  const topSitesDesc = [...topSites].sort((a, b) => b.total_bytes - a.total_bytes);
  const topSite = topSitesDesc[0];

  const vendorBars = (vendorPrb?.vendors ?? []).map((v) => ({
    ...v,
    mean_label: v.mean_pct !== null ? `${v.mean_pct.toFixed(2)}%` : "NULL",
  }));

  return (
    <div className="space-y-4">
      {error && (
        <ErrorBanner
          title="Partial Chart Load Error"
          message={error}
          onRetry={() => void loadData()}
        />
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            Network Overview — 48-Hour Global Scope
          </h2>
          <p className="text-xs text-slate-400">
            Click incident, sleeping-cell, or top-site visuals to drill directly into investigation views.
          </p>
        </div>
        <span className="text-[11px] font-mono px-2 py-1 rounded bg-[#0f172a] border border-slate-800 text-slate-300">
          Scope: Full 48h Historical Feed
        </span>
      </div>

      {/* 8 Dynamic KPI Cards */}
      <section aria-label="Network KPI summary" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard
          label="Registered Cells"
          value={formatNumber(overview.registered_cells)}
          subtext={`${formatNumber(overview.total_sites)} sites (3 cells / site)`}
          tone="cyan"
          onClick={() => navigate("/topology")}
          actionLabel="Open logical cell topology"
        />
        <KpiCard
          label="Total Sites"
          value={formatNumber(overview.total_sites)}
          subtext={`${formatNumber(overview.interval_count)} intervals covered`}
        />
        <KpiCard
          label="Clean Readings"
          value={formatNumber(overview.clean_readings)}
          badge="A1"
          subtext="Deduplicated by max ingest_seq"
          tone="green"
          onClick={() => navigate("/pipeline")}
          actionLabel="Inspect pipeline health"
        />
        <KpiCard
          label="Total Traffic"
          value={`${formatNumber(overview.total_traffic_gb, 2)} GB`}
          badge="A2"
          subtext={`${overview.total_traffic_tb.toFixed(2)} TB · ${overview.counter_resets} resets`}
          tone="cyan"
        />
        <KpiCard
          label="Mean Normalized PRB"
          value={`${overview.mean_prb_pct.toFixed(2)}%`}
          badge="A4"
          subtext={`${formatNumber(overview.valid_prb_readings)} valid · ${formatNumber(overview.null_prb_readings)} NULL`}
        />
        <KpiCard
          label="Unplanned Incidents"
          value={overview.unplanned_incidents}
          badge="A3"
          subtext={`${overview.total_site_incidents} merged site incidents (${overview.cell_incidents} cell runs)`}
          tone={overview.unplanned_incidents > 0 ? "red" : "green"}
          onClick={() => navigate("/incidents?classification=unplanned")}
          actionLabel="View unplanned incidents in Incident Explorer"
        />
        <KpiCard
          label="Planned Incidents"
          value={overview.planned_incidents}
          subtext="Contained inside approved UTC windows"
          tone="cyan"
          onClick={() => navigate("/incidents?classification=planned")}
          actionLabel="View planned incidents in Incident Explorer"
        />
        <KpiCard
          label="Sleeping-Cell Suspects"
          value={overview.sleeping_cell_suspects}
          badge="A5"
          subtext={
            overview.sleeping_cell_ids.length > 0 ? (
              <span className="flex flex-wrap gap-1 mt-0.5">
                {overview.sleeping_cell_ids.map((cid) => (
                  <span
                    key={cid}
                    className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30"
                  >
                    {cid}
                  </span>
                ))}
              </span>
            ) : (
              "No high-confidence suspects"
            )
          }
          tone={overview.sleeping_cell_suspects > 0 ? "amber" : "green"}
          onClick={() => navigate("/sleeping-cells")}
          actionLabel="Investigate sleeping-cell suspects"
        />
      </section>

      {/* Handover Observations vs Recommended Actions */}
      <section className="grid grid-cols-1 xl:grid-cols-3 gap-3">
        <div className="xl:col-span-2 rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-cyan-400 mb-1.5">
              Measured Shift Observations
            </div>
            <p className="text-xs text-slate-200 leading-relaxed">
              Across <strong>{formatNumber(overview.registered_cells)}</strong> registered cells on{" "}
              <strong>{formatNumber(overview.total_sites)}</strong> sites,{" "}
              <strong>{formatNumber(overview.clean_readings)}</strong> clean observations carried{" "}
              <strong>{formatNumber(overview.total_traffic_gb, 2)} GB</strong> (
              {overview.counter_resets} counter resets) at{" "}
              <strong>{overview.mean_prb_pct.toFixed(2)}%</strong> mean normalized PRB.
              {topSite ? (
                <>
                  {" "}
                  Highest-volume site was{" "}
                  <button
                    type="button"
                    onClick={() => navigate(`/topology?site=${encodeURIComponent(topSite.site_id)}`)}
                    className="font-mono font-semibold text-cyan-300 hover:underline"
                  >
                    {topSite.site_id}
                  </button>{" "}
                  ({formatNumber(topSite.total_gb, 2)} GB).
                </>
              ) : null}
            </p>
          </div>

          <div className="border-t md:border-t-0 md:border-l border-slate-800 pt-3 md:pt-0 md:pl-4">
            <div className="text-xs font-semibold uppercase tracking-wider text-amber-300 mb-1.5">
              Recommended Investigation Actions
            </div>
            <ul className="text-xs text-slate-300 space-y-1.5 leading-relaxed">
              <li>
                • Triage{" "}
                <button
                  type="button"
                  onClick={() => navigate("/incidents?classification=unplanned")}
                  className="text-red-300 font-semibold hover:underline"
                >
                  {overview.unplanned_incidents} unplanned outage incident(s)
                </button>{" "}
                outside approved maintenance windows ({overview.planned_incidents} planned).
              </li>
              <li>
                • Inspect{" "}
                <button
                  type="button"
                  onClick={() => navigate("/sleeping-cells")}
                  className="text-amber-300 font-semibold hover:underline"
                >
                  {overview.sleeping_cell_suspects} sleeping-cell suspect(s)
                </button>{" "}
                carrying zero Day-2 traffic at 100% availability:{" "}
                <span className="font-mono text-[11px] text-amber-200">
                  {overview.sleeping_cell_ids_csv || "none"}
                </span>.
              </li>
            </ul>
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-2 text-xs">
          <div className="font-semibold uppercase tracking-wider text-slate-400">
            Peak & Completeness Snapshot
          </div>
          <div className="flex justify-between gap-2 border-b border-slate-800/80 pb-1.5">
            <span className="text-slate-400">Peak Traffic Hour</span>
            <span className="font-mono text-cyan-300 tabular-nums">
              {peakTrafficHour
                ? `${formatUtcShort(peakTrafficHour.hour_utc)} (${formatNumber(peakTrafficHour.total_gb, 1)} GB)`
                : "—"}
            </span>
          </div>
          <div className="flex justify-between gap-2 border-b border-slate-800/80 pb-1.5">
            <span className="text-slate-400">Peak PRB Hour</span>
            <span className="font-mono text-emerald-300 tabular-nums">
              {peakPrbHour && peakPrbHour.mean_prb_pct !== null
                ? `${formatUtcShort(peakPrbHour.hour_utc)} (${peakPrbHour.mean_prb_pct.toFixed(2)}%)`
                : "—"}
            </span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-slate-400">Active-Cell Completeness</span>
            <span className="font-mono text-slate-200 tabular-nums">
              {pipelineHealth && pipelineHealth.expected_active_readings > 0
                ? `${((100 * pipelineHealth.observed_active_readings) / pipelineHealth.expected_active_readings).toFixed(2)}% (${formatNumber(pipelineHealth.missing_active_readings)} missing)`
                : "—"}
            </span>
          </div>
        </div>
      </section>

      {/* Hourly Traffic & Hourly PRB (Synchronized + Zoom Toggle) */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Synchronized Hourly Traffic & PRB Trends (UTC)
            </h3>
            <p className="text-[11px] text-slate-400">
              Hover either chart to synchronize time inspection across traffic volume and PRB utilization.
            </p>
          </div>
          <div className="inline-flex rounded-md border border-slate-700 overflow-hidden text-xs">
            {(
              [
                ["all", "Full 48h (Reset)"],
                ["2026-12-07", "Day 1 (Dec 7)"],
                ["2026-12-08", "Day 2 (Dec 8)"],
              ] as [HourlyWindow, string][]
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => setHourlyWindow(val)}
                className={`px-2.5 py-1 transition-colors ${
                  hourlyWindow === val
                    ? "bg-cyan-500/25 text-cyan-200 font-medium"
                    : "bg-[#0b1120] text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div>
            <div className="text-[11px] font-medium text-slate-300 mb-2">
              Hourly Network Traffic (GB)
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart
                  data={filteredHourly}
                  syncId="overview-48h"
                  margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
                >
                  <defs>
                    <linearGradient id="trafficFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#06B6D4" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#06B6D4" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis
                    dataKey="hour_utc"
                    tickFormatter={(v: string) => `${v.slice(5, 10)} ${v.slice(11, 13)}h`}
                    stroke="#64748B"
                    tick={{ fontSize: 11, fill: "#94A3B8" }}
                    minTickGap={22}
                  />
                  <YAxis
                    stroke="#64748B"
                    tick={{ fontSize: 11, fill: "#94A3B8" }}
                    tickFormatter={(v: number) => `${v} GB`}
                  />
                  <Tooltip
                    content={
                      <ChartTooltip
                        labelFormatter={(v) => formatUtcShort(v)}
                        valueFormatter={(val) =>
                          val === null ? ["N/A", "Traffic"] : [`${formatNumber(val, 2)} GB`, "Traffic"]
                        }
                      />
                    }
                  />
                  {hourlyWindow === "all" && (
                    <ReferenceLine
                      x="2026-12-08T00:00:00Z"
                      stroke="#F59E0B"
                      strokeDasharray="4 4"
                      label={{ value: "Day 2 Start", fill: "#F59E0B", fontSize: 10, position: "insideTopLeft" }}
                    />
                  )}
                  <Area
                    type="monotone"
                    dataKey="total_gb"
                    name="Hourly Traffic"
                    stroke="#06B6D4"
                    strokeWidth={2}
                    fill="url(#trafficFill)"
                  />
                  {peakTrafficHour && (
                    <ReferenceDot
                      x={peakTrafficHour.hour_utc}
                      y={peakTrafficHour.total_gb}
                      r={4}
                      fill="#38BDF8"
                      stroke="#080d18"
                    />
                  )}
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div>
            <div className="text-[11px] font-medium text-slate-300 mb-2">
              Hourly Mean Normalized PRB Utilization (%)
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={filteredHourly}
                  syncId="overview-48h"
                  margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis
                    dataKey="hour_utc"
                    tickFormatter={(v: string) => `${v.slice(5, 10)} ${v.slice(11, 13)}h`}
                    stroke="#64748B"
                    tick={{ fontSize: 11, fill: "#94A3B8" }}
                    minTickGap={22}
                  />
                  <YAxis
                    stroke="#64748B"
                    domain={[0, 100]}
                    tick={{ fontSize: 11, fill: "#94A3B8" }}
                    tickFormatter={(v: number) => `${v}%`}
                  />
                  <Tooltip
                    content={
                      <ChartTooltip
                        labelFormatter={(v) => formatUtcShort(v)}
                        valueFormatter={(val) =>
                          val === null ? ["NULL", "Mean PRB"] : [`${val.toFixed(2)}%`, "Mean PRB"]
                        }
                      />
                    }
                  />
                  {hourlyWindow === "all" && (
                    <ReferenceLine x="2026-12-08T00:00:00Z" stroke="#F59E0B" strokeDasharray="4 4" />
                  )}
                  <ReferenceLine
                    y={overview.mean_prb_exact}
                    stroke="#22C55E"
                    strokeDasharray="3 3"
                    label={{
                      value: `Global Mean ${overview.mean_prb_pct.toFixed(2)}%`,
                      fill: "#22C55E",
                      fontSize: 10,
                      position: "insideTopRight",
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="mean_prb_pct"
                    name="Mean PRB"
                    stroke="#22C55E"
                    strokeWidth={2}
                    dot={false}
                    connectNulls={false}
                  />
                  {peakPrbHour && peakPrbHour.mean_prb_pct !== null && (
                    <ReferenceDot
                      x={peakPrbHour.hour_utc}
                      y={peakPrbHour.mean_prb_pct}
                      r={4}
                      fill="#22C55E"
                      stroke="#080d18"
                    />
                  )}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </section>

      {/* Day 1 vs Day 2, Clickable Incidents Donut, Vendor PRB */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <div className="flex items-center justify-between gap-2 mb-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Day 1 vs Day 2 Traffic (GB)
            </h3>
            {dayDiffPct !== null && (
              <span
                className={`text-[11px] font-mono px-1.5 py-0.5 rounded ${
                  dayDiffPct < 0
                    ? "bg-amber-500/15 text-amber-300"
                    : "bg-emerald-500/15 text-emerald-300"
                }`}
              >
                {dayDiffPct >= 0 ? "+" : ""}
                {dayDiffPct.toFixed(2)}%
              </span>
            )}
          </div>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={daily} margin={{ top: 28, right: 24, left: 4, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="day_utc" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <YAxis
                  domain={[0, dailyYAxisMax]}
                  width={56}
                  stroke="#64748B"
                  tick={{ fontSize: 11, fill: "#94A3B8" }}
                  tickFormatter={(v: number) => `${formatNumber(v)}`}
                />
                <Tooltip
                  cursor={{ fill: "rgba(148, 163, 184, 0.08)" }}
                  content={
                    <ChartTooltip
                      valueFormatter={(val) =>
                        val === null ? ["N/A", "Traffic"] : [`${formatNumber(val, 2)} GB`, "Traffic"]
                      }
                    />
                  }
                />
                <Bar dataKey="total_gb" name="Traffic" fill="#06B6D4" radius={[4, 4, 0, 0]} maxBarSize={52}>
                  <LabelList
                    dataKey="total_gb"
                    position="top"
                    dy={-4}
                    formatter={(v: unknown) =>
                      typeof v === "number" ? `${formatNumber(v, 1)} GB` : ""
                    }
                    style={{ fill: "#E2E8F0", fontSize: 11, fontWeight: 600 }}
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <div className="flex items-center justify-between mb-1">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Merged Site Incidents Breakdown
            </h3>
            <span className="text-[10px] text-slate-400">Click slice to filter</span>
          </div>
          <div className="relative h-48">
            {/* Donut Center Total (rendered behind tooltip layer) */}
            <div className="pointer-events-none absolute inset-0 z-0 flex flex-col items-center justify-center">
              <span className="text-xl font-bold tabular-nums text-slate-100">
                {overview.total_site_incidents}
              </span>
              <span className="text-[10px] uppercase tracking-wider text-slate-400">
                Total
              </span>
            </div>
            <ResponsiveContainer width="100%" height="100%" className="relative z-10">
              <PieChart>
                <Pie
                  data={incidentDist}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={48}
                  outerRadius={72}
                  paddingAngle={3}
                  onClick={(entry: { classification?: string }) => {
                    if (entry?.classification) {
                      navigate(`/incidents?classification=${entry.classification}`);
                    }
                  }}
                  className="cursor-pointer focus:outline-none"
                >
                  {incidentDist.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} stroke="#080d18" strokeWidth={1.5} />
                  ))}
                </Pie>
                <Tooltip
                  wrapperStyle={{ zIndex: 30, pointerEvents: "none" }}
                  content={
                    <ChartTooltip
                      valueFormatter={(val, name, item) => {
                        const pct = (item.payload as { pct?: number } | undefined)?.pct ?? 0;
                        return [
                          val === null ? "N/A" : `${val} (${pct.toFixed(1)}%)`,
                          name,
                        ];
                      }}
                    />
                  }
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="flex justify-center gap-4 text-xs mt-1">
            {incidentDist.map((d) => (
              <button
                key={d.name}
                type="button"
                onClick={() => navigate(`/incidents?classification=${d.classification}`)}
                className="inline-flex items-center gap-1.5 text-slate-300 hover:text-white transition-colors"
              >
                <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: d.color }} />
                <span>
                  {d.name}: <strong className="tabular-nums">{d.value}</strong> (
                  {d.pct.toFixed(1)}%)
                </span>
              </button>
            ))}
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-2">
            Vendor Normalized PRB Mean (%)
          </h3>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={vendorBars} margin={{ top: 18, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="vendor" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <YAxis
                  domain={[0, 60]}
                  stroke="#64748B"
                  tick={{ fontSize: 11, fill: "#94A3B8" }}
                  tickFormatter={(v: number) => `${v}%`}
                />
                <Tooltip
                  cursor={{ fill: "rgba(148, 163, 184, 0.08)" }}
                  content={
                    <ChartTooltip
                      valueFormatter={(val) =>
                        val === null ? ["NULL", "Mean PRB"] : [`${val.toFixed(2)}%`, "Mean PRB"]
                      }
                    />
                  }
                />
                <ReferenceLine y={overview.mean_prb_exact} stroke="#F59E0B" strokeDasharray="4 4" />
                <Bar dataKey="mean_pct" name="Mean PRB" fill="#22C55E" radius={[4, 4, 0, 0]} maxBarSize={48}>
                  <LabelList
                    dataKey="mean_label"
                    position="top"
                    style={{ fill: "#CBD5E1", fontSize: 11, fontWeight: 600 }}
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Top 15 Sites (Highest at Top, All 15 Labels Shown) */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Top 15 Sites by 48-Hour Traffic (Highest → Lowest · GB)
          </h3>
          <span className="text-[11px] text-slate-400">Click any site bar to open in Cell Topology</span>
        </div>
        <div className="h-[440px]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={topSitesDesc}
              layout="vertical"
              margin={{ top: 4, right: 32, left: 16, bottom: 4 }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
              <XAxis
                type="number"
                stroke="#64748B"
                tick={{ fontSize: 11, fill: "#94A3B8" }}
                tickFormatter={(v: number) => `${v} GB`}
              />
              <YAxis
                type="category"
                dataKey="site_id"
                interval={0}
                width={72}
                stroke="#64748B"
                tick={{ fontSize: 11, fill: "#E2E8F0" }}
              />
              <Tooltip
                cursor={{ fill: "rgba(148, 163, 184, 0.08)" }}
                content={
                  <ChartTooltip
                    valueFormatter={(val, _, item) => {
                      const cl = (item.payload as { cluster?: string } | undefined)?.cluster;
                      return [
                        val === null ? "N/A" : `${formatNumber(val, 2)} GB`,
                        cl ? `Traffic (${cl})` : "Traffic",
                      ];
                    }}
                  />
                }
              />
              <Bar
                dataKey="total_gb"
                name="Total Traffic"
                fill="#0EA5E9"
                radius={[0, 4, 4, 0]}
                maxBarSize={18}
                className="cursor-pointer"
                onClick={(barData: { site_id?: string }) => {
                  if (barData?.site_id) {
                    navigate(`/topology?site=${encodeURIComponent(barData.site_id)}`);
                  }
                }}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
};
