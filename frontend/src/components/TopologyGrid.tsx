import React, { useMemo, useState } from "react";
import { Maximize2, Minimize2 } from "lucide-react";
import type {
  CellSnapshotSchema,
  CellState,
  CellTopologySchema,
} from "../types/api";
import { formatNumber, formatUtcShort } from "../utils/format";
import { CELL_STATE_META } from "../utils/topology";

interface TopologyGridProps {
  allCells: CellTopologySchema[];
  visibleCells: CellSnapshotSchema[];
  selectedCellId: string | null;
  focusedCluster: string | null;
  zoomScale: number;
  onToggleFocusCluster: (cluster: string | null) => void;
  onSelectCell: (cellId: string) => void;
}

function renderCellSvgSymbol(state: CellState, size: number, isSelected: boolean): React.ReactNode {
  const color = CELL_STATE_META[state].color;
  const c = size / 2;
  const r = size * 0.36;

  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
      {isSelected && (
        <circle
          cx={c}
          cy={c}
          r={c - 1}
          fill="none"
          stroke="#38BDF8"
          strokeWidth={1.8}
        />
      )}
      {state === "Available" && (
        <circle cx={c} cy={c} r={r} fill={color} stroke="#080d18" strokeWidth={0.9} />
      )}
      {state === "Sleeping" && (
        <polygon
          points={`${c},${c - r * 1.15} ${c + r * 1.15},${c} ${c},${c + r * 1.15} ${c - r * 1.15},${c}`}
          fill={color}
          stroke="#080d18"
          strokeWidth={0.9}
        />
      )}
      {state === "Partial" && (
        <polygon
          points={`${c},${c - r * 1.1} ${c + r * 1.1},${c + r * 0.9} ${c - r * 1.1},${c + r * 0.9}`}
          fill={color}
          stroke="#080d18"
          strokeWidth={0.9}
        />
      )}
      {state === "Down" && (
        <>
          <circle cx={c} cy={c} r={r * 1.15} fill="#7F1D1D" fillOpacity={0.55} />
          <line
            x1={c - r * 0.78}
            y1={c - r * 0.78}
            x2={c + r * 0.78}
            y2={c + r * 0.78}
            stroke={color}
            strokeWidth={2.2}
            strokeLinecap="round"
          />
          <line
            x1={c + r * 0.78}
            y1={c - r * 0.78}
            x2={c - r * 0.78}
            y2={c + r * 0.78}
            stroke={color}
            strokeWidth={2.2}
            strokeLinecap="round"
          />
        </>
      )}
      {state === "Missing" && (
        <rect
          x={c - r * 0.85}
          y={c - r * 0.85}
          width={r * 1.7}
          height={r * 1.7}
          fill="#0B1120"
          stroke={color}
          strokeWidth={1.8}
        />
      )}
      {state === "Decommissioned" && (
        <circle
          cx={c}
          cy={c}
          r={r * 0.92}
          fill="none"
          stroke={color}
          strokeWidth={1.6}
          strokeDasharray="2.4 1.6"
        />
      )}
    </svg>
  );
}

