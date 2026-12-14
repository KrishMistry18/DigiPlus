"""Pydantic v2 response schemas for the Night Shift Handover REST API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    database_available: bool
    db_path: str
    clean_readings: int
    cache_token: str
    detail: str | None = None


class OverviewResponse(BaseModel):
    registered_cells: int
    total_sites: int
    clean_readings: int
    total_traffic_bytes: int
    total_traffic_gb: float
    total_traffic_tb: float
    counter_resets: int
    mean_prb_pct: float
    mean_prb_exact: float
    valid_prb_readings: int
    null_prb_readings: int
    total_site_incidents: int
    planned_incidents: int
    unplanned_incidents: int
    cell_incidents: int
    sleeping_cell_suspects: int
    borderline_sleeping_candidates: int
    sleeping_cell_ids: list[str]
    sleeping_cell_ids_csv: str
    coverage_start_utc: str | None
    coverage_end_utc: str | None
    interval_count: int


class HourlyTrafficPoint(BaseModel):
    hour_utc: str
    total_bytes: int
    total_gb: float
    reading_count: int
    reset_count: int
    mean_prb_pct: float | None = None


class DailyTrafficPoint(BaseModel):
    day_utc: str
    total_bytes: int
    total_gb: float
    reading_count: int
    reset_count: int


class VendorPrbSchema(BaseModel):
    vendor: str
    cell_count: int
    valid_count: int
    null_count: int
    min_pct: float | None
    max_pct: float | None
    mean_pct: float | None


class VendorPrbResponse(BaseModel):
    global_mean_prb_pct: float
    global_mean_prb_exact: float
    valid_count: int
    null_count: int
    vendors: list[VendorPrbSchema]


class TopSiteSchema(BaseModel):
    site_id: str
    cluster: str | None = None
    total_bytes: int
    total_gb: float
    reading_count: int
    reset_count: int


class CellTopologySchema(BaseModel):
    cell_id: str
    site_id: str
    cluster: str
    vendor: str
    band_mhz: int
    status: str
    decommissioned_at: str | None
    topo_x: float
    topo_y: float


class ClusterBoxSchema(BaseModel):
    cluster: str
    x0: float
    x1: float
    y0: float
    y1: float
    label_x: float
    label_y: float


class TopologyMetadataResponse(BaseModel):
    total_cells: int
    total_sites: int
    clusters: list[str]
    vendors: list[str]
    sites: list[str]
    timestamps: list[str]
    default_timestamp_utc: str | None
    cluster_boxes: list[ClusterBoxSchema]
    cells: list[CellTopologySchema]


class CellSnapshotSchema(BaseModel):
    cell_id: str
    site_id: str
    cluster: str
    vendor: str
    band_mhz: int
    decommissioned_at: str | None
    topo_x: float
    topo_y: float
    ts_utc: str
    state: str
    avail_sec: int | None
    prb_util_pct: float | None
    traffic_bytes: int | None
    traffic_mb: float | None
    rrc_conn: int | None
    call_attempts: int | None
    drop_calls: int | None


class TopologySnapshotResponse(BaseModel):
    ts_utc: str
    ts_display_utc_ist: str
    total_matching: int
    state_counts: dict[str, int]
    cells: list[CellSnapshotSchema]


class TimeWindowSchema(BaseModel):
    start_utc: str
    end_utc: str


class CellTimePointSchema(BaseModel):
    ts_utc: str
    delta_bytes: int
    traffic_mb: float
    avail_sec: int
    prb_util_pct: float | None
    rrc_conn: int
    call_attempts: int
    drop_calls: int
    is_sleeping: bool


class CellHistoryResponse(BaseModel):
    cell: CellTopologySchema
    sleeping_windows: list[TimeWindowSchema]
    total_points: int
    points: list[CellTimePointSchema]


class CellIncidentSchema(BaseModel):
    cell_id: str
    site_id: str
    cluster: str
    start_utc: str
    end_utc: str
    interval_count: int
    duration_minutes: int


class SiteIncidentSchema(BaseModel):
    incident_id: str
    site_id: str
    cluster: str
    start_utc: str
    end_utc: str
    duration_minutes: int
    affected_cell_ids: list[str]
    affected_cell_count: int
    classification: str
    maintenance_ticket: str | None
    constituent_incidents: list[CellIncidentSchema]


class IncidentsResponse(BaseModel):
    total_site_incidents: int
    planned_count: int
    unplanned_count: int
    cell_incidents_count: int
    filtered_count: int
    incidents: list[SiteIncidentSchema]


class MaintenanceWindowSchema(BaseModel):
    ticket: str
    site_id: str
    activity: str
    start_utc: str
    end_utc: str


class MaintenanceResponse(BaseModel):
    count: int
    windows: list[MaintenanceWindowSchema]


class SleepingCellCandidateSchema(BaseModel):
    cell_id: str
    site_id: str
    cluster: str
    vendor: str
    start_utc: str
    end_utc: str
    duration_minutes: int
    interval_count: int
    baseline_matched_intervals: int
    baseline_bytes: int
    baseline_gb: float
    actual_bytes: int
    actual_gb: float
    availability_pct: float
    baseline_rrc_conn: int
    actual_rrc_conn: int
    baseline_call_attempts: int
    actual_call_attempts: int
    baseline_avg_prb: float | None
    actual_avg_prb: float | None
    confidence: str
    detection_rationale: str


class SleepingCellsResponse(BaseModel):
    high_confidence_count: int
    borderline_count: int
    total_qualifying_windows: int
    sleeping_cell_ids: list[str]
    sleeping_cell_ids_csv: str
    high_confidence: list[SleepingCellCandidateSchema]
    borderline: list[SleepingCellCandidateSchema]
    all_qualifying_runs: list[SleepingCellCandidateSchema]


class SleepingComparisonPointSchema(BaseModel):
    time_of_day: str
    ts_day2: str
    d1_traffic_mb: float | None
    d2_traffic_mb: float | None
    d1_avail_sec: int | None
    d2_avail_sec: int | None
    d1_rrc_conn: int | None
    d2_rrc_conn: int | None
    d1_prb_pct: float | None
    d2_prb_pct: float | None
    in_sleeping_window: bool


class SleepingCellDetailResponse(BaseModel):
    suspect: SleepingCellCandidateSchema
    qualifying_windows: list[TimeWindowSchema]
    total_points: int
    comparison_points: list[SleepingComparisonPointSchema]


class IngestRunSchema(BaseModel):
    run_id: int
    started_at_utc: str
    finished_at_utc: str
    workers: int
    batch_size: int
    raw_rows: int
    clean_rows: int
    duplicate_rows: int
    elapsed_sec: float
    rows_per_sec: float


class PipelineHealthResponse(BaseModel):
    raw_rows: int | None
    clean_rows: int
    duplicate_rows: int | None
    counter_resets: int
    valid_prb_rows: int
    null_prb_rows: int
    expected_active_readings: int
    observed_active_readings: int
    missing_active_readings: int
    latest_run_workers: int | None
    latest_run_elapsed_sec: float | None
    latest_run_rows_per_sec: float | None
    vendor_prb_scales: dict[str, float] = Field(default_factory=dict)
    ingest_history: list[IngestRunSchema]

