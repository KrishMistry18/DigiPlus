import React, { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowUpRight, ShieldAlert, Wrench, X } from "lucide-react";
import type { MaintenanceWindowSchema, SiteIncidentSchema } from "../types/api";
import { formatUtcAndIst } from "../utils/format";

interface IncidentDrawerProps {
  incident: SiteIncidentSchema | null;
  maintenanceWindow: MaintenanceWindowSchema | null;
  onClose: () => void;
}

export const IncidentDrawer: React.FC<IncidentDrawerProps> = ({
  incident,
  maintenanceWindow,
  onClose,
}) => {
  const navigate = useNavigate();
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const prevFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!incident) return;
    prevFocusRef.current = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => closeBtnRef.current?.focus(), 30);
    return () => {
      window.clearTimeout(timer);
      prevFocusRef.current?.focus();
    };
  }, [incident]);

  useEffect(() => {
    if (!incident) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [incident, onClose]);

  if (!incident) return null;

  const startFmt = formatUtcAndIst(incident.start_utc);
  const endFmt = formatUtcAndIst(incident.end_utc);

  const openInTopology = (cellId?: string) => {
    const params = new URLSearchParams({
      ts: incident.start_utc,
      site: incident.site_id,
    });
    if (cellId) params.set("cell", cellId);
    onClose();
    navigate(`/topology?${params.toString()}`);
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="fixed inset-0 bg-black/65" onClick={onClose} />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Incident detail drawer for ${incident.incident_id}`}
        className="relative z-10 w-full max-w-xl bg-[#0b1120] border-l border-slate-800 h-full overflow-y-auto p-5 flex flex-col gap-4"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-mono font-bold text-slate-100">
                {incident.incident_id}
              </h3>
              <span
                className={`px-2 py-0.5 rounded text-[11px] font-semibold uppercase border ${
                  incident.classification === "unplanned"
                    ? "bg-red-500/20 text-red-300 border-red-500/40"
                    : "bg-cyan-500/20 text-cyan-300 border-cyan-500/40"
                }`}
              >
                {incident.classification}
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Site <strong>{incident.site_id}</strong> · Cluster{" "}
              <strong>{incident.cluster}</strong> · Duration{" "}
              <strong>{incident.duration_minutes} minutes</strong>
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            onClick={onClose}
            aria-label="Close incident drawer"
            className="p-1.5 rounded-md border border-slate-800 text-slate-400 hover:text-slate-100 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <button
          type="button"
          onClick={() => openInTopology(incident.affected_cell_ids[0])}
          className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md text-xs font-semibold bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-200 border border-cyan-500/40"
        >
          Inspect Site {incident.site_id} in Topology at Incident Start
          <ArrowUpRight className="w-3.5 h-3.5" />
        </button>

        <div className="rounded-lg bg-[#111827] border border-slate-800 p-3.5 text-xs space-y-2">
          <div className="font-semibold uppercase tracking-wider text-slate-400 text-[11px]">
            Half-Open Outage Interval [start, end)
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 font-mono tabular-nums">
            <div>
              <div className="text-slate-500 text-[10px]">Start (Inclusive)</div>
              <div className="text-slate-200">{startFmt.utc}</div>
              <div className="text-slate-400 text-[11px]">{startFmt.ist}</div>
            </div>
            <div>
              <div className="text-slate-500 text-[10px]">End (Exclusive)</div>
              <div className="text-slate-200">{endFmt.utc}</div>
              <div className="text-slate-400 text-[11px]">{endFmt.ist}</div>
            </div>
          </div>
        </div>

        <div className="rounded-lg bg-[#111827] border border-slate-800 p-3.5 text-xs space-y-2">
          <div className="flex items-center gap-2 font-semibold text-slate-200">
            <Wrench className="w-4 h-4 text-cyan-400" />
            <span>Maintenance Window Evidence</span>
          </div>
          {incident.classification === "planned" && maintenanceWindow ? (
            <div className="space-y-1.5 text-slate-300">
              <div>
                Matched Ticket:{" "}
                <strong className="font-mono text-cyan-300">
                  {maintenanceWindow.ticket}
                </strong>{" "}
                ({maintenanceWindow.activity})
              </div>
              <div className="font-mono text-[11px] text-slate-400">
                Approved UTC Window: [{maintenanceWindow.start_utc}, {maintenanceWindow.end_utc})
              </div>
              <div className="text-emerald-300 text-[11px]">
                Complete outage interval falls within this single approved maintenance window.
              </div>
            </div>
          ) : (
            <div className="flex items-start gap-2 text-red-300/90">
              <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                No single approved maintenance window for site {incident.site_id} fully contains [{incident.start_utc}, {incident.end_utc}). Classified as unplanned.
              </span>
            </div>
          )}
        </div>

        <div className="rounded-lg bg-[#111827] border border-slate-800 p-3.5 text-xs space-y-2">
          <div className="font-semibold text-slate-200">
            Constituent Cell Outage Runs ({incident.constituent_incidents.length}) ·{" "}
            {incident.affected_cell_count} Affected Cell(s)
          </div>
          <p className="text-[11px] text-slate-400">
            Click any affected cell below to open Cell Topology at its outage start timestamp.
          </p>
          <div className="space-y-2">
            {incident.constituent_incidents.map((ci) => (
              <button
                key={`${ci.cell_id}-${ci.start_utc}`}
                type="button"
                onClick={() => openInTopology(ci.cell_id)}
                className="w-full text-left rounded border border-slate-800 hover:border-cyan-500/50 bg-[#0b1120] px-3 py-2 flex flex-wrap items-center justify-between gap-2 font-mono transition-colors cursor-pointer"
              >
                <span className="text-cyan-300 font-semibold inline-flex items-center gap-1">
                  {ci.cell_id}
                  <ArrowUpRight className="w-3 h-3" />
                </span>
                <span className="text-slate-300 text-[11px]">
                  [{ci.start_utc}, {ci.end_utc})
                </span>
                <span className="text-slate-400 text-[11px]">
                  {ci.interval_count} x 5m ({ci.duration_minutes}m)
                </span>
              </button>
            ))}
          </div>
        </div>
      </aside>
    </div>
  );
};
