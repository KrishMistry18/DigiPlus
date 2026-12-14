import type { SiteIncidentSchema } from "../types/api";

export function formatUtcShort(tsUtc: string): string {
  // 2026-12-07T08:00:00Z -> 12-07 08:00 UTC
  if (tsUtc.length < 16) return tsUtc;
  return `${tsUtc.slice(5, 10)} ${tsUtc.slice(11, 16)} UTC`;
}

export function formatUtcAndIst(tsUtc: string): { utc: string; ist: string } {
  const date = new Date(tsUtc);
  if (Number.isNaN(date.getTime())) {
    return { utc: tsUtc, ist: tsUtc };
  }
  const utc =
    date.toISOString().slice(0, 16).replace("T", " ") + " UTC";

  // IST is fixed UTC+05:30
  const istDate = new Date(date.getTime() + (5 * 60 + 30) * 60_000);
  const ist =
    istDate.toISOString().slice(0, 16).replace("T", " ") + " IST";

  return { utc, ist };
}

export function formatNumber(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatPct(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "N/A";
  return `${n.toFixed(digits)}%`;
}

export function exportIncidentsCsv(incidents: SiteIncidentSchema[]): void {
  const headers = [
    "incident_id",
    "site_id",
    "cluster",
    "start_utc",
    "end_utc",
    "duration_minutes",
    "affected_cell_ids",
    "affected_cell_count",
    "classification",
    "maintenance_ticket",
  ];

  const escape = (val: string | number | null): string => {
    const s = val === null || val === undefined ? "" : String(val);
    if (s.includes(",") || s.includes('"') || s.includes("\n")) {
      return `"${s.replace(/"/g, '""')}"`;
    }
    return s;
  };

  const rows = incidents.map((i) =>
    [
      i.incident_id,
      i.site_id,
      i.cluster,
      i.start_utc,
      i.end_utc,
      i.duration_minutes,
      i.affected_cell_ids.join(";"),
      i.affected_cell_count,
      i.classification,
      i.maintenance_ticket ?? "",
    ]
      .map(escape)
      .join(","),
  );

  const csv = [headers.join(","), ...rows].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "nightwatch_filtered_incidents.csv";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

