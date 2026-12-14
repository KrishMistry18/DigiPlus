import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  RotateCcw,
  Search,
  SkipBack,
  SkipForward,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { ApiError, nocApi } from "../api/client";
import { CellDrawer } from "../components/CellDrawer";
import { EmptyState, ErrorBanner, PageSkeleton } from "../components/LoadingSkeleton";
import { StateBadge } from "../components/StateBadge";
import { TopologyGrid } from "../components/TopologyGrid";
import { useNoc } from "../context/NocContext";
import type {
  CellState,
  SiteIncidentSchema,
  SleepingCellCandidateSchema,
  TopologyMetadataResponse,
  TopologySnapshotResponse,
} from "../types/api";
import { formatUtcAndIst, formatUtcShort } from "../utils/format";
import { CELL_STATE_META, CELL_STATE_ORDER } from "../utils/topology";

const SPEED_OPTIONS = [
  { label: "1x", delayMs: 900 },
  { label: "2x", delayMs: 450 },
  { label: "4x", delayMs: 200 },
];

export const CellTopologyPage: React.FC = () => {
  const { refreshTick } = useNoc();
  const [searchParams, setSearchParams] = useSearchParams();

  const [metadata, setMetadata] = useState<TopologyMetadataResponse | null>(null);
  const [snapshot, setSnapshot] = useState<TopologySnapshotResponse | null>(null);
  const [incidents, setIncidents] = useState<SiteIncidentSchema[]>([]);
  const [sleepingRuns, setSleepingRuns] = useState<SleepingCellCandidateSchema[]>([]);
  const [tsIndex, setTsIndex] = useState<number>(0);

  // Filters & Layout Controls (seeded from URL params for cross-page navigation)
  const [clusterFilter, setClusterFilter] = useState<string>(
    () => searchParams.get("cluster") ?? "",
  );
  const [vendorFilter, setVendorFilter] = useState<string>(
    () => searchParams.get("vendor") ?? "",
  );
  const [siteFilter, setSiteFilter] = useState<string>(
    () => searchParams.get("site") ?? "",
  );
  const [stateFilter, setStateFilter] = useState<CellState | "">(
    () => (searchParams.get("state") as CellState | null) ?? "",
  );
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [focusedCluster, setFocusedCluster] = useState<string | null>(null);
  const [zoomScale, setZoomScale] = useState<number>(1.0);

  // Playback & Drawer
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [speedDelayMs, setSpeedDelayMs] = useState<number>(450);
  const [selectedCellId, setSelectedCellId] = useState<string | null>(
    () => searchParams.get("cell") ?? null,
  );

  const [metaLoading, setMetaLoading] = useState<boolean>(true);
  const [snapError, setSnapError] = useState<string | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);

  const snapAbortRef = useRef<AbortController | null>(null);
  const playbackTimerRef = useRef<number | null>(null);

  const loadMetadata = useCallback(async () => {
    setMetaLoading(true);
    setMetaError(null);
    try {
      const [meta, incRes, sleepRes] = await Promise.all([
        nocApi.getTopologyMetadata(),
        nocApi.getIncidents(),
        nocApi.getSleepingCells(),
      ]);
      setMetadata(meta);
      setIncidents(incRes.incidents);
      setSleepingRuns(sleepRes.all_qualifying_runs);

      const urlTs = searchParams.get("ts");
      if (meta.timestamps.length > 0) {
        const targetIdx = urlTs
          ? meta.timestamps.indexOf(urlTs)
          : meta.default_timestamp_utc
            ? meta.timestamps.indexOf(meta.default_timestamp_utc)
            : 0;
        setTsIndex(targetIdx >= 0 ? targetIdx : 0);
      }
    } catch (err) {
      setMetaError(err instanceof ApiError ? err.message : "Failed to load topology metadata.");
    } finally {
      setMetaLoading(false);
    }
  }, [searchParams]);

  useEffect(() => {
    void loadMetadata();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshTick]);

  // Sync URL query params when browser back/forward changes them
  useEffect(() => {
    const urlSite = searchParams.get("site") ?? "";
    const urlCluster = searchParams.get("cluster") ?? "";
    const urlCell = searchParams.get("cell") ?? null;
    const urlTs = searchParams.get("ts");

    setSiteFilter(urlSite);
    setClusterFilter(urlCluster);
    if (urlCell) setSelectedCellId(urlCell);
    if (urlTs && metadata) {
      const idx = metadata.timestamps.indexOf(urlTs);
      if (idx >= 0) setTsIndex(idx);
    }
  }, [searchParams, metadata]);

  const currentTs = metadata?.timestamps[tsIndex] ?? null;

  const fetchSnapshot = useCallback(
    async (tsUtc: string): Promise<boolean> => {
      if (snapAbortRef.current) {
        snapAbortRef.current.abort();
      }
      const controller = new AbortController();
      snapAbortRef.current = controller;

      try {
        const snap = await nocApi.getTopologySnapshot(
          {
            ts: tsUtc,
            cluster: clusterFilter ? [clusterFilter] : undefined,
            vendor: vendorFilter ? [vendorFilter] : undefined,
            site: siteFilter ? [siteFilter] : undefined,
            state: stateFilter ? [stateFilter] : undefined,
          },
          controller.signal,
        );
        setSnapshot(snap);
        setSnapError(null);
        return true;
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return false;
        }
        setSnapError(err instanceof ApiError ? err.message : "Snapshot load failed.");
        return false;
      }
    },
    [clusterFilter, vendorFilter, siteFilter, stateFilter],
  );

  useEffect(() => {
    if (!currentTs) return;
    void fetchSnapshot(currentTs);
    return () => {
      snapAbortRef.current?.abort();
    };
  }, [currentTs, fetchSnapshot, refreshTick]);

  useEffect(() => {
    if (
      !isPlaying ||
      !metadata ||
      metadata.timestamps.length === 0 ||
      !currentTs ||
      !snapshot ||
      snapshot.ts_utc !== currentTs
    ) {
      return;
    }

    let cancelled = false;
    playbackTimerRef.current = window.setTimeout(() => {
      if (cancelled) return;
      setTsIndex((prev) => {
        if (prev + 1 >= metadata.timestamps.length) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, speedDelayMs);

    return () => {
      cancelled = true;
      if (playbackTimerRef.current !== null) {
        window.clearTimeout(playbackTimerRef.current);
      }
    };
  }, [isPlaying, tsIndex, speedDelayMs, metadata, snapshot, currentTs]);

  const visibleCells = useMemo(() => {
    if (!snapshot) return [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return snapshot.cells;
    return snapshot.cells.filter(
      (c) =>
        c.cell_id.toLowerCase().includes(q) ||
        c.site_id.toLowerCase().includes(q),
    );
  }, [snapshot, searchQuery]);

  const dynamicStateCounts = useMemo(() => {
    const counts = Object.fromEntries(CELL_STATE_ORDER.map((s) => [s, 0])) as Record<
      CellState,
      number
    >;
    for (const c of visibleCells) {
      counts[c.state] = (counts[c.state] ?? 0) + 1;
    }
    return counts;
  }, [visibleCells]);

  const availableSites = useMemo(() => {
    if (!metadata) return [];
    if (!clusterFilter) return metadata.sites;
    return Array.from(
      new Set(
        metadata.cells
          .filter((c) => c.cluster === clusterFilter)
          .map((c) => c.site_id),
      ),
    ).sort();
  }, [metadata, clusterFilter]);

  const eventMarkers = useMemo(() => {
    if (!metadata || metadata.timestamps.length === 0) return [];
    const total = metadata.timestamps.length - 1;
    const markers: Array<{
      id: string;
      idx: number;
      pct: number;
      kind: "unplanned" | "planned" | "sleeping";
      label: string;
    }> = [];

    for (const inc of incidents) {
      const idx = metadata.timestamps.indexOf(inc.start_utc);
      if (idx >= 0) {
        markers.push({
          id: inc.incident_id,
          idx,
          pct: (idx / Math.max(1, total)) * 100,
          kind: inc.classification,
          label: `${inc.classification.toUpperCase()} Incident ${inc.site_id} @ ${formatUtcShort(inc.start_utc)}`,
        });
      }
    }

    for (const run of sleepingRuns) {
      if (run.confidence !== "high") continue;
      const idx = metadata.timestamps.indexOf(run.start_utc);
      if (idx >= 0) {
        markers.push({
          id: `${run.cell_id}-${run.start_utc}`,
          idx,
          pct: (idx / Math.max(1, total)) * 100,
          kind: "sleeping",
          label: `Sleeping Window ${run.cell_id} @ ${formatUtcShort(run.start_utc)}`,
        });
      }
    }
    return markers;
  }, [metadata, incidents, sleepingRuns]);

  const selectedSnapshotCell = useMemo(
    () => snapshot?.cells.find((c) => c.cell_id === selectedCellId) ?? null,
    [snapshot, selectedCellId],
  );

  const clearFilters = () => {
    setClusterFilter("");
    setVendorFilter("");
    setSiteFilter("");
    setStateFilter("");
    setSearchQuery("");
    setFocusedCluster(null);
    setSearchParams({});
  };

  if (metaLoading) {
    return <PageSkeleton cards={6} rows={2} />;
  }

  if (metaError || !metadata) {
    return (
      <ErrorBanner
        title="Topology Unavailable"
        message={metaError ?? "No topology metadata available."}
        onRetry={() => void loadMetadata()}
      />
    );
  }

  if (metadata.timestamps.length === 0) {
    return (
      <EmptyState
        title="No Intervals Found"
        description="The database contains registered cells but no 5-minute KPI intervals yet."
      />
    );
  }

  const tsFormatted = currentTs ? formatUtcAndIst(currentTs) : { utc: "—", ist: "—" };

  return (
    <div className="space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            Logical Cell Topology & Historical Playback
          </h2>
          <p className="text-xs text-slate-400">
            4×2 Cluster overview ({metadata.clusters.length} clusters · {metadata.total_sites} sites · {metadata.total_cells} cells). Click any cluster&apos;s expand icon for labeled sites or click any cell to investigate.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="px-2.5 py-1.5 rounded-md bg-[#0f172a] border border-cyan-500/35 font-mono text-cyan-200 tabular-nums">
            {tsFormatted.utc}
          </div>
          <div className="px-2.5 py-1.5 rounded-md bg-[#0f172a] border border-slate-800 font-mono text-slate-300 tabular-nums">
            {tsFormatted.ist}
          </div>
        </div>
      </div>

      {/* Playback, Event Markers, Zoom & Filters */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              setIsPlaying(false);
              setTsIndex(0);
            }}
            disabled={tsIndex <= 0}
            title="Jump to start"
            aria-label="Jump to start interval"
            className="p-1.5 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-40"
          >
            <SkipBack className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            onClick={() => {
              setIsPlaying(false);
              setTsIndex((i) => Math.max(0, i - 1));
            }}
            disabled={tsIndex <= 0}
            title="Previous interval"
            aria-label="Previous 5-minute interval"
            className="inline-flex items-center gap-1 px-2 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-40"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            Prev
          </button>

          <button
            type="button"
            onClick={() => setIsPlaying((p) => !p)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-200 border border-cyan-500/40 transition-colors"
          >
            {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            <span>{isPlaying ? "Pause" : "Play"}</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setIsPlaying(false);
              setTsIndex((i) => Math.min(metadata.timestamps.length - 1, i + 1));
            }}
            disabled={tsIndex >= metadata.timestamps.length - 1}
            title="Next interval"
            aria-label="Next 5-minute interval"
            className="inline-flex items-center gap-1 px-2 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-40"
          >
            Next
            <ChevronRight className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            onClick={() => {
              setIsPlaying(false);
              setTsIndex(metadata.timestamps.length - 1);
            }}
            disabled={tsIndex >= metadata.timestamps.length - 1}
            title="Jump to end"
            aria-label="Jump to end interval"
            className="p-1.5 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-40"
          >
            <SkipForward className="w-3.5 h-3.5" />
          </button>

          {/* Speed */}
          <div className="inline-flex items-center rounded-md border border-slate-700 overflow-hidden ml-1">
            {SPEED_OPTIONS.map((opt) => (
              <button
                key={opt.label}
                type="button"
                onClick={() => setSpeedDelayMs(opt.delayMs)}
                className={`px-2 py-1.5 text-xs font-mono transition-colors ${
                  speedDelayMs === opt.delayMs
                    ? "bg-cyan-500/25 text-cyan-200"
                    : "bg-slate-800/80 text-slate-400 hover:text-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {/* Exact Timestamp Dropdown */}
          <select
            value={currentTs ?? ""}
            aria-label="Jump to exact timestamp"
            onChange={(e) => {
              setIsPlaying(false);
              const idx = metadata.timestamps.indexOf(e.target.value);
              if (idx >= 0) setTsIndex(idx);
            }}
            className="px-2 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs font-mono text-slate-200 focus:outline-none focus:border-cyan-500"
          >
            {metadata.timestamps.map((ts) => (
              <option key={ts} value={ts}>
                {ts}
              </option>
            ))}
          </select>

          {/* Topology Zoom / Fit Controls */}
          <div className="inline-flex items-center gap-1 ml-auto">
            <button
              type="button"
              onClick={() => setZoomScale((z) => Math.max(0.85, Number((z - 0.15).toFixed(2))))}
              title="Zoom out markers"
              aria-label="Zoom out topology"
              className="p-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => {
                setZoomScale(1.0);
                setFocusedCluster(null);
              }}
              title="Reset zoom & fit all clusters"
              className="px-2 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-mono text-slate-200"
            >
              Fit ({Math.round(zoomScale * 100)}%)
            </button>
            <button
              type="button"
              onClick={() => setZoomScale((z) => Math.min(1.6, Number((z + 0.15).toFixed(2))))}
              title="Zoom in markers"
              aria-label="Zoom in topology"
              className="p-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <span className="text-[11px] font-mono text-slate-400 pl-2 tabular-nums">
              {tsIndex + 1}/{metadata.timestamps.length}
            </span>
          </div>
        </div>

        {/* Event Markers Track */}
        <div className="space-y-1">
          <div className="relative h-3.5 rounded bg-[#0b1120] border border-slate-800/80">
            {eventMarkers.map((mk) => (
              <button
                key={mk.id}
                type="button"
                onClick={() => {
                  setIsPlaying(false);
                  setTsIndex(mk.idx);
                }}
                style={{ left: `${mk.pct}%` }}
                title={mk.label}
                aria-label={mk.label}
                className={`absolute top-0.5 bottom-0.5 w-1.5 -translate-x-1/2 rounded-sm cursor-pointer ${
                  mk.kind === "unplanned"
                    ? "bg-red-500/85 hover:bg-red-400"
                    : mk.kind === "planned"
                      ? "bg-cyan-400/85 hover:bg-cyan-300"
                      : "bg-amber-400/90 hover:bg-amber-300"
                }`}
              />
            ))}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-400">
            <span>Event markers (click tick to jump): <span className="text-red-300">■ Unplanned</span> · <span className="text-cyan-300">■ Planned</span> · <span className="text-amber-300">■ Sleeping</span></span>
          </div>
        </div>

        <input
          type="range"
          min={0}
          max={metadata.timestamps.length - 1}
          value={tsIndex}
          aria-label="Select 5-minute timestamp interval"
          onChange={(e) => {
            setIsPlaying(false);
            setTsIndex(Number(e.target.value));
          }}
          className="w-full accent-cyan-400 cursor-pointer"
        />

        {/* Filters & Search */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2 pt-0.5">
          <div className="relative lg:col-span-2">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2.5" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search cell ID or site ID..."
              aria-label="Search cell ID or site ID"
              className="w-full pl-8 pr-3 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <select
            value={clusterFilter}
            aria-label="Filter by cluster"
            onChange={(e) => {
              const val = e.target.value;
              setClusterFilter(val);
              setSiteFilter("");
              if (val) setFocusedCluster(val);
            }}
            className="px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
          >
            <option value="">All Clusters</option>
            {metadata.clusters.map((cl) => (
              <option key={cl} value={cl}>
                {cl}
              </option>
            ))}
          </select>

          <select
            value={vendorFilter}
            aria-label="Filter by vendor"
            onChange={(e) => setVendorFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
          >
            <option value="">All Vendors</option>
            {metadata.vendors.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>

          <select
            value={siteFilter}
            aria-label="Filter by site"
            onChange={(e) => setSiteFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
          >
            <option value="">All Sites ({availableSites.length})</option>
            {availableSites.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <div className="flex gap-2">
            <select
              value={stateFilter}
              aria-label="Filter by cell state"
              onChange={(e) => setStateFilter(e.target.value as CellState | "")}
              className="flex-1 px-2.5 py-1.5 rounded-md bg-[#0b1120] border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
            >
              <option value="">All States</option>
              {CELL_STATE_ORDER.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={clearFilters}
              title="Reset topology filters"
              aria-label="Reset topology filters"
              className="px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 text-xs"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </section>

      {snapError && (
        <ErrorBanner
          title="Snapshot Fetch Warning"
          message={snapError}
          onRetry={() => {
            if (currentTs) void fetchSnapshot(currentTs);
          }}
        />
      )}

      {/* Dynamic State Counts & Legend */}
      <section className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        {CELL_STATE_ORDER.map((state) => {
          const fullDesc = `${CELL_STATE_META[state].symbolLabel} · ${CELL_STATE_META[state].description}`;
          return (
            <button
              key={state}
              type="button"
              title={`${state}: ${fullDesc}`}
              aria-label={`${state}: ${dynamicStateCounts[state]} cells. ${fullDesc}`}
              onClick={() => setStateFilter((cur) => (cur === state ? "" : state))}
              className={`group relative text-left rounded-lg px-3 py-2 bg-[#0f172a] border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 ${
                stateFilter === state
                  ? "border-cyan-400 bg-cyan-500/10"
                  : "border-slate-800 hover:border-slate-700"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <StateBadge state={state} />
                <span className="text-base font-bold tabular-nums text-slate-100">
                  {dynamicStateCounts[state]}
                </span>
              </div>
              <div className="text-[10px] text-slate-400 mt-1 truncate">
                {fullDesc}
              </div>
              <div
                role="tooltip"
                className="pointer-events-none opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 transition-opacity absolute left-0 right-0 top-full mt-1.5 z-30 rounded-md bg-[#0B1120] border border-slate-700 px-2.5 py-2 shadow-xl text-[11px] text-slate-200 leading-snug"
              >
                <div className="font-semibold text-cyan-300">{state}</div>
                <div className="text-slate-300 mt-0.5">{fullDesc}</div>
              </div>
            </button>
          );
        })}
      </section>

      {/* Topology Grid */}
      {visibleCells.length === 0 && snapshot ? (
        <EmptyState
          title="No Matching Cells"
          description="No cells match the active cluster, vendor, site, state, or search filters at this timestamp."
          action={
            <button
              type="button"
              onClick={clearFilters}
              className="px-3 py-1.5 rounded-md text-xs font-medium bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
            >
              Clear Filters
            </button>
          }
        />
      ) : (
        <TopologyGrid
          allCells={metadata.cells}
          visibleCells={visibleCells}
          selectedCellId={selectedCellId}
          focusedCluster={focusedCluster}
          zoomScale={zoomScale}
          onToggleFocusCluster={(cl) => setFocusedCluster(cl)}
          onSelectCell={(cid) => setSelectedCellId(cid)}
        />
      )}

      <CellDrawer
        cellId={selectedCellId}
        snapshotCell={selectedSnapshotCell}
        selectedTs={currentTs ?? ""}
        onClose={() => setSelectedCellId(null)}
      />
    </div>
  );
};
