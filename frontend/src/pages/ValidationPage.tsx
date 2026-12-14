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
      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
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
    return <ErrorBanner title="Validation Data Unavailable" message={error} onRetry={refreshAll} />;
  }

  const answers = overview
    ? [
        {
          id: "A1",
          metric: "Clean deduplicated readings",
          value: formatNumber(overview.clean_readings),
          source: "GET /api/overview (SQLite)",
        },
        {
          id: "A2",
          metric: "Total traffic (GB)",
          value: `${formatNumber(overview.total_traffic_gb, 2)} GB (${formatNumber(overview.total_traffic_bytes)} bytes)`,
          source: "GET /api/overview (SQLite LAG)",
        },
        {
          id: "A3",
          metric: "Unplanned site incidents",
          value: `${overview.unplanned_incidents} (${overview.planned_incidents} planned / ${overview.total_site_incidents} merged)`,
          source: "GET /api/overview (SQLite)",
        },
        {
          id: "A4",
          metric: "Mean normalized PRB (%)",
          value: `${overview.mean_prb_pct.toFixed(2)}% (${formatNumber(overview.valid_prb_readings)} valid, ${formatNumber(overview.null_prb_readings)} NULL)`,
          source: "GET /api/overview (SQLite)",
        },
        {
          id: "A5",
          metric: "Sleeping cell IDs",
          value: overview.sleeping_cell_ids_csv || "(none)",
          source: "GET /api/overview (SQLite)",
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
          Separates live backend-computed metrics from offline CLI verification artifacts that cannot execute inside the browser.
        </p>
      </div>

      {/* Live Backend Answers */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Live Backend Assessment Metrics (Queried from SQLite via API)
          </h3>
          <span className="text-[11px] px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/35 font-medium">
            Live API Connected
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3 py-2">Answer</th>
                <th className="px-3 py-2">Definition</th>
                <th className="px-3 py-2">Current Backend Value</th>
                <th className="px-3 py-2">Verification Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {answers.map((a) => (
                <tr key={a.id}>
                  <td className="px-3 py-2.5 font-mono font-bold text-cyan-300">{a.id}</td>
                  <td className="px-3 py-2.5 text-slate-200">{a.metric}</td>
                  <td className="px-3 py-2.5 font-mono text-slate-100">{a.value}</td>
                  <td className="px-3 py-2.5">
                    <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-cyan-500/15 text-cyan-300 border border-cyan-500/35">
                      Backend Live · {a.source}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Honest Offline CLI Verification Status */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Independent Raw-CSV Oracle (`scripts/verify_independent.py`)
            </h3>
            <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase bg-slate-700/60 text-slate-300 border border-slate-600">
              CLI Artifact Unavailable in Browser
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Reads original CSV files directly using Python&apos;s standard library with{" "}
            <strong>zero imports from production `src/` modules</strong>, infers vendor PRB scales from
            raw distributions, recomputes A1–A5 in memory, and exits non-zero on any mismatch. Expensive
            raw-CSV scans are intentionally not triggered automatically on browser page load.
          </p>
          <div className="rounded-md bg-[#0b1120] border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
            <code className="text-xs font-mono text-cyan-300 flex items-center gap-2">
              <Terminal className="w-3.5 h-3.5 text-slate-500" />
              python -m scripts.verify_independent
            </code>
            <CopyCommandButton cmd="python -m scripts.verify_independent" />
          </div>
        </div>

        <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Automated Test Suites (Pytest & TypeScript)
            </h3>
            <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase bg-slate-700/60 text-slate-300 border border-slate-600">
              CLI Execution Only
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Live pass/fail records for unit, integration, and API tests are produced by running the test
            runners in Windows PowerShell rather than inferred from the web runtime.
          </p>
          <div className="space-y-2">
            <div className="rounded-md bg-[#0b1120] border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
              <code className="text-xs font-mono text-cyan-300">python -m pytest -v</code>
              <CopyCommandButton cmd="python -m pytest -v" />
            </div>
            <div className="rounded-md bg-[#0b1120] border border-slate-800 px-3 py-2 flex items-center justify-between gap-2">
              <code className="text-xs font-mono text-cyan-300">npm run typecheck; npm run build</code>
              <CopyCommandButton cmd="npm run typecheck; npm run build" />
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};

