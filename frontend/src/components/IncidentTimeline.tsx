import React, { useMemo, useState } from "react";
import { ZoomIn, ZoomOut } from "lucide-react";
import type { SiteIncidentSchema } from "../types/api";
import { formatUtcShort } from "../utils/format";

interface IncidentTimelineProps {
  incidents: SiteIncidentSchema[];
  coverageStartUtc: string | null;
  coverageEndUtc: string | null;
  selectedIncidentId: string | null;
  onSelectIncident: (inc: SiteIncidentSchema) => void;
}

type TimelineScope = "all" | "2026-12-07" | "2026-12-08";

export const IncidentTimeline: React.FC<IncidentTimelineProps> = ({
  incidents,
  coverageStartUtc,
  coverageEndUtc,
  selectedIncidentId,
  onSelectIncident,
}) => {
  const [scope, setScope] = useState<TimelineScope>("all");
  const [zoomPct, setZoomPct] = useState<number>(100);
  const [hoveredInc, setHoveredInc] = useState<SiteIncidentSchema | null>(null);

  const axis = useMemo(() => {
    const fullStart = coverageStartUtc
      ? Date.parse(coverageStartUtc)
      : Math.min(...incidents.map((i) => Date.parse(i.start_utc)));
    const fullEnd = coverageEndUtc
      ? Date.parse(coverageEndUtc) + 5 * 60_000
      : Math.max(...incidents.map((i) => Date.parse(i.end_utc)));

    let startMs = fullStart;
    let endMs = fullEnd;
    if (scope === "2026-12-07") {
      startMs = Date.parse("2026-12-07T00:00:00Z");
      endMs = Date.parse("2026-12-08T00:00:00Z");
    } else if (scope === "2026-12-08") {
      startMs = Date.parse("2026-12-08T00:00:00Z");
      endMs = Date.parse("2026-12-09T00:00:00Z");
    }

    const span = Math.max(1, endMs - startMs);
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((frac) => {
      const t = new Date(startMs + frac * span).toISOString();
      return { frac, label: `${t.slice(5, 10)} ${t.slice(11, 16)}` };
    });
    return { startMs, endMs, span, ticks };
  }, [incidents, coverageStartUtc, coverageEndUtc, scope]);

  const scopedIncidents = useMemo(
    () =>
      incidents.filter((inc) => {
        const s = Date.parse(inc.start_utc);
        const e = Date.parse(inc.end_utc);
        return e > axis.startMs && s < axis.endMs;
      }),
    [incidents, axis],
  );

  if (incidents.length === 0) return null;

  return (
    <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Site Incident Timeline (Half-Open [start, end) UTC)
          </h3>
          <p className="text-[11px] text-slate-400">
            Hover bars for outage details; click any bar to inspect maintenance evidence and jump to topology.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-slate-700 overflow-hidden text-xs">
            {(
              [
                ["all", "Full 48h"],
                ["2026-12-07", "Day 1"],
                ["2026-12-08", "Day 2"],
              ] as [TimelineScope, string][]
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setScope(k)}
                className={`px-2.5 py-1 transition-colors ${
                  scope === k
                    ? "bg-cyan-500/25 text-cyan-200 font-medium"
                    : "bg-[#0b1120] text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="inline-flex items-center gap-1">
            <button
              type="button"
              onClick={() => setZoomPct((z) => Math.max(100, z - 50))}
              aria-label="Zoom out timeline"
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => {
                setZoomPct(100);
                setScope("all");
              }}
              className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-mono text-slate-200"
            >
              Reset ({zoomPct}%)
            </button>
            <button
              type="button"
              onClick={() => setZoomPct((z) => Math.min(300, z + 50))}
              aria-label="Zoom in timeline"
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Legend & Hover Strip */}
      <div className="rounded bg-[#0b1120] border border-slate-800 px-3 py-1.5 min-h-[34px] flex flex-wrap items-center justify-between gap-2 text-xs">
        {hoveredInc ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-mono font-semibold text-slate-100">
              {hoveredInc.site_id} ({hoveredInc.cluster})
            </span>
            <span
              className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase ${
                hoveredInc.classification === "unplanned"
                  ? "bg-red-500/20 text-red-300"
                  : "bg-cyan-500/20 text-cyan-300"
              }`}
            >
              {hoveredInc.classification}
            </span>
            <span className="font-mono text-[11px] text-slate-300">
              [{formatUtcShort(hoveredInc.start_utc)} → {formatUtcShort(hoveredInc.end_utc)}) ·{" "}
              <strong>{hoveredInc.duration_minutes}m</strong>
            </span>
            <span className="font-mono text-[11px] text-slate-400">
              Cells: {hoveredInc.affected_cell_ids.join(", ")}
            </span>
          </div>
        ) : (
          <span className="text-slate-400 text-[11px]">
            Showing {scopedIncidents.length} incident(s) in current timeline scope.
          </span>
        )}
        <div className="flex items-center gap-3 text-[11px] shrink-0">
          <span className="inline-flex items-center gap-1.5 text-red-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-red-500" /> Unplanned
          </span>
          <span className="inline-flex items-center gap-1.5 text-cyan-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-cyan-500 border border-cyan-300/60" /> Planned
          </span>
        </div>
      </div>

      {/* Timeline Bars */}
      <div className="overflow-x-auto">
        <div style={{ width: `${zoomPct}%`, minWidth: "100%" }}>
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
            {scopedIncidents.map((inc) => {
              const s = Math.max(axis.startMs, Date.parse(inc.start_utc));
              const e = Math.min(axis.endMs, Date.parse(inc.end_utc));
              const leftPct = Math.max(0, Math.min(100, ((s - axis.startMs) / axis.span) * 100));
              const widthPct = Math.max(0.8, ((e - s) / axis.span) * 100);
              const isSelected = inc.incident_id === selectedIncidentId;

              return (
                <div
                  key={inc.incident_id}
                  className={`grid grid-cols-[128px_1fr] gap-2 items-center py-1 px-1 rounded transition-colors ${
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

                  <div className="relative h-6 bg-[#0b1120] rounded border border-slate-800/70">
                    <button
                      type="button"
                      onClick={() => onSelectIncident(inc)}
                      onMouseEnter={() => setHoveredInc(inc)}
                      onMouseLeave={() => setHoveredInc((cur) => (cur?.incident_id === inc.incident_id ? null : cur))}
                      onFocus={() => setHoveredInc(inc)}
                      onBlur={() => setHoveredInc((cur) => (cur?.incident_id === inc.incident_id ? null : cur))}
                      style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                      aria-label={`Inspect incident ${inc.incident_id}`}
                      className={`absolute top-0.5 bottom-0.5 rounded-sm transition-opacity focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white cursor-pointer ${
                        inc.classification === "unplanned"
                          ? "bg-red-500 hover:bg-red-400"
                          : "bg-cyan-500/90 hover:bg-cyan-400 border border-cyan-200/70"
                      }`}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
