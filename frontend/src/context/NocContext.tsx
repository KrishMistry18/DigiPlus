import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, clearApiCache, nocApi } from "../api/client";
import type { HealthResponse, OverviewResponse } from "../types/api";

interface NocContextValue {
  health: HealthResponse | null;
  overview: OverviewResponse | null;
  loading: boolean;
  error: string | null;
  refreshTick: number;
  refreshAll: () => void;
}

const NocContext = createContext<NocContextValue | null>(null);

export const NocProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState<number>(0);

  const loadHeaderState = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const h = await nocApi.getHealth(signal);
      setHealth(h);
      if (!h.database_available) {
        setOverview(null);
        setError(h.detail ?? "SQLite database is unavailable.");
        return;
      }
      const ov = await nocApi.getOverview(signal);
      setOverview(ov);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      const msg = err instanceof ApiError ? err.message : "Failed to connect to NOC backend.";
      setError(msg);
      setHealth((prev) =>
        prev ?? {
          status: "offline",
          database_available: false,
          clean_readings: 0,
          detail: msg,
        },
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadHeaderState(controller.signal);
    return () => controller.abort();
  }, [loadHeaderState, refreshTick]);

  const refreshAll = useCallback(() => {
    clearApiCache();
    setRefreshTick((t) => t + 1);
  }, []);

  return (
    <NocContext.Provider
      value={{ health, overview, loading, error, refreshTick, refreshAll }}
    >
      {children}
    </NocContext.Provider>
  );
};

export function useNoc(): NocContextValue {
  const ctx = useContext(NocContext);
  if (!ctx) throw new Error("useNoc must be used inside NocProvider");
  return ctx;
}

