import React, { useMemo, useState } from "react";
import type {
  CellSnapshotSchema,
  CellState,
  CellTopologySchema,
  ClusterBoxSchema,
} from "../types/api";
import { formatNumber, formatUtcShort } from "../utils/format";
import { CELL_STATE_META } from "../utils/topology";

interface TopologyGridProps {
  allCells: CellTopologySchema[];
  visibleCells: CellSnapshotSchema[];
  clusterBoxes: ClusterBoxSchema[];
  selectedCellId: string | null;
  onSelectCell: (cellId: string) => void;
}

const SCALE_X = 22;
const SCALE_Y = 26;
const PAD_X = 24;
const PAD_Y = 28;

function renderNodeSymbol(
  cx: number,
  cy: number,
  state: CellState,
  isSelected: boolean,
): React.ReactNode {
  const color = CELL_STATE_META[state].color;
  const ring = isSelected ? (
    <circle
      cx={cx}
      cy={cy}
      r={10.5}
      fill="none"
      stroke="#38BDF8"
      strokeWidth={1.8}
    />
  ) : null;

  switch (state) {
    case "Available":
      return (
        <>
          {ring}
          <circle cx={cx} cy={cy} r={5.4} fill={color} stroke="#080d18" strokeWidth={0.9} />
        </>
      );
    case "Sleeping":
      return (
        <>
          {ring}
          <polygon
            points={`${cx},${cy - 6.8} ${cx + 6.8},${cy} ${cx},${cy + 6.8} ${cx - 6.8},${cy}`}
            fill={color}
            stroke="#080d18"
            strokeWidth={0.9}
          />
        </>
      );
    case "Partial":
      return (
        <>
          {ring}
          <polygon
            points={`${cx},${cy - 6.4} ${cx + 6.2},${cy + 5.2} ${cx - 6.2},${cy + 5.2}`}
            fill={color}
            stroke="#080d18"
            strokeWidth={0.9}
          />
        </>
      );
    case "Down":
      return (
        <>
          {ring}
          <circle cx={cx} cy={cy} r={6.8} fill="#7F1D1D" fillOpacity={0.45} />
          <line
            x1={cx - 4.5}
            y1={cy - 4.5}
            x2={cx + 4.5}
            y2={cy + 4.5}
            stroke={color}
            strokeWidth={2.2}
            strokeLinecap="round"
          />
          <line
            x1={cx + 4.5}
            y1={cy - 4.5}
            x2={cx - 4.5}
            y2={cy + 4.5}
            stroke={color}
            strokeWidth={2.2}
            strokeLinecap="round"
          />
        </>
      );
    case "Missing":
      return (
        <>
          {ring}
          <rect
            x={cx - 4.8}
            y={cy - 4.8}
            width={9.6}
            height={9.6}
            fill="#0B1120"
            stroke={color}
            strokeWidth={1.8}
          />
        </>
      );
    case "Decommissioned":
      return (
        <>
          {ring}
          <circle
            cx={cx}
            cy={cy}
            r={5.0}
            fill="none"
            stroke={color}
            strokeWidth={1.6}
            strokeDasharray="2.5 1.8"
          />
        </>
      );
  }
}

