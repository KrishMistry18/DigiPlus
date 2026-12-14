import React, { useMemo } from "react";
import type { SiteIncidentSchema } from "../types/api";
import { formatUtcShort } from "../utils/format";

interface IncidentTimelineProps {
  incidents: SiteIncidentSchema[];
  coverageStartUtc: string | null;
  coverageEndUtc: string | null;
  selectedIncidentId: string | null;
  onSelectIncident: (inc: SiteIncidentSchema) => void;
}

export const IncidentTimeline: React.FC<IncidentTimelineProps> = ({
  incidents,
  coverageStartUtc,
  coverageEndUtc,
  selectedIncidentId,
  onSelectIncident,
}) => {
  const axis = useMemo(() => {
    const startMs = coverageStartUtc
      ? Date.parse(coverageStartUtc)
      : Math.min(...incidents.map((i) => Date.parse(i.start_utc)));
    const endMs = coverageEndUtc
      ? Date.parse(coverageEndUtc) + 5 * 60_000
      : Math.max(...incidents.map((i) => Date.parse(i.end_utc)));
    const span = Math.max(1, endMs - startMs);
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((frac) => {
      const t = new Date(startMs + frac * span).toISOString();
      return { frac, label: `${t.slice(5, 10)} ${t.slice(11, 16)}` };
    });
    return { startMs, endMs, span, ticks };
  }, [incidents, coverageStartUtc, coverageEndUtc]);

  if (incidents.length === 0) return null;

  return (
    <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Site Incident Timeline (Half-Open [start, end) UTC)
          </h3>
          <p className="text-[11px] text-slate-400">
            Click any incident bar to inspect constituent cell runs and maintenance evidence.
          </p>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="inline-flex items-center gap-1.5 text-red-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-red-500" /> Unplanned
          </span>
          <span className="inline-flex items-center gap-1.5 text-cyan-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-cyan-500" /> Planned
          </span>
        </div>
      </div>

      {/* Time Axis Header */}
      <div className="grid grid-cols-[128px_1fr] gap-2 items-center text-[10px] font-mono text-slate-400 pb-1.5 border-b border-slate-800">
        <div>SITE (CLUSTER)</div>
        <div className="relative h-4">
          {axis.ticks.map((tk) => (
            <span
              key={tk.frac}
              style={{
                left: `${tk.frac * 100}%`,
                transform:
                  tk.frac === 0
                    ? "translateX(0%)"
                    : tk.frac === 1
                      ? "translateX(-100%)"
                      : "translateX(-50%)",
              }}
              className="absolute top-0 whitespace-nowrap"
            >
              {tk.label}
            </span>
          ))}
        </div>
      </div>

      <div className="max-h-72 overflow-y-auto divide-y divide-slate-800/50 mt-1">
        {incidents.map((inc) => {
          const s = Date.parse(inc.start_utc);
          const e = Date.parse(inc.end_utc);
          const leftPct = Math.max(0, Math.min(100, ((s - axis.startMs) / axis.span) * 100));
          const widthPct = Math.max(0.6, ((e - s) / axis.span) * 100);
          const isSelected = inc.incident_id === selectedIncidentId;

          return (
            <div
              key={inc.incident_id}
              className={`grid grid-cols-[128px_1fr] gap-2 items-center py-1.5 px-1 rounded transition-colors ${
                isSelected ? "bg-slate-800/70" : "hover:bg-slate-800/35"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectIncident(inc)}
                className="text-left text-xs font-mono text-slate-200 hover:text-cyan-300 truncate"
                title={`${inc.site_id} (${inc.cluster})`}
              >
                {inc.site_id} <span className="text-slate-500">({inc.cluster})</span>
              </button>

              <div className="relative h-5 bg-[#0b1120] rounded border border-slate-800/70">
                <button
                  type="button"
                  onClick={() => onSelectIncident(inc)}
                  style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                  title={`${inc.incident_id} | ${formatUtcShort(inc.start_utc)} → ${formatUtcShort(inc.end_utc)} (${inc.duration_minutes}m) | ${inc.classification}`}
                  aria-label={`Inspect incident ${inc.incident_id}`}
                  className={`absolute top-0.5 bottom-0.5 rounded-sm transition-opacity focus:outline-none focus:ring-1 focus:ring-white ${
                    inc.classification === "unplanned"
                      ? "bg-red-500 hover:bg-red-400"
                      : "bg-cyan-500 hover:bg-cyan-400"
                  }`}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

