import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowUpRight, ChevronDown, ChevronRight, ZoomIn } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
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
import type { SleepingCellDetailResponse, SleepingCellsResponse } from "../types/api";
import { formatNumber } from "../utils/format";

function hhmmToMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

export const SleepingCellsPage: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { refreshTick } = useNoc();

  const [report, setReport] = useState<SleepingCellsResponse | null>(null);
  const [selectedCellId, setSelectedCellId] = useState<string>(
    () => searchParams.get("cell") ?? "",
  );
  const [detail, setDetail] = useState<SleepingCellDetailResponse | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailRetryTick, setDetailRetryTick] = useState<number>(0);
  const [zoomToWindow, setZoomToWindow] = useState<boolean>(false);
  const [showMethodology, setShowMethodology] = useState<boolean>(false);

  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadReport = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await nocApi.getSleepingCells(undefined, signal);
        setReport(res);
        const ranked = [...res.high_confidence].sort(
          (a, b) => b.baseline_bytes - a.baseline_bytes,
        );
        const urlCell = searchParams.get("cell");
        if (urlCell && ranked.some((r) => r.cell_id === urlCell)) {
          setSelectedCellId(urlCell);
        } else if (ranked.length > 0) {
          setSelectedCellId((cur) => cur || ranked[0].cell_id);
        } else if (res.borderline.length > 0) {
          setSelectedCellId((cur) => cur || res.borderline[0].cell_id);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof ApiError ? err.message : "Failed to load sleeping-cell report.");
      } finally {
        setLoading(false);
      }
    },
    [searchParams],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadReport(controller.signal);
    return () => controller.abort();
  }, [loadReport, refreshTick]);

  useEffect(() => {
    const urlCell = searchParams.get("cell");
    if (urlCell) setSelectedCellId(urlCell);
  }, [searchParams]);

  useEffect(() => {
    if (!selectedCellId) return;
    const controller = new AbortController();
    setDetailLoading(true);
    setDetailError(null);
    void (async () => {
      try {
        const d = await nocApi.getSleepingCellDetail(selectedCellId, controller.signal);
        setDetail(d);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setDetail(null);
        setDetailError(
          err instanceof ApiError
            ? err.message
            : `Failed to load detailed evidence for ${selectedCellId}.`,
        );
      } finally {
        setDetailLoading(false);
      }
    })();
    return () => controller.abort();
  }, [selectedCellId, refreshTick, detailRetryTick]);

  const rankedHigh = useMemo(
    () =>
      [...(report?.high_confidence ?? [])].sort(
        (a, b) => b.baseline_bytes - a.baseline_bytes,
      ),
    [report],
  );

  const displayedPoints = useMemo(() => {
    if (!detail) return [];
    if (!zoomToWindow || detail.qualifying_windows.length === 0) {
      return detail.comparison_points;
    }
    const minStart = Math.min(
      ...detail.qualifying_windows.map((w) => hhmmToMinutes(w.start_utc.slice(11, 16))),
    );
    const maxEnd = Math.max(
      ...detail.qualifying_windows.map((w) => hhmmToMinutes(w.end_utc.slice(11, 16))),
    );
    const padMin = 60; // +/- 60 minutes context around detected window(s)
    return detail.comparison_points.filter((p) => {
      const m = hhmmToMinutes(p.time_of_day);
      return m >= minStart - padMin && m <= maxEnd + padMin;
    });
  }, [detail, zoomToWindow]);

  const selectSuspect = (cellId: string) => {
    setSelectedCellId(cellId);
    setSearchParams({ cell: cellId });
  };

  const openTopologyAtWindow = (cellId: string, siteId: string, startUtc: string) => {
    navigate(
      `/topology?ts=${encodeURIComponent(startUtc)}&site=${encodeURIComponent(siteId)}&cell=${encodeURIComponent(cellId)}`,
    );
  };

  if (loading && !report) {
    return <PageSkeleton cards={3} rows={3} />;
  }

  if (error && !report) {
    return (
      <ErrorBanner
        title="Sleeping Cell Analysis Unavailable"
        message={error}
        onRetry={() => void loadReport()}
      />
    );
  }

  if (!report) return null;

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-base font-semibold text-slate-100">
          Sleeping Cell Analysis (Day-1 Baseline vs Day-2 Zero-Traffic Anomaly)
        </h2>
        <p className="text-xs text-slate-400">
          Suspects are ranked by Day-1 matching-window traffic volume to prioritize high-impact silent cells while preserving companion detection windows.
        </p>
      </div>

      <section className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <KpiCard
          label="Unique High-Confidence Suspects"
          value={report.high_confidence_count}
          badge="A5"
          subtext={report.sleeping_cell_ids_csv || "None"}
          tone={report.high_confidence_count > 0 ? "amber" : "green"}
        />
        <KpiCard
          label="Borderline-Only Candidates"
          value={report.borderline_count}
          subtext="Standalone borderline cells without high-confidence run"
        />
        <KpiCard
          label="Total Qualifying Detection Windows"
          value={report.total_qualifying_windows}
          subtext="Includes companion runs on high-confidence cells"
          tone="cyan"
        />
      </section>

      {/* Expandable Methodology & Naturally Idle Exclusion */}
      <section className="rounded-lg bg-[#0f172a] border border-amber-500/30">
        <button
          type="button"
          onClick={() => setShowMethodology((s) => !s)}
          aria-expanded={showMethodology}
          className="w-full px-4 py-3 flex items-center justify-between gap-2 text-left text-xs font-semibold uppercase tracking-wider text-amber-300"
        >
          <span>Detection Thresholds, Companion Windows & Naturally Idle Exclusion</span>
          {showMethodology ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
        </button>
        {showMethodology && (
          <div className="px-4 pb-4 text-xs text-slate-300 space-y-2 border-t border-slate-800/80 pt-3 leading-relaxed">
            <p>
              <strong>Measured Observations vs Algorithmic Suspects:</strong> Traffic counters,{" "}
              <code className="text-cyan-300">avail_sec</code>, normalized PRB %, summed 5-minute RRC
              connection observations, and call attempts are confirmed SQLite telemetry. The
              sleeping-cell classification identifies sustained full-availability (300s) zero-traffic
              runs on Day 2 (<code className="text-slate-200">2026-12-08</code>) where matching Day-1 (
              <code className="text-slate-200">2026-12-07</code>) intervals carried ≥500 MB traffic,
              ≥50 summed RRC observations, ≥50 call attempts, and ≥15% mean PRB over ≥12 consecutive
              intervals (≥60 min).
            </p>
            <p>
              <strong>Naturally Idle Exclusion & Companion Windows:</strong> Overnight naturally idle
              cells carry minimal Day-1 baseline traffic (≤26 MB / ≤6 summed RRC observations) and are
              excluded to avoid false positives. Where a single missing interval or partial-availability
              reading splits a suspect&apos;s sleep episode, shorter companion windows (≥6 intervals)
              appear in the Qualifying Windows table as borderline windows belonging to that
              high-confidence cell.
            </p>
            <p className="text-slate-400">
              <em>Clarification:</em> Summed RRC connection observations represent per-interval
              radio connection counts across 5-minute windows, not unique subscribers; Day-1 baseline
              traffic is a historical reference comparison, not confirmed lost revenue.
            </p>
          </div>
        )}
      </section>

      {/* Ranked High-Confidence Suspect Table */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Ranked High-Confidence Suspects ({rankedHigh.length}) — Ordered by Day-1 Baseline Volume
          </h3>
          <span className="text-[11px] text-slate-400">Select row to inspect aligned Day-1 vs Day-2 charts</span>
        </div>

        {rankedHigh.length === 0 ? (
          <div className="p-4">
            <EmptyState
              title="No High-Confidence Sleeping Cells"
              description="No cells met all sustained zero-traffic and Day-1 baseline thresholds."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-3 py-2.5">Rank / Cell ID</th>
                  <th className="px-3 py-2.5">Site / Vendor</th>
                  <th className="px-3 py-2.5">Primary Window (UTC)</th>
                  <th className="px-3 py-2.5">Duration</th>
                  <th className="px-3 py-2.5">Avail</th>
                  <th className="px-3 py-2.5">D1 Ref Traffic</th>
                  <th className="px-3 py-2.5">D2 Actual</th>
                  <th className="px-3 py-2.5">D1 → D2 RRC Obs</th>
                  <th className="px-3 py-2.5">D1 → D2 Calls</th>
                  <th className="px-3 py-2.5">D1 → D2 PRB</th>
                  <th className="px-3 py-2.5">Topology</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {rankedHigh.map((c, idx) => {
                  const active = c.cell_id === selectedCellId;
                  return (
                    <tr
                      key={c.cell_id}
                      onClick={() => selectSuspect(c.cell_id)}
                      className={`cursor-pointer transition-colors ${
                        active ? "bg-amber-500/15" : "hover:bg-slate-800/45"
                      }`}
                    >
                      <td className="px-3 py-2 font-mono font-semibold text-amber-300 whitespace-nowrap">
                        #{idx + 1} {c.cell_id}
                      </td>
                      <td className="px-3 py-2 text-slate-300 whitespace-nowrap">
                        {c.site_id} · {c.vendor}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-300 whitespace-nowrap">
                        {c.start_utc.slice(11, 16)}–{c.end_utc.slice(11, 16)}
                      </td>
                      <td className="px-3 py-2 tabular-nums">{c.duration_minutes}m</td>
                      <td className="px-3 py-2 tabular-nums text-emerald-400">
                        {c.availability_pct.toFixed(1)}%
                      </td>
                      <td className="px-3 py-2 tabular-nums text-cyan-300">
                        {formatNumber(c.baseline_gb, 2)} GB
                      </td>
                      <td className="px-3 py-2 tabular-nums text-amber-300">
                        {formatNumber(c.actual_gb, 2)} GB
                      </td>
                      <td className="px-3 py-2 tabular-nums font-mono text-[11px]">
                        {formatNumber(c.baseline_rrc_conn)} → {c.actual_rrc_conn}
                      </td>
                      <td className="px-3 py-2 tabular-nums font-mono text-[11px]">
                        {formatNumber(c.baseline_call_attempts)} → {c.actual_call_attempts}
                      </td>
                      <td className="px-3 py-2 tabular-nums font-mono text-[11px]">
                        {c.baseline_avg_prb !== null ? `${c.baseline_avg_prb.toFixed(1)}%` : "NULL"} →{" "}
                        {c.actual_avg_prb !== null ? `${c.actual_avg_prb.toFixed(1)}%` : "NULL"}
                      </td>
                      <td className="px-3 py-2">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            openTopologyAtWindow(c.cell_id, c.site_id, c.start_utc);
                          }}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-cyan-500/20 text-[11px] text-cyan-300 border border-slate-700"
                        >
                          Inspect
                          <ArrowUpRight className="w-3 h-3" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Borderline-Only Section */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1.5">
          Borderline-Only Candidates ({report.borderline_count})
        </h3>
        {report.borderline.length === 0 ? (
          <p className="text-xs text-slate-400">
            Zero standalone borderline candidates detected (shorter companion runs belong to high-confidence suspects and are itemized below).
          </p>
        ) : (
          <div className="space-y-2 text-xs">
            {report.borderline.map((b) => (
              <div
                key={b.cell_id}
                className="rounded border border-slate-800 bg-[#0b1120] p-2.5 flex justify-between"
              >
                <span className="font-mono text-amber-200">{b.cell_id}</span>
                <span>{b.detection_rationale}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Interactive Suspect Evidence Charts */}
      {selectedCellId && (
        <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Aligned Day-1 vs Day-2 Evidence —{" "}
                <span className="font-mono text-amber-300">{selectedCellId}</span>
              </h3>
              {detail && (
                <p className="text-xs text-slate-400 mt-0.5">{detail.suspect.detection_rationale}</p>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-md border border-slate-700 overflow-hidden text-xs">
                <button
                  type="button"
                  onClick={() => setZoomToWindow(false)}
                  className={`px-2.5 py-1.5 ${
                    !zoomToWindow ? "bg-cyan-500/25 text-cyan-200 font-medium" : "bg-[#0b1120] text-slate-400"
                  }`}
                >
                  Full 24h (Reset)
                </button>
                <button
                  type="button"
                  onClick={() => setZoomToWindow(true)}
                  className={`inline-flex items-center gap-1 px-2.5 py-1.5 ${
                    zoomToWindow ? "bg-amber-500/25 text-amber-200 font-medium" : "bg-[#0b1120] text-slate-400"
                  }`}
                >
                  <ZoomIn className="w-3 h-3" />
                  Zoom Window
                </button>
              </div>

              <select
                value={selectedCellId}
                aria-label="Select sleeping cell suspect"
                onChange={(e) => selectSuspect(e.target.value)}
                className="px-3 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs font-mono text-slate-200 focus:outline-none focus:border-cyan-500"
              >
                {rankedHigh.map((c) => (
                  <option key={c.cell_id} value={c.cell_id}>
                    {c.cell_id} ({c.site_id})
                  </option>
                ))}
              </select>

              {detail && (
                <button
                  type="button"
                  onClick={() =>
                    openTopologyAtWindow(
                      detail.suspect.cell_id,
                      detail.suspect.site_id,
                      detail.suspect.start_utc,
                    )
                  }
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs font-medium bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-200 border border-cyan-500/40"
                >
                  Open in Topology
                  <ArrowUpRight className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          </div>

          {/* Persistent Color Legend */}
          <div className="flex flex-wrap items-center gap-4 text-xs text-slate-300">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-0.5 bg-cyan-400" /> Day 1 Baseline (2026-12-07)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-0.5 bg-amber-400" /> Day 2 Actual (2026-12-08)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded-sm bg-amber-500/25 border border-amber-500/50" />{" "}
              Detected Sleeping Window(s)
            </span>
          </div>

          {detailError ? (
            <ErrorBanner
              title={`Evidence Unavailable (${selectedCellId})`}
              message={detailError}
              onRetry={() => setDetailRetryTick((t) => t + 1)}
            />
          ) : detailLoading && !detail ? (
            <PageSkeleton cards={0} rows={2} />
          ) : detail ? (
            <div className="space-y-4">
              {/* Aligned Traffic Chart */}
              <div>
                <div className="text-xs font-medium text-slate-300 mb-2">
                  5-Minute Traffic (MB · Synchronized Hover)
                </div>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={displayedPoints} syncId="sleeping-cmp" margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                      <XAxis dataKey="time_of_day" stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} minTickGap={20} />
                      <YAxis stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} />
                      <Tooltip
                        content={
                          <ChartTooltip
                            labelFormatter={(tod) => `${tod} UTC`}
                            valueFormatter={(val, name) =>
                              val === null ? ["Missing", name] : [`${val.toFixed(2)} MB`, name]
                            }
                          />
                        }
                      />
                      <Legend wrapperStyle={{ fontSize: "11px" }} />
                      {detail.qualifying_windows.map((w) => (
                        <ReferenceArea
                          key={`${w.start_utc}-${w.end_utc}`}
                          x1={w.start_utc.slice(11, 16)}
                          x2={w.end_utc.slice(11, 16)}
                          fill="#F59E0B"
                          fillOpacity={0.22}
                        />
                      ))}
                      <Line
                        type="monotone"
                        dataKey="d1_traffic_mb"
                        name="Day 1 Baseline"
                        stroke="#06B6D4"
                        dot={false}
                        strokeWidth={1.8}
                        connectNulls={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="d2_traffic_mb"
                        name="Day 2 Actual"
                        stroke="#F59E0B"
                        dot={false}
                        strokeWidth={2}
                        connectNulls={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Supporting RRC & PRB Charts (Consistent Day 1 = Cyan, Day 2 = Amber) */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div>
                  <div className="text-xs font-medium text-slate-300 mb-2">
                    Summed 5-Minute RRC Connection Observations (Not Unique Users)
                  </div>
                  <div className="h-48">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={displayedPoints} syncId="sleeping-cmp" margin={{ top: 6, right: 10, left: 0, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                        <XAxis dataKey="time_of_day" stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} minTickGap={24} />
                        <YAxis stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} />
                        <Tooltip
                          content={
                            <ChartTooltip
                              labelFormatter={(tod) => `${tod} UTC`}
                              valueFormatter={(val, name) =>
                                val === null ? ["Missing", name] : [`${val} obs`, name]
                              }
                            />
                          }
                        />
                        <Legend wrapperStyle={{ fontSize: "11px" }} />
                        {detail.qualifying_windows.map((w) => (
                          <ReferenceArea
                            key={`rrc-${w.start_utc}-${w.end_utc}`}
                            x1={w.start_utc.slice(11, 16)}
                            x2={w.end_utc.slice(11, 16)}
                            fill="#F59E0B"
                            fillOpacity={0.2}
                          />
                        ))}
                        <Line type="monotone" dataKey="d1_rrc_conn" name="Day 1 RRC Obs" stroke="#06B6D4" dot={false} strokeWidth={1.6} connectNulls={false} />
                        <Line type="monotone" dataKey="d2_rrc_conn" name="Day 2 RRC Obs" stroke="#F59E0B" dot={false} strokeWidth={1.8} connectNulls={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div>
                  <div className="text-xs font-medium text-slate-300 mb-2">
                    Normalized PRB Utilization (% · NULLs preserved)
                  </div>
                  <div className="h-48">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={displayedPoints} syncId="sleeping-cmp" margin={{ top: 6, right: 10, left: 0, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                        <XAxis dataKey="time_of_day" stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} minTickGap={24} />
                        <YAxis domain={[0, 100]} stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} />
                        <Tooltip
                          content={
                            <ChartTooltip
                              labelFormatter={(tod) => `${tod} UTC`}
                              valueFormatter={(val, name) =>
                                val === null ? ["NULL / Missing", name] : [`${val.toFixed(2)}%`, name]
                              }
                            />
                          }
                        />
                        <Legend wrapperStyle={{ fontSize: "11px" }} />
                        {detail.qualifying_windows.map((w) => (
                          <ReferenceArea
                            key={`prb-${w.start_utc}-${w.end_utc}`}
                            x1={w.start_utc.slice(11, 16)}
                            x2={w.end_utc.slice(11, 16)}
                            fill="#F59E0B"
                            fillOpacity={0.2}
                          />
                        ))}
                        <Line type="monotone" dataKey="d1_prb_pct" name="Day 1 PRB (%)" stroke="#06B6D4" dot={false} strokeWidth={1.6} connectNulls={false} />
                        <Line type="monotone" dataKey="d2_prb_pct" name="Day 2 PRB (%)" stroke="#F59E0B" dot={false} strokeWidth={1.8} connectNulls={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>
            </div>
          ) : null}
        </section>
      )}

      {/* All Qualifying Windows (Including Companion Runs) */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            All Detected Qualifying Windows ({report.all_qualifying_runs.length}) — Including Companion Runs
          </h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3 py-2">Cell ID</th>
                <th className="px-3 py-2">Window Start UTC</th>
                <th className="px-3 py-2">Window End UTC</th>
                <th className="px-3 py-2">Duration</th>
                <th className="px-3 py-2">Window Confidence</th>
                <th className="px-3 py-2">D1 Baseline (GB)</th>
                <th className="px-3 py-2">D1 RRC Obs</th>
                <th className="px-3 py-2">Topology</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {report.all_qualifying_runs.map((r) => (
                <tr key={`${r.cell_id}-${r.start_utc}`} className="hover:bg-slate-800/40">
                  <td className="px-3 py-2 font-mono text-amber-300">{r.cell_id}</td>
                  <td className="px-3 py-2 font-mono text-slate-300">{r.start_utc}</td>
                  <td className="px-3 py-2 font-mono text-slate-400">{r.end_utc}</td>
                  <td className="px-3 py-2 tabular-nums">{r.duration_minutes}m</td>
                  <td className="px-3 py-2">
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase ${
                        r.confidence === "high"
                          ? "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                          : "bg-slate-700/50 text-slate-300 border border-slate-600"
                      }`}
                    >
                      {r.confidence}
                    </span>
                  </td>
                  <td className="px-3 py-2 tabular-nums text-cyan-300">{r.baseline_gb.toFixed(2)} GB</td>
                  <td className="px-3 py-2 tabular-nums">{formatNumber(r.baseline_rrc_conn)}</td>
                  <td className="px-3 py-2">
                    <button
                      type="button"
                      onClick={() => openTopologyAtWindow(r.cell_id, r.site_id, r.start_utc)}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-cyan-500/20 text-[11px] text-cyan-300 border border-slate-700"
                    >
                      Jump
                      <ArrowUpRight className="w-3 h-3" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
