DGP1.eyJ2IjoxLCJyIjoiMjMxMDc0IiwibiI6IktyaXNoIEhpdGVuZHJhIE1pc3RyeSIsInMiOjE3OTcyMjc3NDMyMjUsImEiOnsiYTEiOiIyNzMwOTQiLCJhMiI6IjY2OTAwLjgwIiwiYTMiOiIxOSIsImE0IjoiNDIuMDYiLCJhNSI6Ik1IMzAwNy0yLE1IMzMyMy0zLE1IMzg1NS0zLE1INzMzMy0xLE1IODQwMi0yIiwiYTYiOiI2NjkwOC44NyIsImE3IjoiMTYifSwidCI6eyJhMSI6WzE1MDQwNjEsMTUwNDA2MV0sImEyIjpbMTY3Nzk5MywxNjc3OTkzXSwiYTMiOlsxNjg1MjIyLDE2ODUyMjJdLCJhNCI6WzE2OTEwMjUsMTY5MTAyNV0sImE1IjpbMTY5NjAzMSwxNjk2MDMxXSwiYTYiOls5ODM1ODMwLDk4MzU4MzBdLCJhNyI6Wzk4NDM5MjksOTg0MzkyOV19LCJjciI6OTM0NDk1OCwiZyI6OTg0ODI2M30.bk76r4

# Night Shift Handover — Mobile Network Operations Centre

Technical handover report and production-grade NOC console for processing 48 hours of 5-minute telecom KPI telemetry (`2026-12-07T00:00:00Z` through `2026-12-09T00:00:00Z` exclusive) across 160 sites and 480 cells.

---

## 1. Executive Summary & Key Findings

**Night Shift Handover (`NIGHTWATCH — Network Operations Intelligence`)** ingests out-of-order, duplicate-heavy 5-minute radio access network (RAN) counters via bounded streaming and multiprocessing into a disk-backed WAL-mode SQLite store, computes deterministic traffic, outage/incident, PRB, and sleeping-cell analytics, serves a typed read-only **FastAPI** REST API (`backend/`), and powers a primary **React + TypeScript** enterprise NOC console (`frontend/`) alongside a preserved **Streamlit** fallback (`app.py`, tag `v1.0-streamlit`).

- **Data Integrity (R1/R2):** Out of `278,561` streamed KPI rows, `5,467` duplicates were reconciled deterministically by `(cell_id, ts)` using conditional `UPSERT` (`highest ingest_seq wins`), yielding `273,094` clean readings.
- **Data Dictionary Correction (R7):** Streaming vendor profiling revealed that the provided data dictionary swapped **BRAVO** and **CHARLIE** (`BRAVO` sends percentages `0-100`; `CHARLIE` sends ratios `0-1` requiring `x100` scaling).
- **Network Traffic (R3):** Exact 64-bit integer counter-delta aggregation (handling `86` counter resets and midnight continuity) measured `66,900,802,794,584` bytes (`66,900.80 GB`).
- **Incidents (R4–R6):** `52` qualifying cell-level down runs (`>= 2` consecutive `avail_sec == 0` intervals) merged into `26` site-level incidents (`7` planned inside single UTC-converted maintenance windows, `19` unplanned).
- **Mean PRB (R7):** Unweighted global arithmetic mean across `271,754` valid non-`NULL` readings (excluding `1,340` empty values, including `0.0%`) is `42.06%`.
- **Sleeping Cells:** Five high-confidence active cells (`MH3007-2`, `MH3323-3`, `MH3855-3`, `MH7333-1`, `MH8402-2`) exhibited sustained `>= 60`-minute zero-traffic periods at `100%` availability on Day 2 (`2026-12-08`) despite carrying `9.98–28.23 GB` in matching Day-1 (`2026-12-07`) intervals.

---

## 2. Application Console Overview (`NIGHTWATCH` + Streamlit Fallback)

The primary **NIGHTWATCH** React + TypeScript console (`frontend/`, served over the 14-endpoint FastAPI backend `backend/`) and preserved **Streamlit** fallback (`app.py`) share a dark NOC palette (navy `#0B1120` background, cyan `#06B6D4` primary accents, green `#22C55E` available, amber `#F59E0B` sleeping/partial, red `#EF4444` down/unplanned, grey `#64748B` missing, slate `#334155` decommissioned):

