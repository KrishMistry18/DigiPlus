import React, { useState } from "react";
import { Check, Copy, Terminal } from "lucide-react";
import { ErrorBanner, PageSkeleton } from "../components/LoadingSkeleton";
import { useNoc } from "../context/NocContext";
import { formatNumber } from "../utils/format";

const CopyCommandButton: React.FC<{ cmd: string }> = ({ cmd }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(cmd);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable in restricted contexts
    }
  };

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 shrink-0"
    >
      {copied ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
      <span>{copied ? "Copied" : "Copy"}</span>
    </button>
  );
};

export const ValidationPage: React.FC = () => {
  const { overview, loading, error, refreshAll } = useNoc();

  if (loading && !overview) return <PageSkeleton cards={4} rows={2} />;
  if (error && !overview) {
    return (
      <ErrorBanner
        title="Validation Data Unavailable"
        message={error}
        onRetry={refreshAll}
      />
    );
  }

  const baselineAnswers = [
    {
      id: "A1",
      metric: "Clean readings after R1 deduplication (Original Baseline)",
      value: "273,094",
    },
    {
      id: "A2",
      metric: "Total traffic in GB across 48h (Original Baseline)",
      value: "66,900.80 GB (66,900,802,794,584 bytes)",
    },
    {
      id: "A3",
      metric: "Unplanned incidents @ ≥2 consecutive down intervals (Original Baseline)",
      value: "19 unplanned (7 planned / 26 merged / 52 cell runs)",
    },
    {
      id: "A4",
      metric: "Mean normalized PRB across non-NULL readings (Original Baseline)",
      value: "42.06% (271,754 valid, 1,340 NULL)",
    },
    {
      id: "A5",
      metric: "High-confidence sleeping cell IDs (Original Baseline)",
      value: "MH3007-2,MH3323-3,MH3855-3,MH7333-1,MH8402-2",
    },
  ];

  const updatedAnswers = overview
    ? [
        {
          id: "A6",
          metric: "Total traffic after the change (late rows + R1), GB",
          value: `${formatNumber(overview.total_traffic_gb, 2)} GB (${formatNumber(overview.total_traffic_bytes)} bytes)`,
        },
        {
          id: "A7",
          metric: "Unplanned incidents after the change (≥3 consecutive down intervals / ≥15m)",
          value: `${overview.unplanned_incidents} unplanned (${overview.planned_incidents} planned / ${overview.total_site_incidents} merged / ${overview.cell_incidents} cell runs)`,
        },
        {
          id: "CR-Clean",
          metric: "Updated clean readings after late-row ingestion",
          value: formatNumber(overview.clean_readings),
        },
        {
          id: "CR-PRB",
          metric: "Updated mean normalized PRB across non-NULL readings",
          value: `${overview.mean_prb_pct.toFixed(2)}% (${formatNumber(overview.valid_prb_readings)} valid, ${formatNumber(overview.null_prb_readings)} NULL)`,
        },
        {
          id: "CR-Sleep",
          metric: "Updated high-confidence sleeping cell IDs",
          value: overview.sleeping_cell_ids_csv || "(none)",
        },
      ]
    : [];

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-base font-semibold text-slate-100">
          Technical Verification & Independent Validation
        </h2>
        <p className="text-xs text-slate-400">
          Clearly differentiates live backend-computed SQLite values from offline CLI verification artifacts that require PowerShell execution.
        </p>
      </div>

      {/* Updated Change-Request Answers (A6–A7) */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Change-Request Answers (A6–A7) — Live Updated SQLite Analytics
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Reflects incremental kpi_late.csv ingestion (+66 inserted, 32 replaced) and ≥3 consecutive down intervals (≥15 min).
            </p>
          </div>
          <span className="text-[11px] px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/35 font-medium">
            Backend API Connected (Not Independent Proof)
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3 py-2">Answer</th>
                <th className="px-3 py-2">Definition</th>
                <th className="px-3 py-2">Backend-Computed Value</th>
                <th className="px-3 py-2">Backend Status</th>
                <th className="px-3 py-2">Independent Verification</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {updatedAnswers.map((a) => (
                <tr key={a.id} className={a.id === "A6" || a.id === "A7" ? "bg-cyan-950/15" : undefined}>
                  <td className="px-3 py-2.5 font-mono font-bold text-cyan-300 whitespace-nowrap">{a.id}</td>
                  <td className="px-3 py-2.5 text-slate-200">{a.metric}</td>
                  <td className="px-3 py-2.5 font-mono text-slate-100">{a.value}</td>
                  <td className="px-3 py-2.5">
                    <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-cyan-500/15 text-cyan-300 border border-cyan-500/35 whitespace-nowrap">
                      Backend Live
                    </span>
                  </td>
                  <td className="px-3 py-2.5">
                    <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-700/60 text-slate-300 border border-slate-600 whitespace-nowrap">
                      Unavailable (Run CLI)
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Preserved Original Assessment Baseline (A1–A5) */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Original Baseline Assessment Answers (A1–A5) — Preserved Reference
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Immutable pre-change-request baseline prior to kpi_late.csv and 3-interval outage threshold update.
            </p>
          </div>
          <span className="text-[11px] px-2 py-0.5 rounded bg-slate-700/60 text-slate-200 border border-slate-600 font-medium">
            Original Baseline Snapshot
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3 py-2">Answer</th>
                <th className="px-3 py-2">Definition</th>
                <th className="px-3 py-2">Preserved Baseline Value</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {baselineAnswers.map((a) => (
                <tr key={a.id}>
                  <td className="px-3 py-2 font-mono font-bold text-slate-300">{a.id}</td>
                  <td className="px-3 py-2 text-slate-300">{a.metric}</td>
                  <td className="px-3 py-2 font-mono text-slate-100">{a.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Honest Offline CLI Verification Status & Working Directory Instructions */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Independent Raw-CSV Oracle (`scripts/verify_independent.py`)
            </h3>
            <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase bg-slate-700/60 text-slate-300 border border-slate-600">
              CLI Verification Only
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Reads original CSV files directly using Python&apos;s standard library with{" "}
            <strong>zero imports from production `src/` modules</strong>, dynamically infers vendor PRB
            scales, recomputes A1–A5 in memory, and exits non-zero on any mismatch. Run from the{" "}
            <strong className="text-slate-100">repository root</strong> in Windows PowerShell:
          </p>
          <div className="rounded-md bg-[#0b1120] border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
            <code className="text-xs font-mono text-cyan-300 flex items-center gap-2 overflow-x-auto">
              <Terminal className="w-3.5 h-3.5 text-slate-500 shrink-0" />
              python -m scripts.verify_independent --baseline-db night_shift_baseline.db --late-csv data/kpi_late.csv --min-down-intervals 3 --db-path night_shift.db
            </code>
            <CopyCommandButton cmd="python -m scripts.verify_independent --baseline-db night_shift_baseline.db --late-csv data/kpi_late.csv --min-down-intervals 3 --db-path night_shift.db" />
          </div>
          <div className="rounded-md bg-[#0b1120] border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
            <code className="text-xs font-mono text-cyan-300 overflow-x-auto">
              python -m scripts.verify_independent --db-path night_shift_baseline.db --min-down-intervals 2
            </code>
            <CopyCommandButton cmd="python -m scripts.verify_independent --db-path night_shift_baseline.db --min-down-intervals 2" />
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Automated Test Suites (Pytest & Frontend Checks)
            </h3>
            <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase bg-slate-700/60 text-slate-300 border border-slate-600">
              CLI Execution Only
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Pytest must be executed from the <strong className="text-slate-100">repository root</strong>;
            TypeScript and Vite build commands must be executed from{" "}
            <code className="text-cyan-300">frontend/</code>.
          </p>
          <div className="space-y-2">
            <div className="rounded-md bg-[#0b1120] border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
              <code className="text-xs font-mono text-cyan-300 overflow-x-auto">
                python -m pytest -v
              </code>
              <CopyCommandButton cmd="python -m pytest -v" />
            </div>
            <div className="rounded-md bg-[#0b1120] border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
              <code className="text-xs font-mono text-cyan-300 overflow-x-auto">
                Set-Location frontend; npm run typecheck; npm run build
              </code>
              <CopyCommandButton cmd="Set-Location frontend; npm run typecheck; npm run build" />
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};