export const TopologyGrid: React.FC<TopologyGridProps> = ({
  allCells,
  visibleCells,
  clusterBoxes,
  selectedCellId,
  onSelectCell,
}) => {
  const [hoveredCell, setHoveredCell] = useState<CellSnapshotSchema | null>(null);

  const bounds = useMemo(() => {
    if (!clusterBoxes.length) {
      return { minX: 0, maxX: 40, minY: -20, maxY: 2, width: 960, height: 640 };
    }
    const minX = Math.min(...clusterBoxes.map((b) => b.x0));
    const maxX = Math.max(...clusterBoxes.map((b) => b.x1));
    const minY = Math.min(...clusterBoxes.map((b) => b.y0));
    const maxY = Math.max(...clusterBoxes.map((b) => b.y1));
    const width = (maxX - minX) * SCALE_X + PAD_X * 2;
    const height = (maxY - minY) * SCALE_Y + PAD_Y * 2;
    return { minX, maxX, minY, maxY, width, height };
  }, [clusterBoxes]);

  const toSvgX = (x: number) => (x - bounds.minX) * SCALE_X + PAD_X;
  const toSvgY = (y: number) => (bounds.maxY - y) * SCALE_Y + PAD_Y;

  const visibleIds = useMemo(
    () => new Set(visibleCells.map((c) => c.cell_id)),
    [visibleCells],
  );

  return (
    <div className="relative rounded-lg bg-[#0b1120] border border-slate-800/90 p-3">
      <div className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${bounds.width} ${bounds.height}`}
          className="w-full h-auto min-w-[740px] max-h-[620px] select-none"
          role="img"
          aria-label="Logical cluster, site, and sector cell topology map"
        >
          {/* Cluster Group Boxes */}
          {clusterBoxes.map((box) => {
            const x = toSvgX(box.x0);
            const y = toSvgY(box.y1);
            const w = (box.x1 - box.x0) * SCALE_X;
            const h = (box.y1 - box.y0) * SCALE_Y;
            return (
              <g key={box.cluster}>
                <rect
                  x={x}
                  y={y}
                  width={w}
                  height={h}
                  rx={6}
                  fill="#111827"
                  fillOpacity={0.62}
                  stroke="#1E293B"
                  strokeWidth={1.2}
                />
                <text
                  x={toSvgX(box.label_x)}
                  y={toSvgY(box.label_y) + 4}
                  fill="#94A3B8"
                  fontSize={11}
                  fontWeight={700}
                  letterSpacing={0.8}
                >
                  {box.cluster}
                </text>
              </g>
            );
          })}

          {/* Faint stable anchors for cells filtered out */}
          {allCells.map((cell) => {
            if (visibleIds.has(cell.cell_id)) return null;
            return (
              <circle
                key={`anchor-${cell.cell_id}`}
                cx={toSvgX(cell.topo_x)}
                cy={toSvgY(cell.topo_y)}
                r={3.2}
                fill="#1E293B"
                fillOpacity={0.55}
              />
            );
          })}

          {/* Active Snapshot Cells */}
          {visibleCells.map((cell) => {
            const cx = toSvgX(cell.topo_x);
            const cy = toSvgY(cell.topo_y);
            const isSelected = cell.cell_id === selectedCellId;
            return (
              <g
                key={cell.cell_id}
                transform="translate(0,0)"
                className="cursor-pointer focus:outline-none"
                tabIndex={0}
                role="button"
                aria-label={`${cell.cell_id}, site ${cell.site_id}, ${cell.state}`}
                onMouseEnter={() => setHoveredCell(cell)}
                onMouseLeave={() => setHoveredCell((cur) => (cur?.cell_id === cell.cell_id ? null : cur))}
                onFocus={() => setHoveredCell(cell)}
                onBlur={() => setHoveredCell((cur) => (cur?.cell_id === cell.cell_id ? null : cur))}
                onClick={() => onSelectCell(cell.cell_id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectCell(cell.cell_id);
                  }
                }}
              >
                <circle cx={cx} cy={cy} r={9} fill="transparent" />
                {renderNodeSymbol(cx, cy, cell.state, isSelected)}
              </g>
            );
          })}
        </svg>
      </div>

      {/* Deterministic Hover Inspector Strip (zero clipping, works on keyboard focus too) */}
      <div className="mt-2.5 rounded-md bg-[#111827] border border-slate-800 px-3 py-2 min-h-[44px] flex flex-wrap items-center justify-between gap-2 text-xs">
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
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-slate-300 tabular-nums">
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
            Hover or focus any cell node to inspect live interval telemetry. Click any cell to open its 48-hour investigation drawer.
          </span>
        )}
      </div>
    </div>
  );
};