1. **Network Overview:** Global 48-hour KPI cards (cells, sites, clean readings, traffic in GB/TB, mean PRB, unplanned/planned incidents, sleeping suspects), hourly traffic and PRB trends, Day-1 vs Day-2 delta comparison, clickable incident donut breakdown, vendor PRB comparison, top 15 sites, and an automated handover summary.
2. **Cell Topology:** Interactive 4×2 cluster logical grid of all `480` registered cells grouped deterministically by Cluster (`CL-01`..`CL-08`) -> Site -> Cell sector (no geographic coordinates exist or are fabricated), a `576`-interval UTC+IST playback bar (`1x`/`2x`/`4x`, jump controls), cluster/vendor/site/state filters, focus/zoom controls, distinct state colors/shapes, hover tooltips, and an Escape-accessible 48-hour cell investigation drawer.
3. **Incident Explorer:** Planned/unplanned counts, 48h/Day-1/Day-2 Gantt timeline, classification/cluster/site/time/duration filters synced with URL parameters, sortable table, maintenance window evidence drawer, and filtered client-side CSV export.
4. **Sleeping Cell Analysis:** Ranked high-confidence vs borderline suspects, all `8` detected primary + companion windows, interactive suspect selector plotting aligned Day-1 vs Day-2 traffic, summed 5-minute RRC connection observations (explicitly distinguished from unique users), and PRB evidence.
5. **Pipeline Health:** Raw/clean/duplicate counts, counter resets, valid vs `NULL` PRB counts, expected (`275,120`) vs observed (`273,094`) active-cell readings accounting for `decommissioned_at`, vendor normalization evidence, and `ingest_runs` throughput history.
6. **Validation (NIGHTWATCH):** Displays backend-computed `A1`–`A5` metrics alongside honest independent CLI verification commands (`scripts/verify_independent.py`, `pytest`, `npm run typecheck && npm run build`) without executing offline checks automatically on load.

### Cell-State Precedence Legend (Topology Map)

1. **Decommissioned** (`#334155`, open circle): Timestamp is at or after `decommissioned_at`.
2. **Missing** (`#64748B`, open square): Expected active cell has no reading at that interval (never treated as Down).
3. **Down** (`#EF4444`, cross `x`): `avail_sec == 0`.
4. **Sleeping** (`#F59E0B`, diamond): Timestamp lies inside a detected high-confidence sleeping window (including companion runs).
5. **Partial** (`#FB923C`, triangle): `0 < avail_sec < 300`.
6. **Available** (`#22C55E`, circle): `avail_sec == 300` and not classified as Sleeping.

> **Verification Note:** React TypeScript checks (`tsc -b --noEmit`), Vite production bundling (`npm run build`), `14/14` FastAPI endpoints, and all `5/5` Streamlit fallback views (`streamlit.testing.v1.AppTest`) were verified cleanly; automated headless browser screenshot capture was not run in this environment.

---

## 3. System Architecture

```mermaid
flowchart LR
    CSV["Raw CSVs (kpi_5min, cells, maintenance)"] -->|"csv.DictReader streaming (bounded batches)"| POOL["ProcessPoolExecutor (configurable workers)"]
    POOL -->|"Parsed tuples + vendor PRB scale"| WRITER["Single SQLite Writer (WAL mode)"]
    WRITER -->|"Conditional UPSERT (max ingest_seq wins)"| DB[("night_shift.db")]
    DB -->|"SQLite LAG() integer deltas"| TRAF["src/traffic.py"]
    DB -->|"Consecutive avail_sec=0 + site merge"| INC["src/incidents.py"]
    TRAF -->|"Day-1 vs Day-2 comparison"| SLEEP["src/sleeping_cells.py"]
    DB --> ANALYTICS["src/analytics.py (CLI & bundle)"]
    TRAF --> ANALYTICS
    INC --> ANALYTICS
    SLEEP --> ANALYTICS
    ANALYTICS --> DATA["src/dashboard_data.py (topology & queries)"]
    DATA --> API["backend/ (FastAPI REST API, ?mode=ro)"]
    API --> REACT["frontend/ (NIGHTWATCH React + TS SPA)"]
    DATA --> FALLBACK["app.py (Preserved Streamlit Fallback)"]
    CSV -.->|"Zero src imports (cross-check oracle)"| VERIFY["scripts/verify_independent.py"]
    ANALYTICS -.->|"Subprocess comparison"| VERIFY
```

