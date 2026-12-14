"""Centralized configuration and modular business rule constants."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path

IST_TIMEZONE = timezone(timedelta(hours=5, minutes=30), name="IST")

# Verified by streaming vendor profiling of data/kpi_5min.csv:
# The provided data dictionary swapped BRAVO and CHARLIE:
# - ALPHA reports percentages (0..99.5, mean ~42.01) -> scale 1.0
# - BRAVO reports percentages (0..99.5, mean ~42.21) -> scale 1.0
# - CHARLIE reports ratios (0..0.995, mean ~0.419) -> scale 100.0
DEFAULT_VENDOR_PRB_SCALE: dict[str, float] = {
    "ALPHA": 1.0,
    "BRAVO": 1.0,
    "CHARLIE": 100.0,
}


@dataclass(frozen=True, slots=True)
class SleepingCellConfig:
    """Configurable thresholds for Day-1 vs Day-2 sleeping-cell detection."""

    day1_date: str = "2026-12-07"
    day2_date: str = "2026-12-08"

    # High-confidence thresholds (sustained >= 60 min full-avail zero traffic
    # with meaningful Day-1 activity on matching UTC intervals).
    min_consecutive_intervals: int = 12
    min_baseline_bytes: int = 500_000_000
    min_baseline_rrc_conn: int = 50
    min_baseline_call_attempts: int = 50
    min_baseline_avg_prb: float = 15.0

    # Borderline thresholds (shorter or moderate-baseline candidates).
    borderline_min_consecutive_intervals: int = 6
    borderline_min_baseline_bytes: int = 100_000_000
    borderline_min_baseline_rrc_conn: int = 20


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Application paths, pipeline parameters, and modular business rule settings."""

    kpi_csv: Path = Path("data/kpi_5min.csv")
    cells_csv: Path = Path("data/cells.csv")
    maintenance_csv: Path = Path("data/maintenance.csv")
    db_path: Path = Path("night_shift.db")

    workers: int = 4
    batch_size: int = 10_000
    max_in_flight: int = 8

    # Business rule constants (kept modular for downstream phases and change requests)
    bytes_per_gb: int = 1_000_000_000
    interval_seconds: int = 300
    down_avail_sec_threshold: int = 0
    # Phase 9 Change Request: raised from 2 intervals (10m) to 3 consecutive intervals (15m).
    min_incident_consecutive_intervals: int = 3
    vendor_prb_scale: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_VENDOR_PRB_SCALE)
    )
    sleeping_cell: SleepingCellConfig = field(default_factory=SleepingCellConfig)


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structured logging to stderr."""
    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level)
        return

    handler = logging.StreamHandler(sys.stderr)
    formatter = logging.Formatter(
        fmt="%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    handler.setFormatter(formatter)
    root.addHandler(handler)
    root.setLevel(level)

