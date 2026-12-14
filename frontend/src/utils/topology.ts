import type { CellState } from "../types/api";

export const CELL_STATE_ORDER: CellState[] = [
  "Available",
  "Sleeping",
  "Partial",
  "Down",
  "Missing",
  "Decommissioned",
];

export const CELL_STATE_META: Record<
  CellState,
  {
    color: string;
    bgClass: string;
    borderClass: string;
    textClass: string;
    symbolLabel: string;
    description: string;
  }
> = {
  Available: {
    color: "#22C55E",
    bgClass: "bg-emerald-500/15",
    borderClass: "border-emerald-500/40",
    textClass: "text-emerald-400",
    symbolLabel: "Solid Circle",
    description: "avail_sec = 300 and not in a sleeping window",
  },
  Sleeping: {
    color: "#F59E0B",
    bgClass: "bg-amber-500/15",
    borderClass: "border-amber-500/45",
    textClass: "text-amber-400",
    symbolLabel: "Diamond",
    description: "Inside detected high-confidence sleeping window",
  },
  Partial: {
    color: "#FB923C",
    bgClass: "bg-orange-500/15",
    borderClass: "border-orange-500/45",
    textClass: "text-orange-300",
    symbolLabel: "Triangle",
    description: "Partial availability (0 < avail_sec < 300)",
  },
  Down: {
    color: "#EF4444",
    bgClass: "bg-red-500/15",
    borderClass: "border-red-500/45",
    textClass: "text-red-400",
    symbolLabel: "Cross (X)",
    description: "Outage interval (avail_sec = 0)",
  },
  Missing: {
    color: "#64748B",
    bgClass: "bg-slate-500/15",
    borderClass: "border-slate-500/45",
    textClass: "text-slate-300",
    symbolLabel: "Open Square",
    description: "No telemetry row for expected active cell",
  },
  Decommissioned: {
    color: "#475569",
    bgClass: "bg-slate-700/20",
    borderClass: "border-slate-600/40",
    textClass: "text-slate-400",
    symbolLabel: "Ring",
    description: "Timestamp at or after decommissioned_at",
  },
};

