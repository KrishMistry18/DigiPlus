export interface HealthResponse {
  status: string;
  database_available: boolean;
  clean_readings: number;
  detail: string | null;
}

export interface OverviewResponse {
  registered_cells: number;
  total_sites: number;
  clean_readings: number;
  total_traffic_bytes: number;
  total_traffic_gb: number;
  total_traffic_tb: number;
  counter_resets: number;
  mean_prb_pct: number;
  mean_prb_exact: number;
  valid_prb_readings: number;
  null_prb_readings: number;
  total_site_incidents: number;
  planned_incidents: number;
  unplanned_incidents: number;
  cell_incidents: number;
  sleeping_cell_suspects: number;
  borderline_sleeping_candidates: number;
  sleeping_cell_ids: string[];
  sleeping_cell_ids_csv: string;
  coverage_start_utc: string | null;
  coverage_end_utc: string | null;
  interval_count: number;
}

export interface HourlyTrafficPoint {
  hour_utc: string;
  total_bytes: number;
  total_gb: number;
  reading_count: number;
  reset_count: number;
  mean_prb_pct: number | null;
}

export interface DailyTrafficPoint {
  day_utc: string;
  total_bytes: number;
  total_gb: number;
  reading_count: number;
  reset_count: number;
}

export interface VendorPrbSchema {
  vendor: string;
  cell_count: number;
  valid_count: number;
  null_count: number;
  min_pct: number | null;
  max_pct: number | null;
  mean_pct: number | null;
}

export interface VendorPrbResponse {
  global_mean_prb_pct: number;
  global_mean_prb_exact: number;
  valid_count: number;
  null_count: number;
  vendors: VendorPrbSchema[];
}

export interface TopSiteSchema {
  site_id: string;
  cluster: string | null;
  total_bytes: number;
  total_gb: number;
  reading_count: number;
  reset_count: number;
}

export interface CellTopologySchema {
  cell_id: string;
  site_id: string;
  cluster: string;
  vendor: string;
  band_mhz: number;
  status: string;
  decommissioned_at: string | null;
  topo_x: number;
  topo_y: number;
}

export interface ClusterBoxSchema {
  cluster: string;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  label_x: number;
  label_y: number;
}

export interface TopologyMetadataResponse {
  total_cells: number;
  total_sites: number;
  clusters: string[];
  vendors: string[];
  sites: string[];
  timestamps: string[];
  default_timestamp_utc: string | null;
  cluster_boxes: ClusterBoxSchema[];
  cells: CellTopologySchema[];
}

export type CellState =
  | "Available"
  | "Sleeping"
  | "Partial"
  | "Down"
  | "Missing"
  | "Decommissioned";

export interface CellSnapshotSchema {
  cell_id: string;
  site_id: string;
  cluster: string;
  vendor: string;
  band_mhz: number;
  decommissioned_at: string | null;
  topo_x: number;
  topo_y: number;
  ts_utc: string;
  state: CellState;
  avail_sec: number | null;
  prb_util_pct: number | null;
  traffic_bytes: number | null;
  traffic_mb: number | null;
  rrc_conn: number | null;
  call_attempts: number | null;
  drop_calls: number | null;
}

export interface TopologySnapshotResponse {
  ts_utc: string;
  ts_display_utc_ist: string;
  total_matching: number;
  state_counts: Record<CellState, number>;
  cells: CellSnapshotSchema[];
}

export interface TimeWindowSchema {
  start_utc: string;
  end_utc: string;
}

export interface CellTimePointSchema {
  ts_utc: string;
  delta_bytes: number;
  traffic_mb: number;
  avail_sec: number;
  prb_util_pct: number | null;
  rrc_conn: number;
  call_attempts: number;
  drop_calls: number;
  is_sleeping: boolean;
}

export interface CellHistoryResponse {
  cell: CellTopologySchema;
  sleeping_windows: TimeWindowSchema[];
  total_points: number;
  points: CellTimePointSchema[];
}

export interface CellIncidentSchema {
  cell_id: string;
  site_id: string;
  cluster: string;
  start_utc: string;
  end_utc: string;
  interval_count: number;
  duration_minutes: number;
}

export interface SiteIncidentSchema {
  incident_id: string;
  site_id: string;
  cluster: string;
  start_utc: string;
  end_utc: string;
  duration_minutes: number;
  affected_cell_ids: string[];
  affected_cell_count: number;
  classification: "planned" | "unplanned";
  maintenance_ticket: string | null;
  constituent_incidents: CellIncidentSchema[];
}

export interface IncidentsResponse {
  total_site_incidents: number;
  planned_count: number;
  unplanned_count: number;
  cell_incidents_count: number;
  filtered_count: number;
  incidents: SiteIncidentSchema[];
}

export interface MaintenanceWindowSchema {
  ticket: string;
  site_id: string;
  activity: string;
  start_utc: string;
  end_utc: string;
}

export interface MaintenanceResponse {
  count: number;
  windows: MaintenanceWindowSchema[];
}

export interface SleepingCellCandidateSchema {
  cell_id: string;
  site_id: string;
  cluster: string;
  vendor: string;
  start_utc: string;
  end_utc: string;
  duration_minutes: number;
  interval_count: number;
  baseline_matched_intervals: number;
  baseline_bytes: number;
  baseline_gb: number;
  actual_bytes: number;
  actual_gb: number;
  availability_pct: number;
  baseline_rrc_conn: number;
  actual_rrc_conn: number;
  baseline_call_attempts: number;
  actual_call_attempts: number;
  baseline_avg_prb: number | null;
  actual_avg_prb: number | null;
  confidence: "high" | "borderline";
  detection_rationale: string;
}

export interface SleepingCellsResponse {
  high_confidence_count: number;
  borderline_count: number;
  total_qualifying_windows: number;
  sleeping_cell_ids: string[];
  sleeping_cell_ids_csv: string;
  high_confidence: SleepingCellCandidateSchema[];
  borderline: SleepingCellCandidateSchema[];
  all_qualifying_runs: SleepingCellCandidateSchema[];
}

export interface SleepingComparisonPointSchema {
  time_of_day: string;
  ts_day2: string;
  d1_traffic_mb: number | null;
  d2_traffic_mb: number | null;
  d1_avail_sec: number | null;
  d2_avail_sec: number | null;
  d1_rrc_conn: number | null;
  d2_rrc_conn: number | null;
  d1_prb_pct: number | null;
  d2_prb_pct: number | null;
  in_sleeping_window: boolean;
}

export interface SleepingCellDetailResponse {
  suspect: SleepingCellCandidateSchema;
  qualifying_windows: TimeWindowSchema[];
  total_points: number;
  comparison_points: SleepingComparisonPointSchema[];
}

export interface IngestRunSchema {
  run_id: number;
  started_at_utc: string;
  finished_at_utc: string;
  workers: number;
  batch_size: number;
  raw_rows: number;
  clean_rows: number;
  duplicate_rows: number;
  elapsed_sec: number;
  rows_per_sec: number;
}

export interface PipelineHealthResponse {
  raw_rows: number | null;
  clean_rows: number;
  duplicate_rows: number | null;
  counter_resets: number;
  valid_prb_rows: number;
  null_prb_rows: number;
  expected_active_readings: number;
  observed_active_readings: number;
  missing_active_readings: number;
  latest_run_workers: number | null;
  latest_run_elapsed_sec: number | null;
  latest_run_rows_per_sec: number | null;
  vendor_prb_scales: Record<string, number>;
  ingest_history: IngestRunSchema[];
}

