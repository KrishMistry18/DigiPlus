import React from "react";
import { ArrowUpRight } from "lucide-react";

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
  subtext?: React.ReactNode;
  tone?: KpiTone;
  badge?: string;
  onClick?: () => void;
  actionLabel?: string;
}> = ({ label, value, subtext, tone = "default", badge, onClick, actionLabel }) => {
  const baseClasses = `w-full text-left rounded-lg bg-[#0f172a] border border-slate-800/90 border-t-2 ${TONE_ACCENT[tone]} px-3.5 py-3 flex flex-col justify-between min-h-[96px]`;

  const inner = (
    <>
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
          {label}
        </span>
        <div className="flex items-center gap-1.5">
          {badge && (
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
              {badge}
            </span>
          )}
          {onClick && <ArrowUpRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-cyan-300 transition-colors" />}
        </div>
      </div>
      <div className={`text-2xl font-bold tabular-nums mt-1 ${TONE_VALUE[tone]}`}>
        {value}
      </div>
      {subtext && <div className="text-[11px] text-slate-400 mt-1.5 leading-snug">{subtext}</div>}
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-label={actionLabel ?? label}
        className={`group ${baseClasses} hover:border-cyan-500/50 hover:bg-[#131d36] transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400`}
      >
        {inner}
      </button>
    );
  }

  return <div className={baseClasses}>{inner}</div>;
};