### Key Architectural Decisions

- **Bounded Streaming & Single-Writer SQLite:** `src/ingest.py` streams `data/kpi_5min.csv` in bounded batches (`10,000` rows) with bounded in-flight futures (`8`) so memory stays constant, while a single SQLite writer avoids concurrent write locks.
- **Deterministic R1/R2 Reconciliation:** Composite primary key `(cell_id, ts)` with `ON CONFLICT(cell_id, ts) DO UPDATE ... WHERE excluded.ingest_seq > kpi_readings.ingest_seq` ensures identical final state regardless of arrival order, worker completion order, or reruns.
- **Shared Core Analytics & Cache Invalidation:** Both FastAPI (`backend/services.py` via `?mode=ro` URI connections and `RLock`) and Streamlit (`app.py` via `@st.cache_data`) delegate to `src/analytics.py` + `src/dashboard_data.py`, auto-invalidating caches via DB + WAL `(mtime_ns, size)` tokens.

---

## 4. Visual Analytics

Because `docs/assets/` is gitignored to avoid committing dataset-derived chart outputs to a public repository, this README uses **Markdown tables** and **GitHub-compatible Mermaid charts** for public visual documentation (zero broken image placeholders).

To generate the 6 local dark-themed Matplotlib PNG charts into `docs/assets/` directly from `night_shift.db` and isolated temporary benchmark DBs (without modifying `night_shift.db`):

```powershell
python -m scripts.generate_docs_charts
```

Generated local files (excluded from Git):
- `docs/assets/01_ingestion_quality.png` — Raw vs clean deduplicated counts, PRB coverage, and active-reading completeness.
- `docs/assets/02_hourly_traffic.png` — 48-hour hourly UTC traffic profile across Day 1 and Day 2.
- `docs/assets/03_incident_distribution.png` — Planned vs unplanned site incidents and duration histogram.
- `docs/assets/04_vendor_prb.png` — Normalized vendor PRB averages vs unweighted global mean.
- `docs/assets/05_sleeping_cell_comparison.png` — Day-1 baseline vs Day-2 actual traffic across all 5 sleeping suspects and `MH7333-1` aligned profile.
- `docs/assets/06_ingest_throughput.png` — Isolated 1-worker vs 4-worker ingestion throughput comparison.

### Summary Visuals (GitHub-Native Mermaid & Tables)

```mermaid
xychart-beta
    title "Normalized PRB Mean by Vendor vs Global Mean (%)"
    x-axis ["ALPHA (native %)", "BRAVO (native %)", "CHARLIE (ratio x100)", "Global Mean (A4)"]
    y-axis "PRB Utilization (%)" 0 --> 55
    bar [42.00, 42.19, 41.95, 42.06]
```

| Analytical Dimension | Metric Breakdown (Verified from SQLite) |
|---|---|
| **Ingestion & Completeness** | Raw stream: `278,561` \| Clean (A1): `273,094` \| Duplicates removed: `5,467` \| Expected active readings: `275,120` \| Valid PRB: `271,754` (`1,340` NULL) |
| **Traffic (48h UTC)** | Total (A2): `66,900.80 GB` (`66,900,802,794,584` exact bytes) \| Counter resets: `86` |
| **Incidents (Half-Open `[start, end)`)** | Cell-level runs: `52` \| Merged site incidents: `26` \| Unplanned (A3): `19` \| Planned: `7` |
| **Sleeping Suspects (Day 2 vs Day 1)** | `MH7333-1` (`28.23` vs `0.00 GB`, `195m`) \| `MH3855-3` (`20.66` vs `0.00 GB`, `125m`) \| `MH8402-2` (`15.77` vs `0.00 GB`, `150m`) \| `MH3007-2` (`12.00` vs `0.00 GB`, `130m`) \| `MH3323-3` (`9.98` vs `0.00 GB`, `90m`) |

---

## 5. Data Dictionary Discrepancy & Supporting Evidence

The provided data dictionary claimed **ALPHA** and **CHARLIE** report `prb_util` as percentages (`0-100`) while **BRAVO** reports ratios (`0-1`).

Streaming profiling across all `278,561` raw rows joined with `data/cells.csv` proves that **BRAVO** and **CHARLIE** were swapped in the dictionary:

