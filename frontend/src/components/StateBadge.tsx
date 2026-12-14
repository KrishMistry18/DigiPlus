import React from "react";
import type { CellState } from "../types/api";
import { CELL_STATE_META } from "../utils/topology";

export const StateSymbolSvg: React.FC<{ state: CellState; size?: number }> = ({
  state,
  size = 12,
}) => {
  const color = CELL_STATE_META[state].color;
  switch (state) {
    case "Available":
      return (
        <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true">
          <circle cx="6" cy="6" r="4.5" fill={color} />
        </svg>
      );
    case "Sleeping":
      return (
        <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true">
          <polygon points="6,1 11,6 6,11 1,6" fill={color} />
        </svg>
      );
    case "Partial":
      return (
        <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true">
          <polygon points="6,1.5 11,10.5 1,10.5" fill={color} />
        </svg>
      );
    case "Down":
      return (
        <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true">
          <line x1="2" y1="2" x2="10" y2="10" stroke={color} strokeWidth="2.2" strokeLinecap="round" />
          <line x1="10" y1="2" x2="2" y2="10" stroke={color} strokeWidth="2.2" strokeLinecap="round" />
        </svg>
      );
    case "Missing":
      return (
        <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true">
          <rect x="2" y="2" width="8" height="8" fill="none" stroke={color} strokeWidth="1.8" />
        </svg>
      );
    case "Decommissioned":
      return (
        <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true">
          <circle cx="6" cy="6" r="4.2" fill="none" stroke={color} strokeWidth="1.8" strokeDasharray="2 1.5" />
        </svg>
      );
  }
};

export const StateBadge: React.FC<{ state: CellState }> = ({ state }) => {
  const meta = CELL_STATE_META[state];
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-xs font-medium border ${meta.bgClass} ${meta.borderClass} ${meta.textClass}`}
    >
      <StateSymbolSvg state={state} size={11} />
      <span>{state}</span>
    </span>
  );
};

