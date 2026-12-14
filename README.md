# Night Shift Handover

Mobile network operations console for processing 48 hours of 5-minute telecom KPI readings (`kpi_5min.csv`), cell metadata (`cells.csv`), and maintenance windows (`maintenance.csv`).

> **Phase 2 Status:** Streaming ingestion (`src/ingest.py`), traffic calculation (`src/traffic.py`), incident detection and merging (`src/incidents.py`), PRB aggregation and analytics CLI (`src/analytics.py`), and sleeping-cell detection (`src/sleeping_cells.py`) are implemented and verified. The Streamlit/Plotly console will be added in Phase 3.

## Setup (Windows PowerShell)

```powershell
# Optional: create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt
```

## Running Pipeline & Analytics

```powershell
# 1. Run streaming ingestion with 4 workers (or --reset for clean DB)
python -m src.ingest --workers 4 --reset

# 2. Benchmark 1 worker vs 4 workers
python -m src.ingest --benchmark

# 3. Run analytics against existing SQLite DB (no CSV re-ingestion)
python -m src.analytics

# 4. Run full test suite (explicitly use python -m pytest on Windows)
python -m pytest -v
```

## Implemented Business Rules

- **R1 (Deduplication):** Deduplicate by `(cell_id, ts)` via conditional SQLite `UPSERT`; highest `ingest_seq` wins deterministically regardless of arrival or worker completion order.
- **R2 (Late Arrivals):** Out-of-order rows up to 2 hours late reconcile deterministically in disk-backed SQLite.
- **R3 (Traffic):** `dl_bytes_total` deltas are computed chronologically per cell using SQLite `LAG()` in exact 64-bit integer bytes (`0` on first reading; `current` on counter reset `current < previous`; `current - previous` otherwise; bridges missing intervals and midnight without resetting). Converted to decimal GB (`1 GB = 1,000,000,000` bytes) only after integer aggregation.
- **R4-R6 (Outages & Incidents):** Down intervals require `avail_sec == 0`; missing or partial-availability intervals break runs; runs `< 2` intervals are discarded. Qualifying runs are half-open `[start, end)` intervals (`end = last_ts + 5m`), merged per site on strict overlap (`start < prev_end`, including transitive overlaps, never merging adjacent intervals or different sites), and classified as `planned` only when completely contained in a single UTC-normalized maintenance window for that site.
- **R7 (PRB Normalization & Mean):** Vendor-specific scaling (`ALPHA: 1.0`, `BRAVO: 1.0`, `CHARLIE: 100.0`) normalizes PRB to `0-100%`. Global mean averages all clean non-`NULL` readings directly (including `0.0`, excluding `NULL`).
- **Sleeping-Cell Detection:** Compares sustained full-availability (`avail_sec == 300`) zero-traffic runs on Day 2 (`2026-12-08`) against matching UTC intervals on Day 1 (`2026-12-07`), excluding decommissioned periods (`ts >= decommissioned_at`) and breaking runs on missing intervals. Configurable thresholds in `SleepingCellConfig` (`src/config.py`) require `>= 12` consecutive intervals (`60` min), `>= 500 MB` Day-1 baseline traffic, `>= 50` Day-1 RRC connections, `>= 50` Day-1 call attempts, and `>= 15.0%` Day-1 PRB (separating active sleeping cells from naturally idle overnight cells, which carry `<= 26 MB` and `<= 6` RRC connections in matching windows).

## Measured Ingestion Throughput (Phase 1)

Benchmarked on `data/kpi_5min.csv` (`278,561` raw rows, `273,094` clean rows, `5,467` duplicates, `batch_size=10000`, `max_in_flight=8`):

- **1 worker**: `7.135 s` (`39,044.0 rows/s`)
- **4 workers**: `8.790 s` (`31,689.5 rows/s`)

On Windows (`spawn` multiprocessing), 4 workers incur higher process startup and IPC serialization overhead than 1 worker for 278k rows while SQLite remains single-writer, so 1 worker is slightly faster end-to-end here while still preserving configurable worker parallelism.

## Data Dictionary Discrepancy (R7)

The provided data dictionary claims **ALPHA** and **CHARLIE** report `prb_util` as percentages (`0-100`) while **BRAVO** reports ratios (`0-1`).

Streaming profiling of `data/kpi_5min.csv` (278,561 raw rows joined with `data/cells.csv`) proves the dictionary entries for **BRAVO** and **CHARLIE** are swapped:

- **ALPHA**: 135,914 rows (664 empty), `min=0.0`, `max=99.5`, `mean=42.0090`, 134,942 rows `> 1.0` -> **Percentages (0-100, scale = 1.0)**
- **BRAVO**: 95,576 rows (480 empty), `min=0.0`, `max=99.5`, `mean=42.2066`, 94,942 rows `> 1.0` -> **Percentages (0-100, scale = 1.0)** *(dictionary incorrectly claimed ratio)*
- **CHARLIE**: 47,071 rows (218 empty), `min=0.0`, `max=0.995`, `mean=0.4194`, 0 rows `> 1.0` -> **Ratios (0-1, scale = 100.0)** *(dictionary incorrectly claimed percentage)*

Normalization in `src/config.py` applies `VENDOR_PRB_SCALE = {"ALPHA": 1.0, "BRAVO": 1.0, "CHARLIE": 100.0}`.

## Architecture Notes

- Streams `data/kpi_5min.csv` via `csv.DictReader` without loading the full CSV into memory.
- Uses `ProcessPoolExecutor` with configurable `--workers`, bounded `--batch-size`, and bounded `--max-in-flight` futures.
- Uses a single SQLite writer in WAL mode with composite primary key `(cell_id, ts)` and conditional `UPSERT` (`WHERE excluded.ingest_seq > kpi_readings.ingest_seq`) so the highest `ingest_seq` wins deterministically regardless of arrival or worker completion order.
- Preserves exact 64-bit integer `dl_bytes_total` counters and stores all timestamps in UTC (`YYYY-MM-DDTHH:MM:SSZ`).

## Known Limitations (Phase 2)

- The interactive Streamlit and Plotly operations console (Phase 3) is not built yet.
- `plotly` is declared in `requirements.txt` for Phase 3 and should be installed before launching the dashboard.
- On Windows (`spawn` multiprocessing), 4 workers are slower than 1 worker (`31,689.5` vs `39,044.0 rows/s`) due to process startup and IPC serialization overhead ahead of a single SQLite writer.

