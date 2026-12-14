import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertOctagon, ArrowUpRight, Moon, X } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, nocApi } from "../api/client";
import type {
  CellHistoryResponse,
  CellSnapshotSchema,
  SiteIncidentSchema,
  SleepingCellDetailResponse,
} from "../types/api";
import { formatNumber, formatUtcAndIst, formatUtcShort } from "../utils/format";
import { ChartTooltip } from "./ChartTooltip";
import { ErrorBanner } from "./LoadingSkeleton";
import { StateBadge } from "./StateBadge";

interface CellDrawerProps {
  cellId: string | null;
  snapshotCell: CellSnapshotSchema | null;
  selectedTs: string;
  onClose: () => void;
}

export const CellDrawer: React.FC<CellDrawerProps> = ({
  cellId,
  snapshotCell,
  selectedTs,
  onClose,
}) => {
  const navigate = useNavigate();
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const [history, setHistory] = useState<CellHistoryResponse | null>(null);
  const [siteIncidents, setSiteIncidents] = useState<SiteIncidentSchema[]>([]);
  const [sleepingDetail, setSleepingDetail] = useState<SleepingCellDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!cellId) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => closeBtnRef.current?.focus(), 30);
    return () => {
      window.clearTimeout(timer);
      previousFocusRef.current?.focus();
    };
  }, [cellId]);

  useEffect(() => {
    if (!cellId) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setSleepingDetail(null);

    void (async () => {
      try {
        const hist = await nocApi.getCellHistory(cellId, undefined, controller.signal);
        setHistory(hist);
        const incRes = await nocApi.getIncidents(
          { site: [hist.cell.site_id] },
          controller.signal,
        );
        setSiteIncidents(incRes.incidents);

        if (hist.sleeping_windows.length > 0) {
          try {
            const sc = await nocApi.getSleepingCellDetail(cellId, controller.signal);
            setSleepingDetail(sc);
          } catch {
            setSleepingDetail(null);
          }
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof ApiError ? err.message : "Failed to load cell investigation data.");
      } finally {
        setLoading(false);
      }
    })();

    return () => controller.abort();
  }, [cellId]);

  useEffect(() => {
    if (!cellId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cellId, onClose]);

  if (!cellId) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="fixed inset-0 bg-black/65" onClick={onClose} />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Cell investigation drawer for ${cellId}`}
        className="relative z-10 w-full max-w-2xl bg-[#0b1120] border-l border-slate-800 h-full overflow-y-auto p-5 flex flex-col gap-4"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h3 className="text-base font-mono font-bold text-slate-100">{cellId}</h3>
              {snapshotCell && <StateBadge state={snapshotCell.state} />}
            </div>
            {history && (
              <p className="text-xs text-slate-400 mt-1">
                Site <strong>{history.cell.site_id}</strong> · Cluster{" "}
                <strong>{history.cell.cluster}</strong> · Vendor{" "}
                <strong>{history.cell.vendor}</strong> · {history.cell.band_mhz} MHz ·{" "}
                Status: <span className="font-mono">{history.cell.status}</span>
                {history.cell.decommissioned_at
                  ? ` (decommissioned ${formatUtcShort(history.cell.decommissioned_at)})`
                  : ""}
              </p>
            )}
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            onClick={onClose}
            aria-label="Close investigation drawer"
            className="p-1.5 rounded-md border border-slate-800 text-slate-400 hover:text-slate-100 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Cross-page Investigation Actions */}
        {history && (
          <div className="flex flex-wrap gap-2">
            {siteIncidents.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  onClose();
                  navigate(`/incidents?site=${encodeURIComponent(history.cell.site_id)}`);
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium bg-red-500/15 hover:bg-red-500/25 text-red-200 border border-red-500/35"
              >
                <AlertOctagon className="w-3.5 h-3.5" />
                Open Site Incidents ({siteIncidents.length})
                <ArrowUpRight className="w-3 h-3" />
              </button>
            )}
            {(history.sleeping_windows.length > 0 || sleepingDetail) && (
              <button
                type="button"
                onClick={() => {
                  onClose();
                  navigate(`/sleeping-cells?cell=${encodeURIComponent(cellId)}`);
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 border border-amber-500/35"
              >
                <Moon className="w-3.5 h-3.5" />
                Open Sleeping Cell Evidence
                <ArrowUpRight className="w-3 h-3" />
              </button>
            )}
          </div>
        )}

        {/* Snapshot KPIs at selected interval */}
        {snapshotCell && (
          <div className="rounded-lg bg-[#111827] border border-slate-800 p-3">
            <div className="text-[11px] uppercase tracking-wider text-slate-400 mb-2">
              Interval Snapshot · {formatUtcAndIst(selectedTs).utc} ({formatUtcAndIst(selectedTs).ist})
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs font-mono tabular-nums">
              <div>
                <div className="text-slate-500 text-[10px]">Availability</div>
                <div className="text-slate-100">
                  {snapshotCell.avail_sec !== null ? `${snapshotCell.avail_sec} / 300 s` : "N/A"}
                </div>
              </div>
              <div>
                <div className="text-slate-500 text-[10px]">Traffic</div>
                <div className="text-cyan-300">
                  {snapshotCell.traffic_mb !== null ? `${formatNumber(snapshotCell.traffic_mb, 2)} MB` : "N/A"}
                </div>
              </div>
              <div>
                <div className="text-slate-500 text-[10px]">PRB Util</div>
                <div className="text-emerald-300">
                  {snapshotCell.prb_util_pct !== null ? `${snapshotCell.prb_util_pct.toFixed(2)}%` : "NULL"}
                </div>
              </div>
              <div>
                <div className="text-slate-500 text-[10px]">RRC Obs / Calls</div>
                <div className="text-slate-200">
                  {snapshotCell.rrc_conn !== null ? `${snapshotCell.rrc_conn} / ${snapshotCell.call_attempts ?? 0}` : "N/A"}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Sleeping-cell evidence summary if applicable */}
        {sleepingDetail && (
          <div className="rounded-lg bg-amber-950/25 border border-amber-500/35 p-3 text-xs space-y-1">
            <div className="font-semibold text-amber-300 flex items-center gap-1.5">
              <Moon className="w-3.5 h-3.5" />
              Sleeping-Cell Suspect Evidence ({sleepingDetail.qualifying_windows.length} window(s))
            </div>
            <p className="text-slate-200 leading-relaxed">{sleepingDetail.suspect.detection_rationale}</p>
          </div>
        )}

        {error && <ErrorBanner message={error} />}

        {loading && !history ? (
          <div className="space-y-3 animate-pulse">
            <div className="h-40 rounded-lg bg-[#111827] border border-slate-800" />
            <div className="h-40 rounded-lg bg-[#111827] border border-slate-800" />
          </div>
        ) : history ? (
          <>
            {/* 48h Traffic */}
            <div className="rounded-lg bg-[#111827] border border-slate-800 p-3">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-semibold text-slate-200">
                  48h Traffic per 5-min Interval (MB)
                </span>
                {history.sleeping_windows.length > 0 && (
                  <span className="text-[11px] text-amber-300">
                    Amber = sleeping window(s)
                  </span>
                )}
              </div>
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={history.points} syncId="cell-drawer" margin={{ top: 6, right: 10, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis
                      dataKey="ts_utc"
                      tickFormatter={(v: string) => `${v.slice(5, 10)} ${v.slice(11, 16)}`}
                      stroke="#64748B"
                      tick={{ fontSize: 10, fill: "#94A3B8" }}
                      minTickGap={36}
                    />
                    <YAxis stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} />
                    <Tooltip
                      content={
                        <ChartTooltip
                          labelFormatter={(v) => formatUtcShort(v)}
                          valueFormatter={(val) =>
                            val === null ? ["N/A", "Traffic"] : [`${val.toFixed(2)} MB`, "Traffic"]
                          }
                        />
                      }
                    />
                    {history.sleeping_windows.map((w) => (
                      <ReferenceArea
                        key={`${w.start_utc}-${w.end_utc}`}
                        x1={w.start_utc}
                        x2={w.end_utc}
                        fill="#F59E0B"
                        fillOpacity={0.22}
                      />
                    ))}
                    <ReferenceLine x={selectedTs} stroke="#E2E8F0" strokeDasharray="3 3" />
                    <Line type="monotone" dataKey="traffic_mb" name="Traffic" stroke="#06B6D4" dot={false} strokeWidth={1.7} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 48h Availability */}
            <div className="rounded-lg bg-[#111827] border border-slate-800 p-3">
              <div className="text-xs font-semibold text-slate-200 mb-2">
                48h Availability (seconds / 300s)
              </div>
              <div className="h-36">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={history.points} syncId="cell-drawer" margin={{ top: 6, right: 10, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis
                      dataKey="ts_utc"
                      tickFormatter={(v: string) => `${v.slice(5, 10)} ${v.slice(11, 16)}`}
                      stroke="#64748B"
                      tick={{ fontSize: 10, fill: "#94A3B8" }}
                      minTickGap={36}
                    />
                    <YAxis
                      domain={[0, 300]}
                      ticks={[0, 75, 150, 225, 300]}
                      stroke="#64748B"
                      tick={{ fontSize: 10, fill: "#94A3B8" }}
                    />
                    <Tooltip
                      content={
                        <ChartTooltip
                          labelFormatter={(v) => formatUtcShort(v)}
                          valueFormatter={(val) =>
                            val === null ? ["Missing", "Availability"] : [`${val} s`, "Availability"]
                          }
                        />
                      }
                    />
                    <ReferenceLine x={selectedTs} stroke="#E2E8F0" strokeDasharray="3 3" />
                    <Line
                      type="stepAfter"
                      dataKey="avail_sec"
                      name="Availability"
                      stroke="#22C55E"
                      dot={false}
                      strokeWidth={1.6}
                      connectNulls={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 48h Normalized PRB */}
            <div className="rounded-lg bg-[#111827] border border-slate-800 p-3">
              <div className="text-xs font-semibold text-slate-200 mb-2">
                48h Normalized PRB Utilization (% · NULL values preserved as gaps)
              </div>
              <div className="h-36">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={history.points} syncId="cell-drawer" margin={{ top: 6, right: 10, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis
                      dataKey="ts_utc"
                      tickFormatter={(v: string) => `${v.slice(5, 10)} ${v.slice(11, 16)}`}
                      stroke="#64748B"
                      tick={{ fontSize: 10, fill: "#94A3B8" }}
                      minTickGap={36}
                    />
                    <YAxis domain={[0, 100]} stroke="#64748B" tick={{ fontSize: 10, fill: "#94A3B8" }} />
                    <Tooltip
                      content={
                        <ChartTooltip
                          labelFormatter={(v) => formatUtcShort(v)}
                          valueFormatter={(val) =>
                            val === null ? ["NULL", "PRB"] : [`${val.toFixed(2)}%`, "PRB"]
                          }
                        />
                      }
                    />
                    {history.sleeping_windows.map((w) => (
                      <ReferenceArea
                        key={`prb-${w.start_utc}-${w.end_utc}`}
                        x1={w.start_utc}
                        x2={w.end_utc}
                        fill="#F59E0B"
                        fillOpacity={0.22}
                      />
                    ))}
                    <ReferenceLine x={selectedTs} stroke="#E2E8F0" strokeDasharray="3 3" />
                    <Line
                      type="monotone"
                      dataKey="prb_util_pct"
                      name="PRB"
                      stroke="#38BDF8"
                      dot={false}
                      strokeWidth={1.6}
                      connectNulls={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Site / Cell Incident Evidence */}
            <div className="rounded-lg bg-[#111827] border border-slate-800 p-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200 mb-2">
                <AlertOctagon className="w-4 h-4 text-cyan-400" />
                <span>Site {history.cell.site_id} Incident Evidence ({siteIncidents.length})</span>
              </div>
              {siteIncidents.length === 0 ? (
                <p className="text-xs text-slate-400">
                  No merged outage incidents recorded on site {history.cell.site_id}.
                </p>
              ) : (
                <div className="space-y-2">
                  {siteIncidents.map((inc) => {
                    const affectsThisCell = inc.affected_cell_ids.includes(cellId);
                    return (
                      <div
                        key={inc.incident_id}
                        className="rounded border border-slate-800 bg-[#0B1120] p-2.5 text-xs flex flex-wrap items-center justify-between gap-2"
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-medium text-slate-200">
                              {inc.incident_id}
                            </span>
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase ${
                                inc.classification === "unplanned"
                                  ? "bg-red-500/20 text-red-300 border border-red-500/40"
                                  : "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                              }`}
                            >
                              {inc.classification}
                            </span>
                            {affectsThisCell && (
                              <span className="text-[10px] text-amber-300 font-medium">
                                Includes {cellId}
                              </span>
                            )}
                          </div>
                          <div className="text-slate-400 font-mono text-[11px] mt-1">
                            [{inc.start_utc}, {inc.end_utc}) · {inc.duration_minutes}m · Cells:{" "}
                            {inc.affected_cell_ids.join(", ")}
                          </div>
                        </div>
                        {inc.maintenance_ticket && (
                          <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-800 text-cyan-300">
                            {inc.maintenance_ticket}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </>
        ) : null}
      </aside>
    </div>
  );
};
