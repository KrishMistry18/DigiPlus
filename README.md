# Night Shift Handover

Mobile network operations console for processing 48 hours of 5-minute telecom KPI readings (`kpi_5min.csv`), cell metadata (`cells.csv`), and maintenance windows (`maintenance.csv`).

> **Phase 1 Status:** Configuration, SQLite schema, streaming multiprocessing ingestion, R1 deduplication, and vendor PRB profiling are implemented. Downstream analytics (traffic, incidents, sleeping cells) and the Streamlit console will be added in subsequent phases.

## Setup (Windows PowerShell)

```powershell
# Optional: create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt
```

## Running Phase 1 Ingestion & Profiling

```powershell
# Run streaming ingestion with 4 workers (default) and reset target DB
python -m src.ingest --workers 4 --reset

# Benchmark 1 worker vs 4 workers
python -m src.ingest --benchmark

# Run test suite (explicitly use python -m pytest on Windows)
python -m pytest -v
```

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

## Known Limitations (Phase 1)

- Only Phase 1 (streaming ingestion, R1 deduplication, metadata loading, and vendor PRB profiling) is implemented so far; traffic calculation (R3), outage/incident detection (R4-R6), sleeping-cell detection, and the Streamlit UI are pending later phases.
- `plotly` is declared in `requirements.txt` for upcoming dashboard phases and should be installed before running UI visualizations.

