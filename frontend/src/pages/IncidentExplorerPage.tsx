import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpDown, Download, RotateCcw, Search } from "lucide-react";
import { ApiError, nocApi } from "../api/client";
import { IncidentDrawer } from "../components/IncidentDrawer";
import { IncidentTimeline } from "../components/IncidentTimeline";
import { KpiCard } from "../components/KpiCard";
import { EmptyState, ErrorBanner, PageSkeleton } from "../components/LoadingSkeleton";
import { useNoc } from "../context/NocContext";
import type {
  IncidentsResponse,
  MaintenanceWindowSchema,
  SiteIncidentSchema,
} from "../types/api";
import { exportIncidentsCsv } from "../utils/format";

type SortKey = "start_utc" | "duration_minutes" | "site_id" | "cluster" | "affected_cell_count" | "classification";

export const IncidentExplorerPage: React.FC = () => {
  const { overview, refreshTick } = useNoc();

  const [data, setData] = useState<IncidentsResponse | null>(null);
  const [maintMap, setMaintMap] = useState<Record<string, MaintenanceWindowSchema>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [clsFilter, setClsFilter] = useState<"" | "unplanned" | "planned">("");
  const [clusterFilter, setClusterFilter] = useState<string>("");
  const [siteFilter, setSiteFilter] = useState<string>("");
  const [dateFilter, setDateFilter] = useState<string>("");
  const [minDuration, setMinDuration] = useState<number>(0);
  const [searchQuery, setSearchQuery] = useState<string>("");

  // Sorting & Drawer
  const [sortKey, setSortKey] = useState<SortKey>("start_utc");
  const [sortAsc, setSortAsc] = useState<boolean>(true);
  const [selectedIncident, setSelectedIncident] = useState<SiteIncidentSchema | null>(null);

  const loadData = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [incRes, mwRes] = await Promise.all([
        nocApi.getIncidents(undefined, signal),
        nocApi.getMaintenanceWindows(undefined, signal),
      ]);
      setData(incRes);
      const map: Record<string, MaintenanceWindowSchema> = {};
      for (const w of mwRes.windows) {
        map[w.ticket] = w;
      }
      setMaintMap(map);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof ApiError ? err.message : "Failed to load incidents.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, [loadData, refreshTick]);

  const clusters = useMemo(
    () => Array.from(new Set(data?.incidents.map((i) => i.cluster) ?? [])).sort(),
    [data],
  );
  const sites = useMemo(
    () => Array.from(new Set(data?.incidents.map((i) => i.site_id) ?? [])).sort(),
    [data],
  );

  const filteredAndSorted = useMemo(() => {
    if (!data) return [];
    const q = searchQuery.trim().toLowerCase();

    const filtered = data.incidents.filter((inc) => {
      if (clsFilter && inc.classification !== clsFilter) return false;
      if (clusterFilter && inc.cluster !== clusterFilter) return false;
      if (siteFilter && inc.site_id !== siteFilter) return false;
      if (dateFilter && !inc.start_utc.startsWith(dateFilter) && !inc.end_utc.startsWith(dateFilter)) {
        return false;
      }
      if (inc.duration_minutes < minDuration) return false;
      if (q) {
        const hay = [
          inc.incident_id,
          inc.site_id,
          inc.cluster,
          inc.maintenance_ticket ?? "",
          ...inc.affected_cell_ids,
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    return filtered.sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      let cmp = 0;
      if (typeof av === "number" && typeof bv === "number") {
        cmp = av - bv;
      } else {
        cmp = String(av).localeCompare(String(bv));
      }
      return sortAsc ? cmp : -cmp;
    });
  }, [data, clsFilter, clusterFilter, siteFilter, dateFilter, minDuration, searchQuery, sortKey, sortAsc]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc((a) => !a);
    } else {
      setSortKey(key);
      setSortAsc(true);
    }
  };

  const clearFilters = () => {
    setClsFilter("");
    setClusterFilter("");
    setSiteFilter("");
    setDateFilter("");
    setMinDuration(0);
    setSearchQuery("");
  };

  if (loading && !data) {
    return <PageSkeleton cards={4} rows={2} />;
  }

  if (error && !data) {
    return <ErrorBanner title="Incidents Unavailable" message={error} onRetry={() => void loadData()} />;
  }

  if (!data) return null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            Incident Explorer — Merged Site Outages
          </h2>
          <p className="text-xs text-slate-400">
            Half-open [start, end) intervals from ≥2 consecutive avail_sec=0 readings, merged on strict site overlap.
          </p>
        </div>

        <button
          type="button"
          disabled={filteredAndSorted.length === 0}
          onClick={() => exportIncidentsCsv(filteredAndSorted)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-200 border border-cyan-500/40 disabled:opacity-40"
        >
          <Download className="w-3.5 h-3.5" />
          Export Filtered CSV ({filteredAndSorted.length})
        </button>
      </div>

      {/* Summary KPIs */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard label="Total Site Incidents" value={data.total_site_incidents} />
        <KpiCard
          label="Unplanned Incidents"
          value={data.unplanned_count}
          badge="A3"
          tone={data.unplanned_count > 0 ? "red" : "green"}
        />
        <KpiCard label="Planned Incidents" value={data.planned_count} tone="cyan" />
        <KpiCard label="Constituent Cell Runs" value={data.cell_incidents_count} />
      </section>

      {/* Filters */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-3.5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
        <div className="relative lg:col-span-2">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2.5" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search incident, site, cell, or ticket..."
            aria-label="Search incidents"
            className="w-full pl-8 pr-3 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
          />
        </div>

        <select
          value={clsFilter}
          aria-label="Filter by classification"
          onChange={(e) => setClsFilter(e.target.value as "" | "unplanned" | "planned")}
          className="px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
        >
          <option value="">All Classifications</option>
          <option value="unplanned">Unplanned</option>
          <option value="planned">Planned</option>
        </select>

        <select
          value={clusterFilter}
          aria-label="Filter by cluster"
          onChange={(e) => setClusterFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
        >
          <option value="">All Clusters</option>
          {clusters.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        <select
          value={siteFilter}
          aria-label="Filter by site"
          onChange={(e) => setSiteFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
        >
          <option value="">All Sites</option>
          {sites.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>

        <div className="flex gap-2">
          <select
            value={dateFilter}
            aria-label="Filter by UTC date"
            onChange={(e) => setDateFilter(e.target.value)}
            className="flex-1 px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
          >
            <option value="">All Dates</option>
            <option value="2026-12-07">2026-12-07</option>
            <option value="2026-12-08">2026-12-08</option>
          </select>
          <button
            type="button"
            onClick={clearFilters}
            title="Clear all filters"
            aria-label="Clear incident filters"
            className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 text-xs"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="sm:col-span-2 lg:col-span-6 flex flex-wrap items-center justify-between gap-3 pt-1 text-xs text-slate-400">
          <label className="inline-flex items-center gap-2">
            <span>Min Duration:</span>
            <input
              type="range"
              min={0}
              max={90}
              step={5}
              value={minDuration}
              onChange={(e) => setMinDuration(Number(e.target.value))}
              className="accent-cyan-400 cursor-pointer"
            />
            <span className="font-mono text-slate-200 tabular-nums">{minDuration} min</span>
          </label>
          <span className="tabular-nums">
            Showing <strong className="text-slate-200">{filteredAndSorted.length}</strong> of{" "}
            {data.total_site_incidents} incidents
          </span>
        </div>
      </section>

      {filteredAndSorted.length === 0 ? (
        <EmptyState
          title="No Incidents Match Filters"
          description="Adjust classification, cluster, site, date, duration, or search criteria."
          action={
            <button
              type="button"
              onClick={clearFilters}
              className="px-3 py-1.5 rounded-md text-xs font-medium bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
            >
              Reset Filters
            </button>
          }
        />
      ) : (
        <>
          <IncidentTimeline
            incidents={filteredAndSorted}
            coverageStartUtc={overview?.coverage_start_utc ?? null}
            coverageEndUtc={overview?.coverage_end_utc ?? null}
            selectedIncidentId={selectedIncident?.incident_id ?? null}
            onSelectIncident={(inc) => setSelectedIncident(inc)}
          />

          <div className="rounded-lg bg-[#0f172a] border border-slate-800/90 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#0b1120] border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    {(
                      [
                        ["incident_id", "Incident ID"],
                        ["site_id", "Site"],
                        ["cluster", "Cluster"],
                        ["start_utc", "Start UTC"],
                        ["end_utc", "End UTC"],
                        ["duration_minutes", "Duration"],
                        ["affected_cell_count", "Affected Cells"],
                        ["classification", "Classification"],
                      ] as [SortKey | "incident_id" | "end_utc", string][]
                    ).map(([k, label]) => (
                      <th key={label} className="px-3 py-2.5 font-semibold whitespace-nowrap">
                        {k === "incident_id" || k === "end_utc" ? (
                          label
                        ) : (
                          <button
                            type="button"
                            onClick={() => toggleSort(k)}
                            className="inline-flex items-center gap-1 hover:text-slate-100"
                          >
                            {label}
                            <ArrowUpDown className="w-3 h-3" />
                          </button>
                        )}
                      </th>
                    ))}
                    <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Ticket</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {filteredAndSorted.map((inc) => (
                    <tr
                      key={inc.incident_id}
                      onClick={() => setSelectedIncident(inc)}
                      className="hover:bg-slate-800/45 cursor-pointer transition-colors"
                    >
                      <td className="px-3 py-2 font-mono text-cyan-300 whitespace-nowrap">
                        {inc.incident_id}
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-200">{inc.site_id}</td>
                      <td className="px-3 py-2 text-slate-300">{inc.cluster}</td>
                      <td className="px-3 py-2 font-mono text-slate-300 whitespace-nowrap">
                        {inc.start_utc}
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-400 whitespace-nowrap">
                        {inc.end_utc}
                      </td>
                      <td className="px-3 py-2 tabular-nums text-slate-200">
                        {inc.duration_minutes} min
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-300">
                        {inc.affected_cell_count} ({inc.affected_cell_ids.join(", ")})
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={`px-2 py-0.5 rounded text-[11px] font-semibold uppercase ${
                            inc.classification === "unplanned"
                              ? "bg-red-500/20 text-red-300 border border-red-500/35"
                              : "bg-cyan-500/20 text-cyan-300 border border-cyan-500/35"
                          }`}
                        >
                          {inc.classification}
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-300">
                        {inc.maintenance_ticket ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      <IncidentDrawer
        incident={selectedIncident}
        maintenanceWindow={
          selectedIncident?.maintenance_ticket
            ? maintMap[selectedIncident.maintenance_ticket] ?? null
            : null
        }
        onClose={() => setSelectedIncident(null)}
      />
    </div>
  );
};

