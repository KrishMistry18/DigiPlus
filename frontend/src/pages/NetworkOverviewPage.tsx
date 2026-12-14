import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, nocApi } from "../api/client";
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

export const NetworkOverviewPage: React.FC = () => {
  const { overview, loading: headerLoading, error: headerError, refreshTick, refreshAll } =
    useNoc();

  const [hourly, setHourly] = useState<HourlyTrafficPoint[]>([]);
  const [daily, setDaily] = useState<DailyTrafficPoint[]>([]);
  const [vendorPrb, setVendorPrb] = useState<VendorPrbResponse | null>(null);
  const [topSites, setTopSites] = useState<TopSiteSchema[]>([]);
  const [pipelineHealth, setPipelineHealth] = useState<PipelineHealthResponse | null>(null);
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

  const peakTrafficHour = useMemo(() => {
    if (!hourly.length) return null;
    return hourly.reduce((best, cur) => (cur.total_gb > best.total_gb ? cur : best), hourly[0]);
  }, [hourly]);

  const peakPrbHour = useMemo(() => {
    const valid = hourly.filter((h) => h.mean_prb_pct !== null);
    if (!valid.length) return null;
    return valid.reduce(
      (best, cur) =>
        (cur.mean_prb_pct ?? -1) > (best.mean_prb_pct ?? -1) ? cur : best,
      valid[0],
    );
  }, [hourly]);

  if (headerLoading || (loading && !overview)) {
    return <PageSkeleton cards={8} rows={3} />;
  }

  if (headerError && !overview) {
    return <ErrorBanner title="Network Overview Unavailable" message={headerError} onRetry={refreshAll} />;
  }

  if (!overview) {
    return (
      <EmptyState
        title="No Network Overview Available"
        description="Run ingestion into the SQLite database and refresh to inspect the 48-hour overview."
      />
    );
  }

  const incidentDist = [
    { name: "Unplanned (A3)", value: overview.unplanned_incidents, color: "#EF4444" },
    { name: "Planned", value: overview.planned_incidents, color: "#06B6D4" },
  ];

  const topSiteSorted = [...topSites].reverse();
  const topSite = topSites[0];

  return (
    <div className="space-y-4">
      {error && (
        <ErrorBanner title="Partial Chart Load Error" message={error} onRetry={() => void loadData()} />
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            Network Overview — 48-Hour Global Scope
          </h2>
          <p className="text-xs text-slate-400">
            All metrics computed from deduplicated SQLite telemetry across all registered sites and cells.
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
        />
        <KpiCard
          label="Planned Incidents"
          value={overview.planned_incidents}
          subtext="Contained inside approved UTC windows"
          tone="cyan"
        />
        <KpiCard
          label="Sleeping-Cell Suspects"
          value={overview.sleeping_cell_suspects}
          badge="A5"
          subtext={
            overview.sleeping_cell_ids.length
              ? overview.sleeping_cell_ids.join(", ")
              : "No high-confidence suspects"
          }
          tone={overview.sleeping_cell_suspects > 0 ? "amber" : "green"}
        />
      </section>

      {/* Automated Handover Summary & Peak Insights */}
      <section className="grid grid-cols-1 xl:grid-cols-3 gap-3">
        <div className="xl:col-span-2 rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-cyan-400 mb-1.5">
            Automated Shift Handover Summary
          </div>
          <p className="text-xs sm:text-sm text-slate-200 leading-relaxed">
            Across <strong>{formatNumber(overview.registered_cells)}</strong> cells on{" "}
            <strong>{formatNumber(overview.total_sites)}</strong> sites,{" "}
            <strong>{formatNumber(overview.clean_readings)}</strong> clean observations carried{" "}
            <strong>{formatNumber(overview.total_traffic_gb, 2)} GB</strong> (
            {overview.counter_resets} counter resets) at{" "}
            <strong>{overview.mean_prb_pct.toFixed(2)}%</strong> mean normalized PRB. Outage
            detection identified <strong>{overview.total_site_incidents}</strong> merged site
            incidents (<strong>{overview.unplanned_incidents} unplanned</strong>,{" "}
            <strong>{overview.planned_incidents} planned</strong>) and{" "}
            <strong>{overview.sleeping_cell_suspects}</strong> high-confidence sleeping cells (
            <span className="font-mono text-amber-300">
              {overview.sleeping_cell_ids_csv || "none"}
            </span>
            ).
            {topSite ? (
              <>
                {" "}
                Highest-volume site was{" "}
                <strong className="font-mono text-cyan-300">{topSite.site_id}</strong> (
                {formatNumber(topSite.total_gb, 2)} GB).
              </>
            ) : null}
          </p>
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

      {/* Hourly Traffic & Hourly PRB */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Hourly Network Traffic (48h UTC · GB)
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={hourly} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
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
                  minTickGap={24}
                />
                <YAxis
                  stroke="#64748B"
                  tick={{ fontSize: 11, fill: "#94A3B8" }}
                  tickFormatter={(v: number) => `${v}`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0B1120",
                    borderColor: "#334155",
                    borderRadius: "6px",
                    fontSize: "12px",
                  }}
                  labelFormatter={(v: string) => formatUtcShort(v)}
                  formatter={(value: number) => [`${value.toFixed(2)} GB`, "Traffic"]}
                />
                <Area
                  type="monotone"
                  dataKey="total_gb"
                  stroke="#06B6D4"
                  strokeWidth={2}
                  fill="url(#trafficFill)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Hourly Normalized PRB Utilization (48h UTC · %)
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={hourly} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis
                  dataKey="hour_utc"
                  tickFormatter={(v: string) => `${v.slice(5, 10)} ${v.slice(11, 13)}h`}
                  stroke="#64748B"
                  tick={{ fontSize: 11, fill: "#94A3B8" }}
                  minTickGap={24}
                />
                <YAxis
                  stroke="#64748B"
                  domain={[0, 100]}
                  tick={{ fontSize: 11, fill: "#94A3B8" }}
                  tickFormatter={(v: number) => `${v}%`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0B1120",
                    borderColor: "#334155",
                    borderRadius: "6px",
                    fontSize: "12px",
                  }}
                  labelFormatter={(v: string) => formatUtcShort(v)}
                  formatter={(value: unknown) =>
                    typeof value === "number"
                      ? [`${value.toFixed(2)}%`, "Mean PRB"]
                      : ["NULL", "Mean PRB"]
                  }
                />
                <ReferenceLine
                  y={overview.mean_prb_exact}
                  stroke="#F59E0B"
                  strokeDasharray="4 4"
                  label={{
                    value: `Mean ${overview.mean_prb_pct.toFixed(2)}%`,
                    fill: "#F59E0B",
                    fontSize: 11,
                    position: "insideTopRight",
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="mean_prb_pct"
                  stroke="#22C55E"
                  strokeWidth={2}
                  dot={false}
                  connectNulls={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Day 1 vs Day 2, Incidents Breakdown, Vendor PRB */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Day 1 vs Day 2 Traffic (GB)
          </h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={daily} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="day_utc" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <YAxis stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0B1120",
                    borderColor: "#334155",
                    borderRadius: "6px",
                    fontSize: "12px",
                  }}
                  formatter={(value: number) => [`${formatNumber(value, 2)} GB`, "Traffic"]}
                />
                <Bar dataKey="total_gb" fill="#06B6D4" radius={[4, 4, 0, 0]} maxBarSize={56} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Merged Site Incidents Breakdown
          </h3>
          <div className="h-44">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={incidentDist}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={45}
                  outerRadius={70}
                  paddingAngle={3}
                >
                  {incidentDist.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0B1120",
                    borderColor: "#334155",
                    borderRadius: "6px",
                    fontSize: "12px",
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="flex justify-center gap-4 text-xs mt-1">
            {incidentDist.map((d) => (
              <div key={d.name} className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: d.color }} />
                <span className="text-slate-300">
                  {d.name}: <strong className="tabular-nums">{d.value}</strong>
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Vendor Normalized PRB Mean (%)
          </h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={vendorPrb?.vendors ?? []}
                margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="vendor" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <YAxis
                  domain={[0, 60]}
                  stroke="#64748B"
                  tick={{ fontSize: 11, fill: "#94A3B8" }}
                  tickFormatter={(v: number) => `${v}%`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0B1120",
                    borderColor: "#334155",
                    borderRadius: "6px",
                    fontSize: "12px",
                  }}
                  formatter={(value: unknown) =>
                    typeof value === "number"
                      ? [`${value.toFixed(2)}%`, "Mean PRB"]
                      : ["NULL", "Mean PRB"]
                  }
                />
                <ReferenceLine y={overview.mean_prb_exact} stroke="#F59E0B" strokeDasharray="4 4" />
                <Bar dataKey="mean_pct" fill="#22C55E" radius={[4, 4, 0, 0]} maxBarSize={48} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Top 15 Sites by Traffic */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
          Top 15 Sites by 48-Hour Traffic (GB)
        </h3>
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={topSiteSorted}
              layout="vertical"
              margin={{ top: 4, right: 24, left: 16, bottom: 4 }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
              <XAxis type="number" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
              <YAxis
                type="category"
                dataKey="site_id"
                width={68}
                stroke="#64748B"
                tick={{ fontSize: 11, fill: "#CBD5E1" }}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0B1120",
                  borderColor: "#334155",
                  borderRadius: "6px",
                  fontSize: "12px",
                }}
                formatter={(value: number) => [`${formatNumber(value, 2)} GB`, "Traffic"]}
              />
              <Bar dataKey="total_gb" fill="#0EA5E9" radius={[0, 4, 4, 0]} maxBarSize={18} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
};
