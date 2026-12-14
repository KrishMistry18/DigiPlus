import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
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
import type { PipelineHealthResponse, VendorPrbResponse } from "../types/api";
import { formatNumber, formatUtcShort } from "../utils/format";

const DICTIONARY_CLAIMED_UNIT: Record<string, string> = {
  ALPHA: "Percentage (0–100)",
  BRAVO: "Ratio (0–1) [Incorrect]",
  CHARLIE: "Percentage (0–100) [Incorrect]",
};

export const PipelineHealthPage: React.FC = () => {
  const { refreshTick } = useNoc();
  const [health, setHealth] = useState<PipelineHealthResponse | null>(null);
  const [vendorPrb, setVendorPrb] = useState<VendorPrbResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [ph, vp] = await Promise.all([
        nocApi.getPipelineHealth(signal),
        nocApi.getVendorPrb(signal),
      ]);
      setHealth(ph);
      setVendorPrb(vp);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof ApiError ? err.message : "Failed to load pipeline health.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, [loadData, refreshTick]);

  const workerComparison = useMemo(() => {
    if (!health) return { w1: null, w4: null };
    const w1 = health.ingest_history.find((r) => r.workers === 1) ?? null;
    const w4 = health.ingest_history.find((r) => r.workers === 4) ?? null;
    return { w1, w4 };
  }, [health]);

  if (loading && !health) return <PageSkeleton cards={8} rows={2} />;
  if (error && !health) {
    return (
      <ErrorBanner
        title="Pipeline Health Unavailable"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }
  if (!health) return null;

  const completenessPct =
    health.expected_active_readings > 0
      ? (100 * health.observed_active_readings) / health.expected_active_readings
      : 0;

  const ingestionFlowData = [
    { stage: "Raw Stream", count: health.raw_rows ?? 0, color: "#06B6D4" },
    { stage: "Clean (A1)", count: health.clean_rows, color: "#22C55E" },
    { stage: "Duplicates (R1)", count: health.duplicate_rows ?? 0, color: "#F59E0B" },
  ];

  const completenessData = [
    { metric: "Expected Active", count: health.expected_active_readings, color: "#06B6D4" },
    { metric: "Observed Active", count: health.observed_active_readings, color: "#22C55E" },
    { metric: "Missing Active", count: health.missing_active_readings, color: "#64748B" },
    { metric: "Valid PRB", count: health.valid_prb_rows, color: "#38BDF8" },
    { metric: "NULL PRB", count: health.null_prb_rows, color: "#94A3B8" },
  ];

  const throughputRows = health.ingest_history.map((r) => ({
    label: `Run #${r.run_id} (${r.workers}w)`,
    rows_per_sec: Number(r.rows_per_sec.toFixed(1)),
    elapsed_sec: Number(r.elapsed_sec.toFixed(3)),
  }));

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-base font-semibold text-slate-100">
          Pipeline Health & Data Quality Telemetry
        </h2>
        <p className="text-xs text-slate-400">
          Live ingestion audit counts, PRB normalization integrity, active-reading completeness, and recorded SQLite run history.
        </p>
      </div>

      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard
          label="Raw Readings (Latest Run)"
          value={formatNumber(health.raw_rows)}
          tone="cyan"
        />
        <KpiCard
          label="Clean Readings (R1)"
          value={formatNumber(health.clean_rows)}
          tone="green"
        />
        <KpiCard
          label="Duplicates Removed"
          value={formatNumber(health.duplicate_rows)}
          tone="amber"
        />
        <KpiCard
          label="Counter Resets (R3)"
          value={formatNumber(health.counter_resets)}
        />
        <KpiCard
          label="Expected Active Readings"
          value={formatNumber(health.expected_active_readings)}
          subtext="Accounts for decommissioned_at timestamps"
        />
        <KpiCard
          label="Observed Active Readings"
          value={formatNumber(health.observed_active_readings)}
          subtext={`${completenessPct.toFixed(2)}% active-cell completeness`}
          tone="green"
        />
        <KpiCard
          label="Missing Active Intervals"
          value={formatNumber(health.missing_active_readings)}
          subtext="Excluded from outage inference"
          tone="amber"
        />
        <KpiCard
          label="PRB Valid vs NULL"
          value={`${formatNumber(health.valid_prb_rows)} / ${formatNumber(health.null_prb_rows)}`}
          subtext="Empty PRB excluded from averages"
        />
      </section>

      {/* Ingestion Flow & Active Completeness Charts */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Raw-to-Clean Ingestion Flow (R1 Deduplication)
          </h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={ingestionFlowData} margin={{ top: 18, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="stage" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <YAxis stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <Tooltip
                  cursor={{ fill: "rgba(148, 163, 184, 0.08)" }}
                  content={
                    <ChartTooltip
                      valueFormatter={(val) =>
                        val === null ? ["Unavailable", "Rows"] : [formatNumber(val), "Rows"]
                      }
                    />
                  }
                />
                <Bar dataKey="count" name="Row Count" radius={[4, 4, 0, 0]} maxBarSize={56}>
                  {ingestionFlowData.map((d) => (
                    <Cell key={d.stage} fill={d.color} />
                  ))}
                  <LabelList
                    dataKey="count"
                    position="top"
                    formatter={(v: unknown) => (typeof v === "number" ? formatNumber(v) : "")}
                    style={{ fill: "#CBD5E1", fontSize: 11, fontWeight: 600 }}
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Active Completeness ({completenessPct.toFixed(2)}%) & PRB Coverage
            </h3>
          </div>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={completenessData} margin={{ top: 18, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="metric" stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} interval={0} />
                <YAxis stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                <Tooltip
                  cursor={{ fill: "rgba(148, 163, 184, 0.08)" }}
                  content={
                    <ChartTooltip
                      valueFormatter={(val) =>
                        val === null ? ["N/A", "Readings"] : [formatNumber(val), "Readings"]
                      }
                    />
                  }
                />
                <Bar dataKey="count" name="Readings" radius={[4, 4, 0, 0]} maxBarSize={44}>
                  {completenessData.map((d) => (
                    <Cell key={d.metric} fill={d.color} />
                  ))}
                  <LabelList
                    dataKey="count"
                    position="top"
                    formatter={(v: unknown) => (typeof v === "number" ? formatNumber(v) : "")}
                    style={{ fill: "#CBD5E1", fontSize: 10, fontWeight: 600 }}
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Vendor Data Dictionary Discrepancy */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
            Vendor PRB Data Dictionary Discrepancy (R7)
          </h3>
          <p className="text-xs text-slate-300 mt-1 leading-relaxed">
            Streaming profiling proved the dictionary entries for <strong>BRAVO</strong> and{" "}
            <strong>CHARLIE</strong> were swapped. Normalization scales in{" "}
            <code className="text-cyan-300">src/config.py</code> align all vendors onto a 0–100% scale before averaging.
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3 py-2">Vendor</th>
                <th className="px-3 py-2">Dictionary Claimed Format</th>
                <th className="px-3 py-2">Observed Actual Format</th>
                <th className="px-3 py-2">Applied Factor</th>
                <th className="px-3 py-2">Cells</th>
                <th className="px-3 py-2">Valid PRB</th>
                <th className="px-3 py-2">NULL PRB</th>
                <th className="px-3 py-2">Normalized Mean</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(vendorPrb?.vendors ?? []).map((v) => {
                const scale = health.vendor_prb_scales[v.vendor] ?? 1;
                const observedFmt =
                  scale === 100
                    ? "Ratio (0–1)"
                    : "Percentage (0–100)";
                return (
                  <tr key={v.vendor}>
                    <td className="px-3 py-2 font-mono font-semibold text-slate-100">{v.vendor}</td>
                    <td className="px-3 py-2 text-slate-300">
                      {DICTIONARY_CLAIMED_UNIT[v.vendor] ?? "Unspecified"}
                    </td>
                    <td className="px-3 py-2 text-cyan-300 font-medium">{observedFmt}</td>
                    <td className="px-3 py-2 font-mono text-amber-300">×{scale}</td>
                    <td className="px-3 py-2 tabular-nums">{v.cell_count}</td>
                    <td className="px-3 py-2 tabular-nums">{formatNumber(v.valid_count)}</td>
                    <td className="px-3 py-2 tabular-nums text-slate-400">{formatNumber(v.null_count)}</td>
                    <td className="px-3 py-2 tabular-nums text-emerald-300">
                      {v.mean_pct !== null ? `${v.mean_pct.toFixed(2)}%` : "NULL"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Recorded Ingestion History & Worker Trade-Offs (Strictly from Backend Data) */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Recorded SQLite Ingestion Runs (rows/s)
          </h3>
          {throughputRows.length > 0 ? (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={throughputRows} margin={{ top: 18, right: 12, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis dataKey="label" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                  <YAxis stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                  <Tooltip
                    cursor={{ fill: "rgba(148, 163, 184, 0.08)" }}
                    content={
                      <ChartTooltip
                        valueFormatter={(val) =>
                          val === null ? ["N/A", "Throughput"] : [`${formatNumber(val, 1)} rows/s`, "Throughput"]
                        }
                      />
                    }
                  />
                  <Bar dataKey="rows_per_sec" name="Throughput" fill="#06B6D4" radius={[4, 4, 0, 0]} maxBarSize={56}>
                    <LabelList
                      dataKey="rows_per_sec"
                      position="top"
                      formatter={(v: unknown) => (typeof v === "number" ? `${formatNumber(v, 0)}/s` : "")}
                      style={{ fill: "#CBD5E1", fontSize: 11, fontWeight: 600 }}
                    />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState
              title="No Ingestion History"
              description="No ingest_runs telemetry records exist in the connected SQLite database."
            />
          )}
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3 text-xs">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            1-Worker vs 4-Worker Comparison & Architecture Trade-Offs
          </h3>

          {workerComparison.w1 && workerComparison.w4 ? (
            <div className="grid grid-cols-2 gap-2.5">
              <div className="rounded bg-[#0b1120] border border-slate-800 p-2.5">
                <div className="text-slate-400 text-[10px] uppercase">1 Worker (DB Recorded)</div>
                <div className="text-sm font-mono font-bold text-emerald-300 mt-0.5">
                  {formatNumber(workerComparison.w1.rows_per_sec, 1)} rows/s
                </div>
                <div className="text-[11px] text-slate-400 font-mono">
                  {workerComparison.w1.elapsed_sec.toFixed(3)}s
                </div>
              </div>
              <div className="rounded bg-[#0b1120] border border-slate-800 p-2.5">
                <div className="text-slate-400 text-[10px] uppercase">4 Workers (DB Recorded)</div>
                <div className="text-sm font-mono font-bold text-cyan-300 mt-0.5">
                  {formatNumber(workerComparison.w4.rows_per_sec, 1)} rows/s
                </div>
                <div className="text-[11px] text-slate-400 font-mono">
                  {workerComparison.w4.elapsed_sec.toFixed(3)}s
                </div>
              </div>
            </div>
          ) : (
            <div className="rounded bg-[#0b1120] border border-slate-800 p-3 text-slate-300 space-y-1">
              <div className="font-semibold text-amber-300">
                Side-by-Side 1w vs 4w Comparison Unavailable in Current DB History
              </div>
              <p className="text-slate-400 leading-relaxed">
                The active SQLite <code className="text-slate-200">ingest_runs</code> table records{" "}
                {health.ingest_history.length} run(s) (because <code className="text-cyan-300">--benchmark</code> resets
                the database between worker counts). Run{" "}
                <code className="text-cyan-300">python -m src.ingest --benchmark</code> in PowerShell to measure 1 vs 4 workers directly.
              </p>
            </div>
          )}

          <p className="text-slate-400 leading-relaxed">
            On Windows, <code className="text-slate-200">ProcessPoolExecutor</code> uses{" "}
            <code className="text-slate-200">spawn</code>, adding process startup and batch pickling
            overhead for multi-worker runs while all writes serialize through one SQLite WAL writer
            to prevent lock contention.
          </p>

          {health.ingest_history.length > 0 && (
            <div className="overflow-x-auto border-t border-slate-800 pt-2">
              <table className="w-full text-left text-[11px] font-mono">
                <thead className="text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="py-1 pr-2">Run</th>
                    <th className="py-1 pr-2">Workers</th>
                    <th className="py-1 pr-2">Batch</th>
                    <th className="py-1 pr-2">Elapsed</th>
                    <th className="py-1 pr-2">Throughput</th>
                    <th className="py-1">Finished</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 text-slate-200">
                  {health.ingest_history.map((r) => (
                    <tr key={r.run_id}>
                      <td className="py-1 pr-2">#{r.run_id}</td>
                      <td className="py-1 pr-2">{r.workers}</td>
                      <td className="py-1 pr-2">{formatNumber(r.batch_size)}</td>
                      <td className="py-1 pr-2">{r.elapsed_sec.toFixed(3)}s</td>
                      <td className="py-1 pr-2 text-cyan-300">{formatNumber(r.rows_per_sec, 1)}/s</td>
                      <td className="py-1 text-slate-400">{formatUtcShort(r.finished_at_utc)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  );
};
