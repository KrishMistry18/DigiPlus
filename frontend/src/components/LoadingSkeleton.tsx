import React from "react";
import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";

export const PageSkeleton: React.FC<{ cards?: number; rows?: number }> = ({
  cards = 4,
  rows = 2,
}) => (
  <div className="space-y-4 animate-pulse" aria-busy="true" aria-label="Loading view">
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
      {Array.from({ length: cards }).map((_, idx) => (
        <div
          key={idx}
          className="h-24 rounded-lg bg-[#0f172a] border border-slate-800/80"
        />
      ))}
    </div>
    {Array.from({ length: rows }).map((_, idx) => (
      <div
        key={idx}
        className="h-64 rounded-lg bg-[#0f172a] border border-slate-800/80"
      />
    ))}
  </div>
);

export const ErrorBanner: React.FC<{
  title?: string;
  message: string;
  onRetry?: () => void;
}> = ({ title = "Backend Request Error", message, onRetry }) => (
  <div
    role="alert"
    className="rounded-lg border border-red-500/40 bg-red-950/30 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
  >
    <div className="flex items-start gap-3">
      <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
      <div>
        <h3 className="text-sm font-semibold text-red-200">{title}</h3>
        <p className="text-xs text-red-300/90 mt-0.5 leading-relaxed">{message}</p>
      </div>
    </div>
    {onRetry && (
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-red-500/20 hover:bg-red-500/30 text-red-100 border border-red-500/40 transition-colors shrink-0 self-start sm:self-auto"
      >
        <RefreshCw className="w-3.5 h-3.5" />
        Retry
      </button>
    )}
  </div>
);

export const EmptyState: React.FC<{
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ title, description, action }) => (
  <div className="rounded-lg border border-slate-800 bg-[#0f172a]/70 p-8 text-center flex flex-col items-center justify-center">
    <Inbox className="w-8 h-8 text-slate-500 mb-2" />
    <p className="text-sm font-medium text-slate-200">{title}</p>
    <p className="text-xs text-slate-400 mt-1 max-w-md">{description}</p>
    {action && <div className="mt-3">{action}</div>}
  </div>
);