| Vendor | Raw Rows | Empty Rows | Min Raw | Max Raw | Mean Raw | Rows `> 1.0` | Verified Unit | Applied Scale (`src/config.py`) |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `ALPHA` | 135,914 | 664 | 0.0 | 99.5 | 42.0090 | 134,942 | Percentage (`0-100`) | `1.0` |
| `BRAVO` | 95,576 | 480 | 0.0 | 99.5 | 42.2066 | 94,942 | Percentage (`0-100`, dictionary error) | `1.0` |
| `CHARLIE` | 47,071 | 218 | 0.0 | 0.995 | 0.4194 | 0 | Ratio (`0-1`, dictionary error) | `100.0` |

---

## 6. Business Rule Implementation

- **R1 (Deduplication):** Deduplicate by `(cell_id, ts)` via conditional SQLite `UPSERT`; highest `ingest_seq` wins.
- **R2 (Late Arrivals):** Out-of-order rows up to 2 hours late reconcile deterministically in disk-backed SQLite.
- **R3 (Traffic):** `dl_bytes_total` deltas are computed chronologically per cell via SQLite `LAG()` in exact 64-bit integer bytes (`0` on first reading; `current` on reset `current < previous`; `current - previous` otherwise; bridges missing intervals and midnight without resetting). Converted to GB (`1 GB = 1,000,000,000` bytes) only after integer aggregation.
- **R4–R6 (Outages & Incidents):** Down requires `avail_sec == 0`; missing or partial-availability intervals break runs; runs `< 2` intervals are discarded. Qualifying runs are half-open `[start, end)` (`end = last_ts + 5m`), merged per site on strict overlap (`start < prev_end`, including transitive overlaps, never merging adjacent runs or different sites), and classified as `planned` only when completely contained in a single UTC-normalized maintenance window (IST `UTC+05:30` converted during ingestion).
- **R7 (PRB Normalization & Mean):** Vendor scales (`ALPHA: 1.0`, `BRAVO: 1.0`, `CHARLIE: 100.0`) normalize PRB to `0-100%`. Global mean averages all clean non-`NULL` readings directly (including `0.0`, excluding `NULL`).
- **Decommissioned Cells:** Five cells have `decommissioned_at` timestamps; post-decommission silence is classified as `Decommissioned` rather than `Missing` or `Down`, and excluded from expected active reading counts and sleeping-cell windows.
- **Sleeping-Cell Detection:** Compares sustained full-availability (`avail_sec == 300`) zero-traffic runs on Day 2 (`2026-12-08`) against matching UTC intervals on Day 1 (`2026-12-07`), breaking runs on missing intervals. Configurable thresholds in `SleepingCellConfig` require `>= 12` consecutive intervals (`60` min), `>= 500 MB` Day-1 baseline traffic, `>= 50` Day-1 RRC observations, `>= 50` Day-1 call attempts, and `>= 15.0%` Day-1 PRB, separating active sleeping cells (`9.98–28.23 GB`) from naturally idle overnight cells (`<= 26.01 MB`, `<= 6` RRC observations).

---

## 7. Performance Benchmarks

Measured on `data/kpi_5min.csv` (`278,561` raw rows, `273,094` clean rows, `5,467` duplicates, `batch_size=10,000`, `max_in_flight=8`) against fresh SQLite databases across two separate runs:

| Benchmark Run | Isolation / Target | 1 Worker Elapsed | 1 Worker Throughput | 4 Workers Elapsed | 4 Workers Throughput |
|---|---|---:|---:|---:|---:|
| **Initial Phase 1 Benchmark** (`python -m src.ingest --benchmark`) | Fresh `night_shift.db` (`--reset`) | `7.135 s` | `39,044.0 rows/s` | `8.790 s` | `31,689.5 rows/s` |
| **Latest Doc-Gen Benchmark** (`python -m scripts.generate_docs_charts`) | Isolated `tempfile.TemporaryDirectory()` DBs (main DB untouched) | `9.106 s` | `30,590.9 rows/s` | `9.670 s` | `28,806.8 rows/s` |

