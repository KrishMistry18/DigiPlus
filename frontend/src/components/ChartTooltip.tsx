import React from "react";

export interface TooltipPayloadItem {
  name?: string;
  value?: number | string | null;
  color?: string;
  dataKey?: string | number;
  payload?: Record<string, unknown>;
}

interface ChartTooltipProps {
  active?: boolean;
  payload?: TooltipPayloadItem[];
  label?: string | number;
  labelFormatter?: (label: string, payload: TooltipPayloadItem[]) => string;
  valueFormatter?: (
    value: number | null,
    name: string,
    item: TooltipPayloadItem,
  ) => [string, string];
  unit?: string;
  nullLabel?: string;
}

export const ChartTooltip: React.FC<ChartTooltipProps> = ({
  active,
  payload,
  label,
  labelFormatter,
  valueFormatter,
  unit = "",
  nullLabel = "NULL / Missing",
}) => {
  if (!active || !payload || payload.length === 0) {
    return null;
  }

  const rawLabel = label !== undefined && label !== null ? String(label) : "";
  const formattedLabel = labelFormatter ? labelFormatter(rawLabel, payload) : rawLabel;

  return (
    <div className="rounded-md bg-[#0B1120] border border-slate-700/90 shadow-xl px-3 py-2 text-xs text-slate-100 min-w-[160px] max-w-[280px]">
      {formattedLabel && (
        <div className="font-mono text-[11px] font-semibold text-cyan-300 border-b border-slate-800 pb-1 mb-1.5">
          {formattedLabel}
        </div>
      )}
      <div className="space-y-1">
        {payload.map((entry, idx) => {
          const seriesName = String(entry.name ?? entry.dataKey ?? `Series ${idx + 1}`);
          const numericVal =
            typeof entry.value === "number" && !Number.isNaN(entry.value)
              ? entry.value
              : null;

          let displayVal: string;
          let displayName = seriesName;

          if (valueFormatter) {
            const [fv, fn] = valueFormatter(numericVal, seriesName, entry);
            displayVal = fv;
            displayName = fn;
          } else if (numericVal === null) {
            displayVal = nullLabel;
          } else {
            const formattedNum = Number.isInteger(numericVal)
              ? numericVal.toLocaleString("en-US")
              : numericVal.toLocaleString("en-US", {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                });
            displayVal = unit ? `${formattedNum} ${unit}` : formattedNum;
          }

          const payloadObj = entry.payload as Record<string, unknown> | undefined;
          const indicatorColor =
            (typeof payloadObj?.color === "string" && payloadObj.color) ||
            (typeof payloadObj?.fill === "string" && payloadObj.fill) ||
            entry.color ||
            "#06B6D4";

          return (
            <div key={`${seriesName}-${idx}`} className="flex items-center justify-between gap-3">
              <span className="inline-flex items-center gap-1.5 text-slate-300 truncate">
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{ backgroundColor: indicatorColor }}
                />
                <span className="truncate">{displayName}</span>
              </span>
              <span
                className={`font-mono tabular-nums font-semibold ${
                  numericVal === null ? "text-slate-400 italic" : "text-slate-100"
                }`}
              >
                {displayVal}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};

