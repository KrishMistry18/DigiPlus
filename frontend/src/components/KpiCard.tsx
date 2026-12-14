import React from "react";

type KpiTone = "default" | "cyan" | "green" | "amber" | "red";

const TONE_ACCENT: Record<KpiTone, string> = {
  default: "border-t-slate-600/60",
  cyan: "border-t-cyan-400",
  green: "border-t-emerald-400",
  amber: "border-t-amber-400",
  red: "border-t-red-500",
};

const TONE_VALUE: Record<KpiTone, string> = {
  default: "text-slate-100",
  cyan: "text-cyan-300",
  green: "text-emerald-400",
  amber: "text-amber-300",
  red: "text-red-400",
};

export const KpiCard: React.FC<{
  label: string;
  value: string | number;
  subtext?: string;
  tone?: KpiTone;
  badge?: string;
}> = ({ label, value, subtext, tone = "default", badge }) => (
  <div
    className={`rounded-lg bg-[#0f172a] border border-slate-800/90 border-t-2 ${TONE_ACCENT[tone]} px-3.5 py-3 flex flex-col justify-between min-h-[92px]`}
  >
    <div className="flex items-center justify-between gap-2">
      <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
        {label}
      </span>
      {badge && (
        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
          {badge}
        </span>
      )}
    </div>
    <div className={`text-xl font-semibold tabular-nums mt-1 ${TONE_VALUE[tone]}`}>
      {value}
    </div>
    {subtext && <div className="text-[11px] text-slate-400 mt-1 truncate">{subtext}</div>}
  </div>
);

