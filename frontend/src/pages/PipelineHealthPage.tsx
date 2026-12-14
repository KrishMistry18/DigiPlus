import React, { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, nocApi } from "../api/client";
import { KpiCard } from "../components/KpiCard";
import { ErrorBanner, PageSkeleton } from "../components/LoadingSkeleton";
import { useNoc } from "../context/NocContext";
import type { PipelineHealthResponse, VendorPrbResponse } from "../types/api";
import { formatNumber } from "../utils/format";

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

  if (loading && !health) return <PageSkeleton cards={8} rows={2} />;
  if (error && !health) {
    return <ErrorBanner title="Pipeline Health Unavailable" message={error} onRetry={() => void loadData()} />;
  }
  if (!health) return null;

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
          Live ingestion audit counts, PRB normalization integrity, active-reading completeness, and multiprocessing throughput.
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

      {/* Vendor Data Dictionary Discrepancy */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
            Vendor PRB Data Dictionary Discrepancy (R7)
          </h3>
          <p className="text-xs text-slate-300 mt-1 leading-relaxed">
            The supplied data dictionary claimed <strong>ALPHA</strong> and <strong>CHARLIE</strong> report
            percentages while <strong>BRAVO</strong> reports ratios. Streaming profiling proved
            <strong> BRAVO</strong> and <strong>CHARLIE</strong> were swapped: BRAVO sends percentages
            (0–99.5, scale <code className="text-cyan-300">1.0</code>), whereas CHARLIE sends ratios
            (0–0.995, scale <code className="text-amber-300">100.0</code>).
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3 py-2">Vendor</th>
                <th className="px-3 py-2">Applied Scale</th>
                <th className="px-3 py-2">Cells</th>
                <th className="px-3 py-2">Valid PRB</th>
                <th className="px-3 py-2">NULL PRB</th>
                <th className="px-3 py-2">Min Normalized</th>
                <th className="px-3 py-2">Max Normalized</th>
                <th className="px-3 py-2">Mean Normalized</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(vendorPrb?.vendors ?? []).map((v) => (
                <tr key={v.vendor}>
                  <td className="px-3 py-2 font-mono font-semibold text-slate-100">{v.vendor}</td>
                  <td className="px-3 py-2 font-mono text-cyan-300">
                    x{health.vendor_prb_scales[v.vendor] ?? 1}
                  </td>
                  <td className="px-3 py-2 tabular-nums">{v.cell_count}</td>
                  <td className="px-3 py-2 tabular-nums">{formatNumber(v.valid_count)}</td>
                  <td className="px-3 py-2 tabular-nums text-slate-400">{formatNumber(v.null_count)}</td>
                  <td className="px-3 py-2 tabular-nums">{v.min_pct !== null ? `${v.min_pct.toFixed(1)}%` : "NULL"}</td>
                  <td className="px-3 py-2 tabular-nums">{v.max_pct !== null ? `${v.max_pct.toFixed(1)}%` : "NULL"}</td>
                  <td className="px-3 py-2 tabular-nums text-emerald-300">
                    {v.mean_pct !== null ? `${v.mean_pct.toFixed(2)}%` : "NULL"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Ingestion History & Multiprocessing Trade-offs */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-3">
            Recorded SQLite Ingestion Runs (rows/s)
          </h3>
          {throughputRows.length > 0 ? (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={throughputRows} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis dataKey="label" stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                  <YAxis stroke="#64748B" tick={{ fontSize: 11, fill: "#94A3B8" }} />
                  <Tooltip
                    contentStyle={{ backgroundColor: "#0B1120", borderColor: "#334155", fontSize: "12px" }}
                    formatter={(val: number) => [`${formatNumber(val, 1)} rows/s`, "Throughput"]}
                  />
                  <Bar dataKey="rows_per_sec" fill="#06B6D4" radius={[4, 4, 0, 0]} maxBarSize={56} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-xs text-slate-400">No ingest_runs records present.</p>
          )}
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-2.5 text-xs">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Multiprocessing & SQLite Trade-Offs (1 vs 4 Workers)
          </h3>
          <p className="text-slate-300 leading-relaxed">
            In Phase 1 CLI benchmarking (<code className="text-cyan-300">python -m src.ingest --benchmark</code>),
            <strong> 1 worker</strong> achieved <strong>39,044.0 rows/s (7.135 s)</strong> while
            <strong> 4 workers</strong> achieved <strong>31,689.5 rows/s (8.790 s)</strong>. In the isolated
            doc-generation benchmark, 1 worker measured <strong>30,590.9 rows/s (9.106 s)</strong> vs
            4 workers <strong>28,806.8 rows/s (9.670 s)</strong>.
          </p>
          <p className="text-slate-400 leading-relaxed">
            On Windows, <code className="text-slate-200">ProcessPoolExecutor</code> uses <code className="text-slate-200">spawn</code>,
            so 4 workers incur higher process startup and IPC serialization overhead for 278k lightweight rows while
            all writes serialize through a single SQLite WAL writer to avoid lock contention.
          </p>
          {health.ingest_history.length > 0 && (
            <div className="pt-2 border-t border-slate-800 font-mono text-[11px] text-slate-300">
              Latest stored DB run: {health.latest_run_workers} worker(s) ·{" "}
              {health.latest_run_elapsed_sec?.toFixed(3)}s ·{" "}
              {formatNumber(health.latest_run_rows_per_sec, 1)} rows/s
            </div>
          )}
        </div>
      </section>
    </div>
  );
};

