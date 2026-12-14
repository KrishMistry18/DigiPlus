import type {
  CellHistoryResponse,
  DailyTrafficPoint,
  HealthResponse,
  HourlyTrafficPoint,
  IncidentsResponse,
  MaintenanceResponse,
  OverviewResponse,
  PipelineHealthResponse,
  SleepingCellDetailResponse,
  SleepingCellsResponse,
  TopSiteSchema,
  TopologyMetadataResponse,
  TopologySnapshotResponse,
  VendorPrbResponse,
} from "../types/api";

const RAW_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const memoryCache = new Map<string, { ts: number; data: unknown }>();
const CACHE_TTL_MS = 60_000;

export function clearApiCache(): void {
  memoryCache.clear();
}

function buildUrl(path: string, params?: Record<string, string | number | string[] | undefined>): string {
  const search = new URLSearchParams();
  if (params) {
    for (const [key, val] of Object.entries(params)) {
      if (val === undefined || val === "") continue;
      if (Array.isArray(val)) {
        for (const item of val) {
          if (item) search.append(key, item);
        }
      } else {
        search.set(key, String(val));
      }
    }
  }
  const qs = search.toString();
  return `${RAW_BASE}${path}${qs ? `?${qs}` : ""}`;
}

async function fetchJson<T>(
  path: string,
  options?: {
    params?: Record<string, string | number | string[] | undefined>;
    signal?: AbortSignal;
    cache?: boolean;
    timeoutMs?: number;
  },
): Promise<T> {
  const url = buildUrl(path, options?.params);
  const useCache = options?.cache ?? true;

  if (useCache) {
    const hit = memoryCache.get(url);
    if (hit && Date.now() - hit.ts < CACHE_TTL_MS) {
      return hit.data as T;
    }
  }

  const controller = new AbortController();
  const timeoutMs = options?.timeoutMs ?? 35_000; // Tolerate cold backend warm-up on first hit
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (options?.signal) {
    if (options.signal.aborted) {
      window.clearTimeout(timer);
      throw new DOMException("Aborted", "AbortError");
    }
    options.signal.addEventListener("abort", onExternalAbort, { once: true });
  }

  try {
    const res = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });

    if (!res.ok) {
      let detail = `HTTP ${res.status} (${res.statusText})`;
      try {
        const errBody = (await res.json()) as { detail?: string };
        if (errBody?.detail) detail = errBody.detail;
      } catch {
        // Keep HTTP fallback message
      }
      throw new ApiError(detail, res.status);
    }

    const data = (await res.json()) as T;
    if (useCache) {
      memoryCache.set(url, { ts: Date.now(), data });
    }
    return data;
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      if (options?.signal?.aborted) {
        throw err;
      }
      throw new ApiError(
        "Request timed out while waiting for the FastAPI backend (cold cache warm-up may still be finishing).",
        504,
      );
    }
    if (err instanceof ApiError) throw err;
    throw new ApiError(
      "Cannot reach FastAPI backend. Ensure `python -m uvicorn backend.main:app --port 8000` is running.",
      0,
    );
  } finally {
    window.clearTimeout(timer);
    if (options?.signal) {
      options.signal.removeEventListener("abort", onExternalAbort);
    }
  }
}

export const nocApi = {
  getHealth: (signal?: AbortSignal) =>
    fetchJson<HealthResponse>("/api/health", { signal, cache: false, timeoutMs: 10_000 }),

  getOverview: (signal?: AbortSignal) =>
    fetchJson<OverviewResponse>("/api/overview", { signal }),

  getHourlyTraffic: (params?: { start_utc?: string; end_utc?: string }, signal?: AbortSignal) =>
    fetchJson<HourlyTrafficPoint[]>("/api/traffic/hourly", { params, signal }),

  getDailyTraffic: (signal?: AbortSignal) =>
    fetchJson<DailyTrafficPoint[]>("/api/traffic/daily", { signal }),

  getVendorPrb: (signal?: AbortSignal) =>
    fetchJson<VendorPrbResponse>("/api/prb/vendors", { signal }),

  getTopSites: (params?: { limit?: number; cluster?: string[]; vendor?: string[] }, signal?: AbortSignal) =>
    fetchJson<TopSiteSchema[]>("/api/sites/top", { params, signal }),

  getTopologyMetadata: (signal?: AbortSignal) =>
    fetchJson<TopologyMetadataResponse>("/api/topology", { signal }),

  getTopologySnapshot: (
    params?: {
      ts?: string;
      cluster?: string[];
      vendor?: string[];
      site?: string[];
      state?: string[];
    },
    signal?: AbortSignal,
  ) =>
    fetchJson<TopologySnapshotResponse>("/api/topology/snapshot", {
      params,
      signal,
      cache: true,
      timeoutMs: 15_000,
    }),

  getCellHistory: (
    cellId: string,
    params?: { start_utc?: string; end_utc?: string },
    signal?: AbortSignal,
  ) =>
    fetchJson<CellHistoryResponse>(`/api/cells/${encodeURIComponent(cellId)}/history`, {
      params,
      signal,
    }),

  getIncidents: (
    params?: {
      classification?: string[];
      cluster?: string[];
      site?: string[];
      start_utc?: string;
      end_utc?: string;
      min_duration?: number;
      max_duration?: number;
    },
    signal?: AbortSignal,
  ) => fetchJson<IncidentsResponse>("/api/incidents", { params, signal }),

  getMaintenanceWindows: (siteId?: string, signal?: AbortSignal) =>
    fetchJson<MaintenanceResponse>("/api/maintenance", {
      params: siteId ? { site_id: siteId } : undefined,
      signal,
    }),

  getSleepingCells: (confidence?: "high" | "borderline", signal?: AbortSignal) =>
    fetchJson<SleepingCellsResponse>("/api/sleeping-cells", {
      params: confidence ? { confidence } : undefined,
      signal,
    }),

  getSleepingCellDetail: (cellId: string, signal?: AbortSignal) =>
    fetchJson<SleepingCellDetailResponse>(`/api/sleeping-cells/${encodeURIComponent(cellId)}`, {
      signal,
    }),

  getPipelineHealth: (signal?: AbortSignal) =>
    fetchJson<PipelineHealthResponse>("/api/pipeline/health", { signal }),
};