**Why Results Vary & Why 1 Worker Beats 4 Workers Here:**
- **Single-writer SQLite bottleneck + Windows `spawn` IPC:** All worker batches serialize through one SQLite writer, while Windows `spawn` incurs process startup and batch pickling overhead for 4 workers on a `278k`-row CSV.
- **Run-to-run variability (`7.1s` vs `9.1s`):** Difference between the standalone Phase 1 CLI run and the later chart-generation run reflects host CPU/disk contention (other active apps and temp-directory I/O) plus Matplotlib initialization inside the doc-generation process, rather than any change in ingestion code.

---

## 8. Independent Verification

`scripts/verify_independent.py` is an **in-memory reference oracle** that reads `data/kpi_5min.csv`, `data/cells.csv`, and `data/maintenance.csv` directly using Python's standard library **without importing any production `src/` module**, infers vendor PRB scales dynamically from the raw distribution, recomputes all metrics from scratch, and compares them against `python -m src.analytics`:

```powershell
python -m scripts.verify_independent
```

Latest verified output (`Overall Verification: PASS`, 12/12 checks):
- `[PASS]` `A1 (Clean readings)` = `273094`
- `[PASS]` `A2 (Total traffic GB)` = `66900.8` (`66900802794584` exact bytes, `86` resets)
- `[PASS]` `A3 (Unplanned incidents)` = `19` (`7` planned, `26` merged site, `52` cell-level)
- `[PASS]` `A4 (Mean normalized PRB %)` = `42.06` (`271754` valid, `1340` NULL)
- `[PASS]` `A5 (Sleeping cell IDs)` = `MH3007-2,MH3323-3,MH3855-3,MH7333-1,MH8402-2`

---

## 9. Test Results

- **Pytest Suite (`python -m pytest -v`):** `25 passed` across ingestion/deduplication (`5`), traffic (`2`), incidents (`3`), PRB/sleeping cells (`3`), dashboard state/filters (`4`), independent verification exit codes (`2`), and FastAPI backend endpoints/validation (`6`).
- **Frontend Checks (`npm run typecheck`, `npm run build`):** TypeScript strict checks (`tsc -b --noEmit`) passed with `0` errors and Vite production build succeeded cleanly.
- **Dashboard Smoke Verification (`streamlit.testing.v1.AppTest`):** Verified all 5 Streamlit fallback views (`Network Overview`, `Cell Topology`, `Incident Explorer`, `Sleeping Cell Analysis`, `Pipeline Health`) and interactive filters render with `0` exceptions and `0` errors.
- **Live FastAPI + Vite Proxy Verification:** Verified all 14 REST endpoints (`HTTP 200`), invalid timestamp / unknown cell error responses (`HTTP 400` / `HTTP 404`), and Vite `/api/*` dev-server proxy forwarding against `night_shift.db`.

---

## 10. Setup & Execution (Windows PowerShell)

```powershell
# Optional: create and activate a Python virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install Python runtime, backend, and test dependencies
python -m pip install -r requirements.txt

# 1. Stream raw CSVs into SQLite (4 workers, clean DB reset)
python -m src.ingest --workers 4 --reset

# 2. Run 1-worker vs 4-worker ingestion benchmark
python -m src.ingest --benchmark

# 3. Run analytics CLI against existing SQLite DB
python -m src.analytics

# 4. Run independent raw-CSV cross-check oracle
python -m scripts.verify_independent

# 5. Generate local visual analytics charts (requires matplotlib)
python -m scripts.generate_docs_charts

# 6. Launch the FastAPI REST backend (Swagger UI at http://127.0.0.1:8000/docs)
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# 7. Install frontend dependencies (in a separate terminal)
Set-Location frontend
npm install

# 8. Launch the React + TypeScript development server (http://localhost:5173)
Set-Location frontend
npm run dev

# 9. Run frontend TypeScript checks & build production bundle
Set-Location frontend
npm run typecheck
npm run build

# 10. Launch the Streamlit fallback NOC console
python -m streamlit run app.py

# 11. Run complete Python test suite (explicitly use python -m pytest on Windows)
python -m pytest -v
```

### FastAPI Backend & REST Endpoints

- **Swagger UI:** `http://127.0.0.1:8000/docs` (ReDoc: `http://127.0.0.1:8000/redoc`)
- **Configuration:** `NIGHT_SHIFT_DB_PATH` (default `night_shift.db`), `NIGHT_SHIFT_CORS_ORIGINS` (defaults to local Vite/React ports `5173`, `3000`, `4173`).
- **Architecture:** Uses read-only SQLite URI connections (`?mode=ro`), reuses `src/` analytics/dashboard modules without duplicating logic, auto-invalidates cache on DB/WAL updates, and never streams the full raw KPI table.

