import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  AlertOctagon,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cpu,
  LayoutGrid,
  Menu,
  Moon,
  Radio,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import { useNoc } from "../context/NocContext";
import { formatNumber, formatUtcAndIst } from "../utils/format";

const NAV_ITEMS = [
  { to: "/", label: "Network Overview", icon: Activity },
  { to: "/topology", label: "Cell Topology", icon: LayoutGrid },
  { to: "/incidents", label: "Incident Explorer", icon: AlertOctagon },
  { to: "/sleeping-cells", label: "Sleeping Cell Analysis", icon: Moon },
  { to: "/pipeline", label: "Pipeline Health", icon: Cpu },
  { to: "/validation", label: "Validation", icon: ShieldCheck },
];

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { health, overview, loading, refreshAll } = useNoc();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const apiConnected = health?.status === "ok" && health.database_available;
  const apiStatusLabel = !health
    ? "Connecting"
    : apiConnected
      ? "API Connected"
      : health.status === "degraded"
        ? "DB Unavailable"
        : "API Offline";

  const coverageStart = overview?.coverage_start_utc
    ? formatUtcAndIst(overview.coverage_start_utc)
    : null;
  const coverageEnd = overview?.coverage_end_utc
    ? formatUtcAndIst(overview.coverage_end_utc)
    : null;

  return (
    <div className="min-h-screen bg-[#080d18] text-slate-100 flex">
      {/* Desktop / Tablet Persistent Sidebar */}
      <aside
        className={`hidden md:flex flex-col shrink-0 sticky top-0 h-screen overflow-y-auto bg-[#0b1120] border-r border-slate-800/80 transition-[width] duration-200 ${
          collapsed ? "w-16" : "w-60"
        }`}
        aria-label="Primary navigation"
      >
        <div className="h-14 px-3 border-b border-slate-800/80 flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="w-8 h-8 rounded-md bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center shrink-0">
              <Radio className="w-4 h-4 text-cyan-400" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="text-xs font-bold tracking-widest text-slate-100 truncate">
                  NIGHTWATCH
                </div>
                <div className="text-[10px] text-cyan-400/90 truncate">
                  DigiPlus Handover
                </div>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
          >
            {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
          </button>
        </div>

        <nav className="flex-1 p-2 space-y-1">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              title={collapsed ? label : undefined}
              aria-label={label}
              className={({ isActive }) =>
                `group relative flex items-center gap-2.5 px-2.5 py-2 rounded-md text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 ${
                  isActive
                    ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-300 hover:text-slate-100 hover:bg-slate-800/60 border border-transparent"
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              {!collapsed && <span className="truncate">{label}</span>}
              {collapsed && (
                <span className="pointer-events-none opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 transition-opacity fixed left-16 ml-2 z-50 px-2 py-1 rounded bg-[#0f172a] border border-slate-700 text-[11px] text-slate-100 whitespace-nowrap shadow-lg">
                  {label}
                </span>
              )}
            </NavLink>
          ))}
        </nav>

        {!collapsed && (
          <div className="p-3 border-t border-slate-800/80 text-[11px] text-slate-400 space-y-1 shrink-0">
            <div className="font-medium text-slate-300">Audit Scope</div>
            <div>48h Historical Dataset</div>
            <div className="tabular-nums text-slate-300">
              {overview ? `${formatNumber(overview.registered_cells)} cells · ${formatNumber(overview.total_sites)} sites` : "Awaiting API"}
            </div>
          </div>
        )}
      </aside>

      {/* Mobile Drawer Navigation */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative w-64 max-w-[80vw] bg-[#0b1120] border-r border-slate-800 flex flex-col z-10">
            <div className="h-14 px-4 border-b border-slate-800 flex items-center justify-between">
              <div>
                <div className="text-xs font-bold tracking-widest text-slate-100">NIGHTWATCH</div>
                <div className="text-[10px] text-cyan-400">DigiPlus Night Shift Handover</div>
              </div>
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                aria-label="Close navigation menu"
                className="p-1 text-slate-400 hover:text-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <nav className="p-2 space-y-1">
              {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === "/"}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium ${
                      isActive
                        ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                        : "text-slate-400 hover:text-slate-100 hover:bg-slate-800/60"
                    }`
                  }
                >
                  <Icon className="w-4 h-4" />
                  <span>{label}</span>
                </NavLink>
              ))}
            </nav>
          </aside>
        </div>
      )}

      {/* Main Content Shell */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-30 bg-[#0b1120]/95 backdrop-blur border-b border-slate-800/80 px-4 py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                aria-label="Open navigation menu"
                className="md:hidden p-1.5 rounded border border-slate-800 text-slate-300 hover:bg-slate-800"
              >
                <Menu className="w-4 h-4" />
              </button>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="text-sm sm:text-base font-semibold tracking-wide text-slate-100">
                    NIGHTWATCH — Network Operations Intelligence
                  </h1>
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded bg-slate-800/90 text-cyan-300 border border-slate-700/80">
                    DigiPlus Night Shift Handover
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-slate-400 mt-0.5">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="w-3 h-3 text-slate-500" />
                    {coverageStart && coverageEnd
                      ? `Historical Feed: ${coverageStart.utc} → ${coverageEnd.utc} (${coverageStart.ist.slice(0, 16)} → ${coverageEnd.ist})`
                      : "Historical Feed Coverage: Awaiting dataset"}
                  </span>
                  {overview && (
                    <span className="tabular-nums text-slate-500">
                      {overview.interval_count} intervals (5-min UTC)
                    </span>
                  )}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2.5 shrink-0">
              <div
                title="Backend REST API status (historical SQLite snapshot)"
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium border ${
                  apiConnected
                    ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
                    : "bg-red-500/10 border-red-500/35 text-red-300"
                }`}
              >
                <span
                  className={`w-2 h-2 rounded-full ${
                    apiConnected ? "bg-emerald-400" : "bg-red-400"
                  }`}
                />
                <span>{apiStatusLabel}</span>
                {health && apiConnected && (
                  <span className="text-slate-300 font-mono text-[11px] hidden sm:inline">
                    · {formatNumber(health.clean_readings)} archived rows
                  </span>
                )}
              </div>

              <button
                type="button"
                onClick={refreshAll}
                disabled={loading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 transition-colors disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
                <span>Refresh</span>
              </button>
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-5 max-w-[1680px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
};

