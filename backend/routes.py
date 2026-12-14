"""FastAPI REST routes delegating to Night Shift Handover analytics services."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from backend.schemas import (
    CellHistoryResponse,
    CellIncidentSchema,
    CellSnapshotSchema,
    CellTimePointSchema,
    CellTopologySchema,
    ClusterBoxSchema,
    DailyTrafficPoint,
    HealthResponse,
    HourlyTrafficPoint,
    IncidentsResponse,
    IngestRunSchema,
    MaintenanceResponse,
    MaintenanceWindowSchema,
    OverviewResponse,
    PipelineHealthResponse,
    SiteIncidentSchema,
    SleepingCellCandidateSchema,
    SleepingCellDetailResponse,
    SleepingCellsResponse,
    SleepingComparisonPointSchema,
    TimeWindowSchema,
    TopSiteSchema,
    TopologyMetadataResponse,
    TopologySnapshotResponse,
    VendorPrbResponse,
    VendorPrbSchema,
)
from backend.services import NocBackendService
from src.dashboard_data import (
    CELL_STATE_ORDER,
    filter_incidents,
    filter_topology_snapshot,
    format_utc_and_ist,
    summarize_states,
)
from src.ingest import parse_utc_timestamp

router = APIRouter(prefix="/api", tags=["Night Shift Handover NOC"])


def _get_service(request: Request) -> NocBackendService:
    return request.app.state.service


def _validate_utc_ts(raw: str, param_name: str) -> str:
    try:
        return parse_utc_timestamp(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid UTC timestamp for '{param_name}': {exc}",
        ) from exc


def _expand_csv_params(values: list[str] | None) -> list[str] | None:
    if not values:
        return None
    expanded: list[str] = []
    for item in values:
        for part in item.split(","):
            cleaned = part.strip()
            if cleaned:
                expanded.append(cleaned)
    return expanded or None


def _to_sleeping_schema(c) -> SleepingCellCandidateSchema:
    return SleepingCellCandidateSchema(
        cell_id=c.cell_id,
        site_id=c.site_id,
        cluster=c.cluster,
        vendor=c.vendor,
        start_utc=c.start_utc,
        end_utc=c.end_utc,
        duration_minutes=c.duration_minutes,
        interval_count=c.interval_count,
        baseline_matched_intervals=c.baseline_matched_intervals,
        baseline_bytes=c.baseline_bytes,
        baseline_gb=c.baseline_gb,
        actual_bytes=c.actual_bytes,
        actual_gb=c.actual_gb,
        availability_pct=c.availability_pct,
        baseline_rrc_conn=c.baseline_rrc_conn,
        actual_rrc_conn=c.actual_rrc_conn,
        baseline_call_attempts=c.baseline_call_attempts,
        actual_call_attempts=c.actual_call_attempts,
        baseline_avg_prb=c.baseline_avg_prb,
        actual_avg_prb=c.actual_avg_prb,
        confidence=c.confidence,
        detection_rationale=c.detection_rationale,
    )


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request) -> HealthResponse:
    """Check API health and SQLite database readiness."""
    svc = _get_service(request)
    return HealthResponse(**svc.get_health())


@router.get("/overview", response_model=OverviewResponse)
def get_overview(request: Request) -> OverviewResponse:
    """Return global 48-hour KPI summary metrics (A1-A5)."""
    bundle = _get_service(request).get_bundle()
    s = bundle.summary
    sites = {c.site_id for c in bundle.cells}
    sc_ids = [c.cell_id for c in s.sleeping_cells.high_confidence]

    return OverviewResponse(
        registered_cells=len(bundle.cells),
        total_sites=len(sites),
        clean_readings=s.clean_readings_count,
        total_traffic_bytes=s.traffic.total_bytes,
        total_traffic_gb=s.traffic.total_gb_rounded,
        total_traffic_tb=round(s.traffic.total_bytes / 1_000_000_000_000, 4),
        counter_resets=s.traffic.reset_count,
        mean_prb_pct=s.prb.mean_prb_rounded,
        mean_prb_exact=s.prb.mean_prb_pct,
        valid_prb_readings=s.prb.valid_count,
        null_prb_readings=s.prb.null_count,
        total_site_incidents=s.incidents.total_site_incidents,
        planned_incidents=s.incidents.planned_count,
        unplanned_incidents=s.incidents.unplanned_count,
        cell_incidents=s.incidents.total_cell_incidents,
        sleeping_cell_suspects=len(s.sleeping_cells.high_confidence),
        borderline_sleeping_candidates=len(s.sleeping_cells.borderline),
        sleeping_cell_ids=sc_ids,
        sleeping_cell_ids_csv=s.sleeping_cells.sleeping_cell_ids_csv,
        coverage_start_utc=bundle.timestamps[0] if bundle.timestamps else None,
        coverage_end_utc=bundle.timestamps[-1] if bundle.timestamps else None,
        interval_count=len(bundle.timestamps),
    )


@router.get("/traffic/hourly", response_model=list[HourlyTrafficPoint])
def get_hourly_traffic(
    request: Request,
    start_utc: str | None = Query(default=None),
    end_utc: str | None = Query(default=None),
) -> list[HourlyTrafficPoint]:
    """Return aggregated hourly network traffic and mean PRB across 48 hours."""
    start_norm = _validate_utc_ts(start_utc, "start_utc") if start_utc else None
    end_norm = _validate_utc_ts(end_utc, "end_utc") if end_utc else None
    if start_norm and end_norm and start_norm > end_norm:
        raise HTTPException(status_code=400, detail="start_utc must be <= end_utc")

    bundle = _get_service(request).get_bundle()
    prb_by_hr = {p.hour_utc: p.mean_prb_pct for p in bundle.hourly_prb}

    out: list[HourlyTrafficPoint] = []
    for r in bundle.hourly_traffic:
        if start_norm and r.key < start_norm:
            continue
        if end_norm and r.key > end_norm:
            continue
        out.append(
            HourlyTrafficPoint(
                hour_utc=r.key,
                total_bytes=r.total_bytes,
                total_gb=round(r.total_gb, 4),
                reading_count=r.reading_count,
                reset_count=r.reset_count,
                mean_prb_pct=prb_by_hr.get(r.key),
            )
        )
    return out


@router.get("/traffic/daily", response_model=list[DailyTrafficPoint])
def get_daily_traffic(request: Request) -> list[DailyTrafficPoint]:
    """Return Day-1 vs Day-2 aggregated network traffic."""
    bundle = _get_service(request).get_bundle()
    return [
        DailyTrafficPoint(
            day_utc=r.key,
            total_bytes=r.total_bytes,
            total_gb=round(r.total_gb, 4),
            reading_count=r.reading_count,
            reset_count=r.reset_count,
        )
        for r in bundle.daily_traffic
    ]


@router.get("/prb/vendors", response_model=VendorPrbResponse)
def get_vendor_prb(request: Request) -> VendorPrbResponse:
    """Return normalized PRB summary per vendor and global unweighted mean."""
    bundle = _get_service(request).get_bundle()
    prb = bundle.summary.prb
    return VendorPrbResponse(
        global_mean_prb_pct=prb.mean_prb_rounded,
        global_mean_prb_exact=prb.mean_prb_pct,
        valid_count=prb.valid_count,
        null_count=prb.null_count,
        vendors=[
            VendorPrbSchema(
                vendor=v.vendor,
                cell_count=v.cell_count,
                valid_count=v.valid_count,
                null_count=v.null_count,
                min_pct=v.min_pct,
                max_pct=v.max_pct,
                mean_pct=round(v.mean_pct, 4) if v.mean_pct is not None else None,
            )
            for v in prb.vendor_summaries
        ],
    )


@router.get("/sites/top", response_model=list[TopSiteSchema])
def get_top_sites(
    request: Request,
    limit: int = Query(default=15, ge=1, le=500),
    cluster: list[str] | None = Query(default=None),
    vendor: list[str] | None = Query(default=None),
) -> list[TopSiteSchema]:
    """Return top traffic-carrying sites with optional cluster/vendor filters."""
    bundle = _get_service(request).get_bundle()
    cl_filter = set(_expand_csv_params(cluster) or ())
    v_filter = set(_expand_csv_params(vendor) or ())

    out: list[TopSiteSchema] = []
    for r in bundle.site_traffic:
        site_cl = bundle.site_to_cluster.get(r.key)
        site_vs = bundle.site_to_vendors.get(r.key, set())
        if cl_filter and site_cl not in cl_filter:
            continue
        if v_filter and not (site_vs & v_filter):
            continue
        out.append(
            TopSiteSchema(
                site_id=r.key,
                cluster=site_cl,
                total_bytes=r.total_bytes,
                total_gb=round(r.total_gb, 4),
                reading_count=r.reading_count,
                reset_count=r.reset_count,
            )
        )
        if len(out) >= limit:
            break
    return out


@router.get("/topology", response_model=TopologyMetadataResponse)
def get_topology_metadata(request: Request) -> TopologyMetadataResponse:
    """Return logical cluster/site/cell topology metadata and 5-minute feed timestamps."""
    bundle = _get_service(request).get_bundle()
    clusters = sorted({c.cluster for c in bundle.cells})
    vendors = sorted({c.vendor for c in bundle.cells})
    sites = sorted({c.site_id for c in bundle.cells})

    return TopologyMetadataResponse(
        total_cells=len(bundle.cells),
        total_sites=len(sites),
        clusters=clusters,
        vendors=vendors,
        sites=sites,
        timestamps=bundle.timestamps,
        default_timestamp_utc=bundle.default_ts,
        cluster_boxes=[
            ClusterBoxSchema(
                cluster=b.cluster,
                x0=b.x0,
                x1=b.x1,
                y0=b.y0,
                y1=b.y1,
                label_x=b.label_x,
                label_y=b.label_y,
            )
            for b in bundle.cluster_boxes
        ],
        cells=[
            CellTopologySchema(
                cell_id=c.cell_id,
                site_id=c.site_id,
                cluster=c.cluster,
                vendor=c.vendor,
                band_mhz=c.band_mhz,
                status=c.status,
                decommissioned_at=c.decommissioned_at,
                topo_x=c.topo_x,
                topo_y=c.topo_y,
            )
            for c in bundle.cells
        ],
    )


@router.get("/topology/snapshot", response_model=TopologySnapshotResponse)
def get_topology_snapshot_endpoint(
    request: Request,
    ts: str | None = Query(default=None),
    cluster: list[str] | None = Query(default=None),
    vendor: list[str] | None = Query(default=None),
    site: list[str] | None = Query(default=None),
    state: list[str] | None = Query(default=None),
) -> TopologySnapshotResponse:
    """Return point-in-time state and KPIs for registered cells at a UTC timestamp."""
    svc = _get_service(request)
    bundle = svc.get_bundle()

    if ts is not None:
        ts_utc = _validate_utc_ts(ts, "ts")
        if bundle.timestamps and (
            ts_utc < bundle.timestamps[0] or ts_utc > bundle.timestamps[-1]
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Timestamp '{ts_utc}' outside ingested coverage "
                    f"[{bundle.timestamps[0]}, {bundle.timestamps[-1]}]"
                ),
            )
        if bundle.timestamps and ts_utc not in set(bundle.timestamps):
            raise HTTPException(
                status_code=400,
                detail=f"Timestamp '{ts_utc}' is not an aligned 5-minute interval in the feed",
            )
    else:
        if not bundle.default_ts:
            raise HTTPException(status_code=404, detail="No KPI intervals found in database")
        ts_utc = bundle.default_ts

    states_list = _expand_csv_params(state)
    if states_list:
        valid_states = set(CELL_STATE_ORDER)
        invalid = [s for s in states_list if s not in valid_states]
        if invalid:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid state filter(s): {invalid}. Allowed: {list(CELL_STATE_ORDER)}",
            )

    raw_snapshot = svc.fetch_topology_snapshot(ts_utc)
    filtered = filter_topology_snapshot(
        raw_snapshot,
        clusters=_expand_csv_params(cluster),
        vendors=_expand_csv_params(vendor),
        sites=_expand_csv_params(site),
        states=states_list,
    )
    counts = summarize_states(filtered)

    return TopologySnapshotResponse(
        ts_utc=ts_utc,
        ts_display_utc_ist=format_utc_and_ist(ts_utc),
        total_matching=len(filtered),
        state_counts=counts,
        cells=[
            CellSnapshotSchema(
                cell_id=r.cell_id,
                site_id=r.site_id,
                cluster=r.cluster,
                vendor=r.vendor,
                band_mhz=r.band_mhz,
                decommissioned_at=r.decommissioned_at,
                topo_x=r.topo_x,
                topo_y=r.topo_y,
                ts_utc=r.ts_utc,
                state=r.state,
                avail_sec=r.avail_sec,
                prb_util_pct=r.prb_util_pct,
                traffic_bytes=r.traffic_bytes,
                traffic_mb=r.traffic_mb,
                rrc_conn=r.rrc_conn,
                call_attempts=r.call_attempts,
                drop_calls=r.drop_calls,
            )
            for r in filtered
        ],
    )


@router.get("/cells/{cell_id}/history", response_model=CellHistoryResponse)
def get_cell_history(
    request: Request,
    cell_id: str,
    start_utc: str | None = Query(default=None),
    end_utc: str | None = Query(default=None),
) -> CellHistoryResponse:
    """Return 48-hour time series for a single registered cell."""
    start_norm = _validate_utc_ts(start_utc, "start_utc") if start_utc else None
    end_norm = _validate_utc_ts(end_utc, "end_utc") if end_utc else None
    if start_norm and end_norm and start_norm > end_norm:
        raise HTTPException(status_code=400, detail="start_utc must be <= end_utc")

    svc = _get_service(request)
    bundle = svc.get_bundle()
    cell = bundle.cells_by_id.get(cell_id)
    if cell is None:
        raise HTTPException(status_code=404, detail=f"Unknown cell_id: '{cell_id}'")

    series = svc.fetch_cell_history(cell_id)
    if start_norm or end_norm:
        series = [
            p
            for p in series
            if (start_norm is None or p.ts_utc >= start_norm)
            and (end_norm is None or p.ts_utc <= end_norm)
        ]

    windows = [
        TimeWindowSchema(start_utc=w[0], end_utc=w[1])
        for w in bundle.sleeping_windows.get(cell_id, ())
    ]
    return CellHistoryResponse(
        cell=CellTopologySchema(
            cell_id=cell.cell_id,
            site_id=cell.site_id,
            cluster=cell.cluster,
            vendor=cell.vendor,
            band_mhz=cell.band_mhz,
            status=cell.status,
            decommissioned_at=cell.decommissioned_at,
            topo_x=cell.topo_x,
            topo_y=cell.topo_y,
        ),
        sleeping_windows=windows,
        total_points=len(series),
        points=[
            CellTimePointSchema(
                ts_utc=p.ts_utc,
                delta_bytes=p.delta_bytes,
                traffic_mb=p.traffic_mb,
                avail_sec=p.avail_sec,
                prb_util_pct=p.prb_util_pct,
                rrc_conn=p.rrc_conn,
                call_attempts=p.call_attempts,
                drop_calls=p.drop_calls,
                is_sleeping=p.is_sleeping,
            )
            for p in series
        ],
    )


@router.get("/incidents", response_model=IncidentsResponse)
def get_incidents(
    request: Request,
    classification: list[str] | None = Query(default=None),
    cluster: list[str] | None = Query(default=None),
    site: list[str] | None = Query(default=None),
    start_utc: str | None = Query(default=None),
    end_utc: str | None = Query(default=None),
    min_duration: int = Query(default=0, ge=0),
    max_duration: int | None = Query(default=None, ge=0),
) -> IncidentsResponse:
    """Return merged site-level incidents with classification, site, cluster, time, and duration filters."""
    cls_list = _expand_csv_params(classification)
    if cls_list:
        allowed = {"planned", "unplanned"}
        bad = [c for c in cls_list if c.lower() not in allowed]
        if bad:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid classification(s): {bad}. Allowed: ['planned', 'unplanned']",
            )

    start_norm = _validate_utc_ts(start_utc, "start_utc") if start_utc else None
    end_norm = _validate_utc_ts(end_utc, "end_utc") if end_utc else None
    if start_norm and end_norm and start_norm > end_norm:
        raise HTTPException(status_code=400, detail="start_utc must be <= end_utc")
    if max_duration is not None and min_duration > max_duration:
        raise HTTPException(
            status_code=400, detail="min_duration must be <= max_duration"
        )

    bundle = _get_service(request).get_bundle()
    report = bundle.summary.incidents
    filtered = filter_incidents(
        report.site_incidents,
        classifications=cls_list,
        clusters=_expand_csv_params(cluster),
        sites=_expand_csv_params(site),
        start_utc_min=start_norm,
        end_utc_max=end_norm,
        min_duration_min=min_duration,
        max_duration_min=max_duration,
    )

    return IncidentsResponse(
        total_site_incidents=report.total_site_incidents,
        planned_count=report.planned_count,
        unplanned_count=report.unplanned_count,
        cell_incidents_count=report.total_cell_incidents,
        filtered_count=len(filtered),
        incidents=[
            SiteIncidentSchema(
                incident_id=i.incident_id,
                site_id=i.site_id,
                cluster=i.cluster,
                start_utc=i.start_utc,
                end_utc=i.end_utc,
                duration_minutes=i.duration_minutes,
                affected_cell_ids=list(i.affected_cell_ids),
                affected_cell_count=i.affected_cell_count,
                classification=i.classification,
                maintenance_ticket=i.maintenance_ticket,
                constituent_incidents=[
                    CellIncidentSchema(
                        cell_id=c.cell_id,
                        site_id=c.site_id,
                        cluster=c.cluster,
                        start_utc=c.start_utc,
                        end_utc=c.end_utc,
                        interval_count=c.interval_count,
                        duration_minutes=c.duration_minutes,
                    )
                    for c in i.constituent_incidents
                ],
            )
            for i in filtered
        ],
    )


@router.get("/maintenance", response_model=MaintenanceResponse)
def get_maintenance_windows(
    request: Request,
    site_id: str | None = Query(default=None),
) -> MaintenanceResponse:
    """Return UTC-normalized approved maintenance windows."""
    bundle = _get_service(request).get_bundle()
    windows = sorted(
        bundle.maint_windows.values(),
        key=lambda m: (m.start_utc, m.site_id, m.ticket),
    )
    if site_id:
        windows = [m for m in windows if m.site_id == site_id]
    return MaintenanceResponse(
        count=len(windows),
        windows=[
            MaintenanceWindowSchema(
                ticket=m.ticket,
                site_id=m.site_id,
                activity=m.activity,
                start_utc=m.start_utc,
                end_utc=m.end_utc,
            )
            for m in windows
        ],
    )


@router.get("/sleeping-cells", response_model=SleepingCellsResponse)
def get_sleeping_cells(
    request: Request,
    confidence: str | None = Query(default=None),
) -> SleepingCellsResponse:
    """Return sleeping-cell suspects, borderline candidates, and all qualifying windows."""
    if confidence is not None and confidence.lower() not in {"high", "borderline"}:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid confidence '{confidence}'. Allowed: ['high', 'borderline']",
        )

    bundle = _get_service(request).get_bundle()
    sc = bundle.summary.sleeping_cells
    conf_norm = confidence.lower() if confidence else None

    high = (
        [_to_sleeping_schema(c) for c in sc.high_confidence]
        if conf_norm in (None, "high")
        else []
    )
    border = (
        [_to_sleeping_schema(c) for c in sc.borderline]
        if conf_norm in (None, "borderline")
        else []
    )
    all_runs = [
        _to_sleeping_schema(r)
        for r in sc.all_qualifying_runs
        if conf_norm is None or r.confidence == conf_norm
    ]

    return SleepingCellsResponse(
        high_confidence_count=len(sc.high_confidence),
        borderline_count=len(sc.borderline),
        total_qualifying_windows=len(sc.all_qualifying_runs),
        sleeping_cell_ids=[c.cell_id for c in sc.high_confidence],
        sleeping_cell_ids_csv=sc.sleeping_cell_ids_csv,
        high_confidence=high,
        borderline=border,
        all_qualifying_runs=all_runs,
    )


@router.get("/sleeping-cells/{cell_id}", response_model=SleepingCellDetailResponse)
def get_sleeping_cell_detail(
    request: Request,
    cell_id: str,
) -> SleepingCellDetailResponse:
    """Return aligned Day-1 vs Day-2 evidence for a detected sleeping-cell suspect."""
    svc = _get_service(request)
    bundle = svc.get_bundle()

    if cell_id not in bundle.cells_by_id:
        raise HTTPException(status_code=404, detail=f"Unknown cell_id: '{cell_id}'")

    sc = bundle.summary.sleeping_cells
    suspect = next(
        (c for c in sc.high_confidence + sc.borderline if c.cell_id == cell_id),
        None,
    )
    if suspect is None:
        raise HTTPException(
            status_code=404,
            detail=f"Cell '{cell_id}' is not classified as a sleeping-cell suspect",
        )

    qualifying = [
        TimeWindowSchema(start_utc=r.start_utc, end_utc=r.end_utc)
        for r in sc.all_qualifying_runs
        if r.cell_id == cell_id
    ]
    comp = svc.fetch_sleeping_comparison(cell_id)
    return SleepingCellDetailResponse(
        suspect=_to_sleeping_schema(suspect),
        qualifying_windows=qualifying,
        total_points=len(comp),
        comparison_points=[
            SleepingComparisonPointSchema(
                time_of_day=p.time_of_day,
                ts_day2=p.ts_day2,
                d1_traffic_mb=p.d1_traffic_mb,
                d2_traffic_mb=p.d2_traffic_mb,
                d1_avail_sec=p.d1_avail_sec,
                d2_avail_sec=p.d2_avail_sec,
                d1_rrc_conn=p.d1_rrc_conn,
                d2_rrc_conn=p.d2_rrc_conn,
                d1_prb_pct=p.d1_prb_pct,
                d2_prb_pct=p.d2_prb_pct,
                in_sleeping_window=p.in_sleeping_window,
            )
            for p in comp
        ],
    )


@router.get("/pipeline/health", response_model=PipelineHealthResponse)
def get_pipeline_health_endpoint(request: Request) -> PipelineHealthResponse:
    """Return ingestion telemetry, PRB scale config, and expected vs observed coverage."""
    svc = _get_service(request)
    bundle = svc.get_bundle()
    h = bundle.pipeline_health
    return PipelineHealthResponse(
        raw_rows=h.raw_rows,
        clean_rows=h.clean_rows,
        duplicate_rows=h.duplicate_rows,
        counter_resets=h.counter_resets,
        valid_prb_rows=h.valid_prb_rows,
        null_prb_rows=h.null_prb_rows,
        expected_active_readings=h.expected_active_readings,
        observed_active_readings=h.observed_active_readings,
        missing_active_readings=h.missing_active_readings,
        latest_run_workers=h.latest_run_workers,
        latest_run_elapsed_sec=h.latest_run_elapsed_sec,
        latest_run_rows_per_sec=h.latest_run_rows_per_sec,
        vendor_prb_scales=dict(svc.settings.app_config.vendor_prb_scale),
        ingest_history=[IngestRunSchema(**row) for row in h.ingest_history],
    )