| Endpoint | Description | Key Query Parameters |
|---|---|---|
| `GET /api/health` | Service & SQLite DB readiness | — |
| `GET /api/overview` | Global 48h KPI summary (`A1`–`A5`) | — |
| `GET /api/traffic/hourly` | 48-hour traffic & mean PRB series | `start_utc`, `end_utc` |
| `GET /api/traffic/daily` | Day-1 vs Day-2 traffic totals | — |
| `GET /api/prb/vendors` | Normalized PRB stats by vendor | — |
| `GET /api/sites/top` | Top sites by traffic volume | `limit`, `cluster`, `vendor` |
| `GET /api/topology` | Logical grid metadata & 576 timestamps | — |
| `GET /api/topology/snapshot` | Point-in-time 6-state snapshot | `ts`, `cluster`, `vendor`, `site`, `state` |
| `GET /api/cells/{cell_id}/history` | Single-cell 48h series (`<= 576` pts) | `start_utc`, `end_utc` |
| `GET /api/incidents` | Merged site outages & constituent runs | `classification`, `cluster`, `site`, `start_utc`, `end_utc`, `min_duration`, `max_duration` |
| `GET /api/maintenance` | UTC-normalized maintenance windows | `site_id` |
| `GET /api/sleeping-cells` | Sleeping suspects & qualifying runs | `confidence` |
| `GET /api/sleeping-cells/{cell_id}` | Aligned Day-1 vs Day-2 evidence | — |
| `GET /api/pipeline/health` | Ingestion telemetry & completeness | — |

---

## 11. Project Structure

```text
.
├── .gitignore
├── .streamlit/
│   └── config.toml                 # Dark NOC Streamlit theme
├── README.md                       # Handover technical report
├── requirements.txt                # Runtime & test dependencies
├── app.py                          # Streamlit fallback NOC console entry point
├── frontend/
│   ├── .env.example                # Optional VITE_API_BASE_URL override
│   ├── index.html                  # NIGHTWATCH SPA shell
│   ├── package.json                # React, TypeScript, Vite, Tailwind, Recharts, Lucide
│   ├── package-lock.json           # Locked frontend dependency graph
│   ├── vite.config.ts              # Vite dev server & /api proxy configuration
│   └── src/
│       ├── api/client.ts           # Typed API client with AbortController & TTL cache
│       ├── components/             # Layout, ChartTooltip, KpiCard, StateBadge, TopologyGrid, Drawers
│       ├── context/NocContext.tsx  # Shared health/overview state & refresh
│       ├── pages/                  # Overview, Topology, Incidents, Sleeping, Pipeline, Validation
│       ├── types/api.ts            # Pydantic-aligned TypeScript schemas
│       └── utils/                  # UTC/IST formatters, CSV export, state palette
├── backend/
│   ├── __init__.py
│   ├── config.py                   # DB path & CORS settings
│   ├── schemas.py                  # Pydantic v2 response models
│   ├── services.py                 # Read-only SQLite + cache-invalidated analytics adapter
│   ├── routes.py                   # 14 REST endpoints & query validation
│   └── main.py                     # FastAPI app factory & startup cache warm-up
├── src/
│   ├── __init__.py
│   ├── config.py                   # Modular paths, thresholds, vendor PRB scales
│   ├── db.py                       # WAL SQLite schema & conditional UPSERT helpers
│   ├── ingest.py                   # Bounded streaming & multiprocessing ingestion
│   ├── traffic.py                  # R3 integer-byte LAG() traffic calculations
│   ├── incidents.py                # R4-R6 outage runs, site merge, maintenance check
│   ├── sleeping_cells.py           # Day-1 vs Day-2 sleeping-cell detector
│   ├── analytics.py                # A1-A5 aggregation & CLI entry point
│   └── dashboard_data.py           # Topology layout, state classifier, indexed queries
├── scripts/
│   ├── __init__.py
│   ├── verify_independent.py       # Standalone CSV reference oracle (zero src imports)
│   └── generate_docs_charts.py     # Reproducible dark-themed PNG chart generator
└── tests/
    ├── __init__.py
    ├── test_ingest.py
    ├── test_traffic.py
    ├── test_incidents.py
    ├── test_analytics_and_sleeping.py
    ├── test_dashboard_data.py
    ├── test_verify_independent.py
    └── test_api.py
```

