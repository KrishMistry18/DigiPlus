import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  RotateCcw,
  Search,
} from "lucide-react";
import { ApiError, nocApi } from "../api/client";
import { CellDrawer } from "../components/CellDrawer";
import { EmptyState, ErrorBanner, PageSkeleton } from "../components/LoadingSkeleton";
import { StateBadge } from "../components/StateBadge";
import { TopologyGrid } from "../components/TopologyGrid";
import { useNoc } from "../context/NocContext";
import type {
  CellState,
  TopologyMetadataResponse,
  TopologySnapshotResponse,
} from "../types/api";
import { formatUtcAndIst } from "../utils/format";
import { CELL_STATE_META, CELL_STATE_ORDER } from "../utils/topology";

const SPEED_OPTIONS = [
  { label: "1x", delayMs: 900 },
  { label: "2x", delayMs: 450 },
  { label: "4x", delayMs: 200 },
];

export const CellTopologyPage: React.FC = () => {
  const { refreshTick } = useNoc();

  const [metadata, setMetadata] = useState<TopologyMetadataResponse | null>(null);
  const [snapshot, setSnapshot] = useState<TopologySnapshotResponse | null>(null);
  const [tsIndex, setTsIndex] = useState<number>(0);

  // Filters
  const [clusterFilter, setClusterFilter] = useState<string>("");
  const [vendorFilter, setVendorFilter] = useState<string>("");
  const [siteFilter, setSiteFilter] = useState<string>("");
  const [stateFilter, setStateFilter] = useState<CellState | "">("");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // Playback & Drawer
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [speedDelayMs, setSpeedDelayMs] = useState<number>(450);
  const [selectedCellId, setSelectedCellId] = useState<string | null>(null);

  const [metaLoading, setMetaLoading] = useState<boolean>(true);
  const [snapError, setSnapError] = useState<string | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);

  const snapAbortRef = useRef<AbortController | null>(null);
  const playbackTimerRef = useRef<number | null>(null);

  const loadMetadata = useCallback(async () => {
    setMetaLoading(true);
    setMetaError(null);
    try {
      const meta = await nocApi.getTopologyMetadata();
      setMetadata(meta);
      if (meta.timestamps.length > 0) {
        const defIdx = meta.default_timestamp_utc
          ? meta.timestamps.indexOf(meta.default_timestamp_utc)
          : 0;
        setTsIndex(defIdx >= 0 ? defIdx : 0);
      }
    } catch (err) {
      setMetaError(err instanceof ApiError ? err.message : "Failed to load topology metadata.");
    } finally {
      setMetaLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata, refreshTick]);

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

  // Fetch whenever timestamp or backend filters change
  useEffect(() => {
    if (!currentTs) return;
    void fetchSnapshot(currentTs);
    return () => {
      snapAbortRef.current?.abort();
    };
  }, [currentTs, fetchSnapshot, refreshTick]);

  // Sequential playback loop: waits for current frame's snapshot before scheduling next tick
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

  const selectedSnapshotCell = useMemo(
    () =>
      snapshot?.cells.find((c) => c.cell_id === selectedCellId) ?? null,
    [snapshot, selectedCellId],
  );

  const clearFilters = () => {
    setClusterFilter("");
    setVendorFilter("");
    setSiteFilter("");
    setStateFilter("");
    setSearchQuery("");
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
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            Logical Cell Topology & Historical Playback
          </h2>
          <p className="text-xs text-slate-400">
            Deterministic Cluster ({metadata.clusters.length}) → Site ({metadata.total_sites}) → Sector Cell ({metadata.total_cells}) grid. No fabricated coordinates.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="px-3 py-1.5 rounded-md bg-[#0f172a] border border-cyan-500/35 font-mono text-cyan-200 tabular-nums">
            {tsFormatted.utc}
          </div>
          <div className="px-3 py-1.5 rounded-md bg-[#0f172a] border border-slate-800 font-mono text-slate-300 tabular-nums">
            {tsFormatted.ist}
          </div>
        </div>
      </div>

      {/* Playback & Slider Controls */}
      <section className="rounded-lg bg-[#0f172a] border border-slate-800/90 p-3.5 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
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
              setTsIndex((i) => Math.max(0, i - 1));
            }}
            disabled={tsIndex <= 0}
            aria-label="Previous 5-minute interval"
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-40"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            Prev
          </button>

          <button
            type="button"
            onClick={() => {
              setIsPlaying(false);
              setTsIndex((i) => Math.min(metadata.timestamps.length - 1, i + 1));
            }}
            disabled={tsIndex >= metadata.timestamps.length - 1}
            aria-label="Next 5-minute interval"
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-40"
          >
            Next
            <ChevronRight className="w-3.5 h-3.5" />
          </button>

          <div className="inline-flex items-center rounded-md border border-slate-700 overflow-hidden ml-1">
            {SPEED_OPTIONS.map((opt) => (
              <button
                key={opt.label}
                type="button"
                onClick={() => setSpeedDelayMs(opt.delayMs)}
                className={`px-2.5 py-1.5 text-xs font-mono transition-colors ${
                  speedDelayMs === opt.delayMs
                    ? "bg-cyan-500/25 text-cyan-200"
                    : "bg-slate-800/80 text-slate-400 hover:text-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <span className="text-[11px] font-mono text-slate-400 ml-auto tabular-nums">
            Interval {tsIndex + 1} / {metadata.timestamps.length}
          </span>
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
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2 pt-1">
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
              setClusterFilter(e.target.value);
              setSiteFilter("");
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
        {CELL_STATE_ORDER.map((state) => (
          <button
            key={state}
            type="button"
            onClick={() => setStateFilter((cur) => (cur === state ? "" : state))}
            className={`text-left rounded-lg px-3 py-2 bg-[#0f172a] border transition-colors ${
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
              {CELL_STATE_META[state].symbolLabel} · {CELL_STATE_META[state].description}
            </div>
          </button>
        ))}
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
          clusterBoxes={metadata.cluster_boxes}
          selectedCellId={selectedCellId}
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