export const TopologyGrid: React.FC<TopologyGridProps> = ({
  allCells,
  visibleCells,
  selectedCellId,
  focusedCluster,
  zoomScale,
  onToggleFocusCluster,
  onSelectCell,
}) => {
  const [hoveredCell, setHoveredCell] = useState<CellSnapshotSchema | null>(null);

  const visibleMap = useMemo(() => {
    const map = new Map<string, CellSnapshotSchema>();
    for (const c of visibleCells) {
      map.set(c.cell_id, c);
    }
    return map;
  }, [visibleCells]);

  // Group all registered cells deterministically: Cluster -> Site -> Sector cells
  const clustersGrouped = useMemo(() => {
    const byCluster = new Map<string, Map<string, CellTopologySchema[]>>();
    const sorted = [...allCells].sort(
      (a, b) =>
        a.cluster.localeCompare(b.cluster) ||
        a.site_id.localeCompare(b.site_id) ||
        a.cell_id.localeCompare(b.cell_id),
    );
    for (const cell of sorted) {
      let sites = byCluster.get(cell.cluster);
      if (!sites) {
        sites = new Map();
        byCluster.set(cell.cluster, sites);
      }
      let list = sites.get(cell.site_id);
      if (!list) {
        list = [];
        sites.set(cell.site_id, list);
      }
      list.push(cell);
    }
    return Array.from(byCluster.entries()).map(([cluster, sitesMap]) => ({
      cluster,
      sites: Array.from(sitesMap.entries()).map(([siteId, cells]) => ({
        siteId,
        cells,
      })),
    }));
  }, [allCells]);

  const displayedClusters = useMemo(() => {
    if (!focusedCluster) return clustersGrouped;
    return clustersGrouped.filter((c) => c.cluster === focusedCluster);
  }, [clustersGrouped, focusedCluster]);

  const markerSize = focusedCluster
    ? Math.round(22 * zoomScale)
    : Math.round(15 * zoomScale);

  return (
    <div className="rounded-lg bg-[#0b1120] border border-slate-800/90 p-3 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <span>
          Logical Cluster → Site → Sector Grid ({clustersGrouped.length} clusters · {allCells.length} registered cells · Not a geographic map)
        </span>
        {focusedCluster && (
          <button
            type="button"
            onClick={() => onToggleFocusCluster(null)}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/20 text-cyan-200 border border-cyan-500/40 text-xs font-medium"
          >
            <Minimize2 className="w-3 h-3" />
            Exit {focusedCluster} Focus (Show All 8 Clusters)
          </button>
        )}
      </div>

      {/* Responsive 4x2 Cluster Overview on wide screens, or single Expanded Cluster */}
      <div className="overflow-x-auto">
        <div
          className={
            focusedCluster
              ? "grid grid-cols-1 gap-3"
              : "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3"
          }
        >
          {displayedClusters.map(({ cluster, sites }) => {
            let availCnt = 0;
            let downCnt = 0;
            let sleepCnt = 0;
            let partialCnt = 0;
            let missingCnt = 0;
            let decommCnt = 0;

            for (const s of sites) {
              for (const c of s.cells) {
                const snap = visibleMap.get(c.cell_id);
                if (!snap) continue;
                if (snap.state === "Available") availCnt += 1;
                else if (snap.state === "Down") downCnt += 1;
                else if (snap.state === "Sleeping") sleepCnt += 1;
                else if (snap.state === "Partial") partialCnt += 1;
                else if (snap.state === "Missing") missingCnt += 1;
                else if (snap.state === "Decommissioned") decommCnt += 1;
              }
            }

            const isFocused = focusedCluster === cluster;

            return (
              <section
                key={cluster}
                aria-label={`Cluster ${cluster}`}
                className={`rounded-lg bg-[#111827] border p-2.5 flex flex-col gap-2 ${
                  downCnt > 0
                    ? "border-red-500/40"
                    : sleepCnt > 0
                      ? "border-amber-500/40"
                      : "border-slate-800"
                }`}
              >
                <div className="flex items-center justify-between gap-1.5 border-b border-slate-800/80 pb-1.5">
                  <div className="flex items-center gap-1 flex-wrap min-w-0">
                    <span className="text-xs font-mono font-bold text-slate-100 mr-0.5">
                      {cluster}
                    </span>
                    {availCnt > 0 && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300">
                        {availCnt} OK
                      </span>
                    )}
                    {sleepCnt > 0 && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 font-semibold">
                        {sleepCnt} Sleep
                      </span>
                    )}
                    {partialCnt > 0 && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-orange-500/20 text-orange-300">
                        {partialCnt} Part
                      </span>
                    )}
                    {downCnt > 0 && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-red-500/20 text-red-300 font-semibold">
                        {downCnt} Down
                      </span>
                    )}
                    {missingCnt > 0 && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-600/30 text-slate-300">
                        {missingCnt} Miss
                      </span>
                    )}
                    {decommCnt > 0 && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-700/40 text-slate-400 border border-slate-600/40">
                        {decommCnt} Decomm
                      </span>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => onToggleFocusCluster(isFocused ? null : cluster)}
                    title={isFocused ? `Show all clusters` : `Inspect ${cluster}`}
                    aria-label={isFocused ? `Exit ${cluster} focus` : `Focus on ${cluster}`}
                    className="p-1 rounded text-slate-400 hover:text-cyan-300 hover:bg-slate-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
                  >
                    {isFocused ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
                  </button>
                </div>

                {/* Site Capsules Grid: 4 cols in compact 4x2 cluster view (or 5 cols), 4/5 cols in Focused view */}
                <div
                  className={
                    isFocused
                      ? "grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-2.5"
                      : "grid grid-cols-4 gap-1.5"
                  }
                >
                  {sites.map((site) => (
                    <div
                      key={site.siteId}
                      className={`rounded border border-slate-800/90 bg-[#0b1120]/90 ${
                        isFocused ? "p-2" : "px-1 py-1.5"
                      } flex flex-col items-center justify-center gap-1`}
                    >
                      {isFocused && (
                        <div className="text-[10px] font-mono text-slate-300 font-semibold tracking-tight">
                          {site.siteId}
                        </div>
                      )}
                      <div className="flex items-center justify-center gap-0.5">
                        {site.cells.map((cell) => {
                          const snap = visibleMap.get(cell.cell_id);
                          if (!snap) {
                            return (
                              <span
                                key={cell.cell_id}
                                style={{ width: markerSize, height: markerSize }}
                                title={`${cell.cell_id} (filtered out)`}
                                className="inline-flex items-center justify-center opacity-20"
                              >
                                <span className="w-2 h-2 rounded-full bg-slate-600" />
                              </span>
                            );
                          }
                          const isSelected = cell.cell_id === selectedCellId;
                          return (
                            <button
                              key={cell.cell_id}
                              type="button"
                              onClick={() => onSelectCell(cell.cell_id)}
                              onMouseEnter={() => setHoveredCell(snap)}
                              onMouseLeave={() =>
                                setHoveredCell((cur) =>
                                  cur?.cell_id === cell.cell_id ? null : cur,
                                )
                              }
                              onFocus={() => setHoveredCell(snap)}
                              onBlur={() =>
                                setHoveredCell((cur) =>
                                  cur?.cell_id === cell.cell_id ? null : cur,
                                )
                              }
                              aria-label={`${cell.cell_id}, site ${cell.site_id}, ${snap.state}`}
                              style={{
                                width: Math.max(18, markerSize + 3),
                                height: Math.max(18, markerSize + 3),
                              }}
                              className="inline-flex items-center justify-center rounded hover:bg-slate-800/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 cursor-pointer"
                            >
                              {renderCellSvgSymbol(snap.state, markerSize, isSelected)}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      </div>

      {/* Hover / Keyboard Focus Inspector Strip */}
      <div className="rounded-md bg-[#111827] border border-slate-800 px-3 py-2 min-h-[44px] flex flex-wrap items-center justify-between gap-2 text-xs">
        {hoveredCell ? (
          <>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-mono font-semibold text-cyan-300">{hoveredCell.cell_id}</span>
              <span
                className="px-1.5 py-0.5 rounded text-[11px] font-medium"
                style={{
                  color: CELL_STATE_META[hoveredCell.state].color,
                  backgroundColor: `${CELL_STATE_META[hoveredCell.state].color}20`,
                }}
              >
                {hoveredCell.state}
              </span>
              <span className="text-slate-300">
                Site <strong>{hoveredCell.site_id}</strong> · {hoveredCell.cluster} ·{" "}
                {hoveredCell.vendor} ({hoveredCell.band_mhz} MHz)
              </span>
              <span className="text-slate-400 font-mono text-[11px]">
                {formatUtcShort(hoveredCell.ts_utc)}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-slate-200 tabular-nums">
              <span>
                Avail:{" "}
                {hoveredCell.avail_sec !== null ? `${hoveredCell.avail_sec}s` : "N/A"}
              </span>
              <span>
                PRB:{" "}
                {hoveredCell.prb_util_pct !== null
                  ? `${hoveredCell.prb_util_pct.toFixed(2)}%`
                  : "NULL"}
              </span>
              <span>
                Traffic:{" "}
                {hoveredCell.traffic_mb !== null
                  ? `${formatNumber(hoveredCell.traffic_mb, 2)} MB`
                  : "N/A"}
              </span>
              <span>
                RRC Obs: {hoveredCell.rrc_conn !== null ? hoveredCell.rrc_conn : "N/A"}
              </span>
            </div>
          </>
        ) : (
          <span className="text-slate-400">
            Hover or Tab onto any cell symbol to inspect interval telemetry. Click any cell to open its 48-hour investigation drawer, or click a cluster&apos;s expand icon for labeled site tiles.
          </span>
        )}
      </div>
    </div>
  );
};