---

## 12. Limitations & Trade-Offs

- **No Geographic Coordinates:** `data/cells.csv` contains no latitude/longitude fields; topology uses a deterministic cluster/site/sector grid rather than fabricated geo-coordinates.
- **Browser Automation Availability:** Live headless browser automation (Chrome DevTools / Playwright) was unavailable on this host; React UI/UX was verified via strict TypeScript compilation, Vite production bundling, live Vite `/api` proxy -> FastAPI endpoint testing, and Streamlit fallback verification via `AppTest`.
- **Single-Writer SQLite on Windows:** `spawn` multiprocessing overhead means 4 workers do not outperform 1 worker for `278k` rows when writing through a single SQLite writer, though the bounded pool design scales if per-row CPU parsing increases.
- **Day-1 Baseline Assumption:** Sleeping-cell detection compares Day 2 (`2026-12-08`) against matching UTC intervals on Day 1 (`2026-12-07`); intervals lacking sufficient Day-1 observations are conservatively skipped to avoid false positives.
- **Generated Artifacts Excluded from Git:** `data/`, `*.db*`, and `docs/assets/` are excluded via `.gitignore` so datasets, databases, and generated chart files are never committed to a public repository.

---

## 13. Final Assessment Answers (`A1`–`A7`) & Phase 9 Change Request

- **Live Deployment URL:** `https://nightwatch-5cpu.onrender.com/`
- **Change Request Rules Applied:**
  1. **Late Collector Feed (`data/kpi_late.csv`, `98` rows):** Merged incrementally into existing `night_shift.db` without resetting or re-reading `data/kpi_5min.csv`, applying existing `R1` deduplication (`highest ingest_seq wins`) — yielding **`66` inserts, `32` replacements, `0` stale ignored in `0.246 s`** (`clean_rows: 273,094 -> 273,160`, missing active intervals: `2,026 -> 1,960`):
     ```powershell
     python -m src.ingest --incremental data/kpi_late.csv
     ```
  2. **New Outage Threshold (`src/config.py`):** Minimum qualifying consecutive `avail_sec == 0` intervals increased from `2` (`10` minutes) to **`3` consecutive intervals (`15` minutes)** before cell-level run detection, strict-overlap site merging, and single-window maintenance classification (`2`-interval baseline remains reproducible via `--min-down-intervals 2`).

### Official Assessment Answer Matrix (`A1`–`A5` Baseline vs `A6`–`A7` Post-Change)

| Answer | Question / Scope | Phase | Verified Result |
|---|---|---|---|
| **A1** | Clean readings after R1 deduplication | Original Baseline | **`273094`** |
| **A2** | Total traffic in GB across 48h (`66,900,802,794,584` B, `86` resets) | Original Baseline | **`66900.80`** GB |
| **A3** | Unplanned incidents (`>= 2` consecutive down intervals; `7` planned, `26` site, `52` cell) | Original Baseline | **`19`** |
| **A4** | Mean normalized PRB across non-NULL readings (`271,754` valid, `1,340` NULL) | Original Baseline | **`42.06`**% |
| **A5** | High-confidence sleeping cell IDs | Original Baseline | **`MH3007-2,MH3323-3,MH3855-3,MH7333-1,MH8402-2`** |
| **A6** | **Total traffic after the change, GB** (`66,908,874,739,896` B, `86` resets, `273,160` clean) | **Change Request** | **`66908.87`** GB |
| **A7** | **Unplanned incidents after the change** (`>= 3` consecutive down intervals / `>= 15m`; `7` planned, `23` site, `51` cell) | **Change Request** | **`16`** |

### Independent Verification Evidence (Baseline + Change Request)

```powershell
# Original baseline (2-interval outage rule, 12/12 PASS)
python -m scripts.verify_independent --db-path night_shift_baseline.db --min-down-intervals 2

# Updated change-request scenario (baseline snapshot + kpi_late.csv + 3-interval outage rule, 12/12 PASS)
python -m scripts.verify_independent --baseline-db night_shift_baseline.db --late-csv data/kpi_late.csv --min-down-intervals 3 --db-path night_shift.db
```
