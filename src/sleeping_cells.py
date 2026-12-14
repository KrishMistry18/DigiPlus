"""Day-1 vs Day-2 sleeping-cell detection (A5)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from src.config import SleepingCellConfig
from src.traffic import ReadingTraffic, iter_reading_traffic


@dataclass(frozen=True, slots=True)
class SleepingCellCandidate:
    """Evidence record for a suspected sleeping cell window."""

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
    confidence: str  # "high" or "borderline"
    detection_rationale: str


@dataclass(frozen=True, slots=True)
class SleepingCellReport:
    """Grouped sleeping-cell detection report separating high-confidence vs borderline."""

    high_confidence: list[SleepingCellCandidate]
    borderline: list[SleepingCellCandidate]
    all_qualifying_runs: list[SleepingCellCandidate]
    sleeping_cell_ids_csv: str


def _parse_utc(ts_str: str) -> datetime:
    raw = ts_str.strip()
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    return datetime.fromisoformat(normalized).astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _evaluate_run(
    run: list[ReadingTraffic],
    d1_map: dict[str, ReadingTraffic],
    *,
    day_shift: timedelta,
    step: timedelta,
    interval_seconds: int,
    bytes_per_gb: int,
    sc_cfg: SleepingCellConfig,
) -> SleepingCellCandidate | None:
    if len(run) < sc_cfg.borderline_min_consecutive_intervals:
        return None

    first = run[0]
    start_dt = _parse_utc(first.ts)
    end_dt = _parse_utc(run[-1].ts) + step
    interval_count = len(run)
    duration_minutes = int((end_dt - start_dt).total_seconds() // 60)

    baseline_matched = 0
    baseline_bytes = 0
    baseline_rrc = 0
    baseline_calls = 0
    baseline_prbs: list[float] = []

    actual_bytes = 0
    actual_rrc = 0
    actual_calls = 0
    actual_prbs: list[float] = []
    actual_avail_sum = 0

    for obs in run:
        actual_bytes += obs.delta_bytes
        actual_rrc += obs.rrc_conn
        actual_calls += obs.call_attempts
        actual_avail_sum += obs.avail_sec
        if obs.prb_util_pct is not None:
            actual_prbs.append(obs.prb_util_pct)

        ts1 = _format_utc(_parse_utc(obs.ts) - day_shift)
        base_obs = d1_map.get(ts1)
        if base_obs is not None:
            baseline_matched += 1
            baseline_bytes += base_obs.delta_bytes
            baseline_rrc += base_obs.rrc_conn
            baseline_calls += base_obs.call_attempts
            if base_obs.prb_util_pct is not None:
                baseline_prbs.append(base_obs.prb_util_pct)

    if baseline_matched < max(1, interval_count // 2):
        return None

    availability_pct = 100.0 * actual_avail_sum / (interval_count * interval_seconds)
    baseline_avg_prb = (
        sum(baseline_prbs) / len(baseline_prbs) if baseline_prbs else None
    )
    actual_avg_prb = sum(actual_prbs) / len(actual_prbs) if actual_prbs else None

    is_high = (
        interval_count >= sc_cfg.min_consecutive_intervals
        and baseline_bytes >= sc_cfg.min_baseline_bytes
        and baseline_rrc >= sc_cfg.min_baseline_rrc_conn
        and baseline_calls >= sc_cfg.min_baseline_call_attempts
        and baseline_avg_prb is not None
        and baseline_avg_prb >= sc_cfg.min_baseline_avg_prb
    )

    is_borderline = (
        not is_high
        and interval_count >= sc_cfg.borderline_min_consecutive_intervals
        and baseline_bytes >= sc_cfg.borderline_min_baseline_bytes
        and baseline_rrc >= sc_cfg.borderline_min_baseline_rrc_conn
    )

    if not is_high and not is_borderline:
        return None

    confidence = "high" if is_high else "borderline"
    b_prb_str = f"{baseline_avg_prb:.2f}%" if baseline_avg_prb is not None else "N/A"
    a_prb_str = f"{actual_avg_prb:.2f}%" if actual_avg_prb is not None else "N/A"

    rationale = (
        f"Sustained {duration_minutes}m ({interval_count}x5m) zero-traffic window at "
        f"{availability_pct:.1f}% availability (RRC={actual_rrc}, calls={actual_calls}, "
        f"PRB={a_prb_str}) vs Day-1 baseline of {baseline_bytes / bytes_per_gb:.2f} GB "
        f"(RRC={baseline_rrc}, calls={baseline_calls}, PRB={b_prb_str})."
    )

    return SleepingCellCandidate(
        cell_id=first.cell_id,
        site_id=first.site_id,
        cluster=first.cluster,
        vendor=first.vendor,
        start_utc=_format_utc(start_dt),
        end_utc=_format_utc(end_dt),
        duration_minutes=duration_minutes,
        interval_count=interval_count,
        baseline_matched_intervals=baseline_matched,
        baseline_bytes=baseline_bytes,
        baseline_gb=baseline_bytes / bytes_per_gb,
        actual_bytes=actual_bytes,
        actual_gb=actual_bytes / bytes_per_gb,
        availability_pct=availability_pct,
        baseline_rrc_conn=baseline_rrc,
        actual_rrc_conn=actual_rrc,
        baseline_call_attempts=baseline_calls,
        actual_call_attempts=actual_calls,
        baseline_avg_prb=baseline_avg_prb,
        actual_avg_prb=actual_avg_prb,
        confidence=confidence,
        detection_rationale=rationale,
    )


def _consolidate_cell_runs(
    runs: list[SleepingCellCandidate],
) -> SleepingCellCandidate:
    """Pick primary run for a cell and summarize any companion runs in rationale."""
    ranked = sorted(
        runs,
        key=lambda r: (r.baseline_bytes, r.interval_count, r.start_utc),
        reverse=True,
    )
    primary = ranked[0]
    if len(ranked) == 1:
        return primary

    extra_min = sum(r.duration_minutes for r in ranked[1:])
    extra_gb = sum(r.baseline_gb for r in ranked[1:])
    extra_note = (
        f" Additional qualifying run(s): {len(ranked) - 1} totaling {extra_min}m "
        f"(Day-1 baseline {extra_gb:.2f} GB)."
    )
    return SleepingCellCandidate(
        cell_id=primary.cell_id,
        site_id=primary.site_id,
        cluster=primary.cluster,
        vendor=primary.vendor,
        start_utc=primary.start_utc,
        end_utc=primary.end_utc,
        duration_minutes=primary.duration_minutes,
        interval_count=primary.interval_count,
        baseline_matched_intervals=primary.baseline_matched_intervals,
        baseline_bytes=primary.baseline_bytes,
        baseline_gb=primary.baseline_gb,
        actual_bytes=primary.actual_bytes,
        actual_gb=primary.actual_gb,
        availability_pct=primary.availability_pct,
        baseline_rrc_conn=primary.baseline_rrc_conn,
        actual_rrc_conn=primary.actual_rrc_conn,
        baseline_call_attempts=primary.baseline_call_attempts,
        actual_call_attempts=primary.actual_call_attempts,
        baseline_avg_prb=primary.baseline_avg_prb,
        actual_avg_prb=primary.actual_avg_prb,
        confidence=primary.confidence,
        detection_rationale=primary.detection_rationale + extra_note,
    )


def detect_sleeping_cells(
    conn: sqlite3.Connection,
    *,
    sc_cfg: SleepingCellConfig | None = None,
    interval_seconds: int = 300,
    bytes_per_gb: int = 1_000_000_000,
) -> SleepingCellReport:
    """Detect sleeping cells by streaming per-cell traffic and comparing Day 2 vs Day 1."""
    cfg = sc_cfg or SleepingCellConfig()
    d1 = date.fromisoformat(cfg.day1_date)
    d2 = date.fromisoformat(cfg.day2_date)
    day_shift = timedelta(days=(d2 - d1).days)
    step = timedelta(seconds=interval_seconds)

    qualifying_runs: list[SleepingCellCandidate] = []

    def _process_cell(
        d1_map: dict[str, ReadingTraffic],
        d2_obs: list[ReadingTraffic],
    ) -> None:
        if not d2_obs or not d1_map:
            return
        cur_run: list[ReadingTraffic] = []
        last_dt: datetime | None = None

        def _flush() -> None:
            nonlocal cur_run, last_dt
            if cur_run:
                cand = _evaluate_run(
                    cur_run,
                    d1_map,
                    day_shift=day_shift,
                    step=step,
                    interval_seconds=interval_seconds,
                    bytes_per_gb=bytes_per_gb,
                    sc_cfg=cfg,
                )
                if cand is not None:
                    qualifying_runs.append(cand)
                cur_run = []
                last_dt = None

        for obs in d2_obs:
            # Exclude expected decommissioned periods.
            if obs.decommissioned_at is not None and obs.ts >= obs.decommissioned_at:
                _flush()
                continue

            obs_dt = _parse_utc(obs.ts)
            is_sleeping_interval = (
                obs.delta_bytes == 0 and obs.avail_sec == interval_seconds
            )
            if not is_sleeping_interval:
                _flush()
                continue

            if not cur_run:
                cur_run = [obs]
                last_dt = obs_dt
            elif last_dt is not None and (obs_dt - last_dt) == step:
                cur_run.append(obs)
                last_dt = obs_dt
            else:
                _flush()
                cur_run = [obs]
                last_dt = obs_dt

        _flush()

    cur_cell: str | None = None
    d1_map: dict[str, ReadingTraffic] = {}
    d2_obs: list[ReadingTraffic] = []

    for obs in iter_reading_traffic(conn):
        if obs.cell_id != cur_cell:
            if cur_cell is not None:
                _process_cell(d1_map, d2_obs)
            cur_cell = obs.cell_id
            d1_map = {}
            d2_obs = []

        if obs.ts.startswith(cfg.day1_date):
            d1_map[obs.ts] = obs
        elif obs.ts.startswith(cfg.day2_date):
            d2_obs.append(obs)

    if cur_cell is not None:
        _process_cell(d1_map, d2_obs)

    high_by_cell: dict[str, list[SleepingCellCandidate]] = defaultdict(list)
    border_by_cell: dict[str, list[SleepingCellCandidate]] = defaultdict(list)
    for run in qualifying_runs:
        if run.confidence == "high":
            high_by_cell[run.cell_id].append(run)
        else:
            border_by_cell[run.cell_id].append(run)

    high_confidence = [
        _consolidate_cell_runs(high_by_cell[cid]) for cid in sorted(high_by_cell)
    ]
    borderline = [
        _consolidate_cell_runs(border_by_cell[cid])
        for cid in sorted(border_by_cell)
        if cid not in high_by_cell
    ]

    sleeping_ids = ",".join(c.cell_id for c in high_confidence)
    return SleepingCellReport(
        high_confidence=high_confidence,
        borderline=borderline,
        all_qualifying_runs=qualifying_runs,
        sleeping_cell_ids_csv=sleeping_ids,
    )
