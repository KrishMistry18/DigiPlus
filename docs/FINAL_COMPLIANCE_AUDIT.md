# NIGHTWATCH / Night Shift Handover — Phase 8 Final Assessment Compliance Audit

**Project:** DigiPlus Night Shift Handover (`NIGHTWATCH — Network Operations Intelligence`)  
**Audit Date (Local / UTC):** `2026-12-14` (`2026-12-14T07:50Z`)  
**Repository State Audited:** Clean working tree on commit `20415e6` (`tags: v1.0-streamlit` at `97290f7`, `v2.0-nightwatch` at `20415e6`)  
**Audit Mode:** Read-only compliance & quality audit (zero production code, datasets, DBs, or frontend files modified)

---

## 1. Executive Summary

Across Phases 1–7, the repository delivers a deterministic, modular telecom NOC analytics pipeline (`src/`), a typed read-only FastAPI backend (`backend/`), an interactive React + TypeScript enterprise console (`frontend/`), a preserved Streamlit fallback (`app.py`), an independent zero-`src`-import CSV verification oracle (`scripts/verify_independent.py`), and `25` automated pytest tests.

### Overall Verdict: **CONDITIONAL PASS — READY FOR PHASE 9 (LOCKED CHANGE REQUEST)**

- **Core Data Engineering & Analytics (`R1`–`R7`, `A1`–`A5`):** **PASS (Verified).** Independent CSV verification passes `12/12` checks against `python -m src.analytics`, and all `14/14` FastAPI endpoints plus all `5/5` Streamlit fallback views return consistent results without hardcoding answers.
- **Automated Checks (Fresh Phase 8 Execution):** `python -m pytest -v` (`25 passed, 1 warning in 3.52s`), `python -m scripts.verify_independent` (`12/12 PASS`, exit `0` in `12s`), `npm run typecheck` (`0` errors), `npm run build` (`✓ 2036 modules transformed`, `6.95s`).
- **Audit Scope Blocker (External Spec Absence):** No original external DigiPlus assessment document (PDF/MD/TXT) or standalone vendor data-dictionary file exists on disk inside the repository or `data/`. Section 2 audits against the complete Phase 1–7 specification requirements documented in-session and in `README.md`, marking undisclosed external rubric items and the locked change request (`A6`/`A7`) transparently as `NOT VERIFIED` or `PENDING`.
- **Mandatory Pre-Submission Gaps Remaining (`P1`):**
  1. `README.md` line 1 still holds the placeholder `<!-- ASSESSMENT_RECEIPT: REPLACE LINE 1 WITH FINAL ASSESSMENT RECEIPT -->` (waiting for final assessment receipt).
  2. Locked 90-minute change request answers (`A6`, `A7`) are intentionally not yet implemented.

---

## 2. Assessment Requirement Compliance Matrix

> **Spec Source Notice:** Because no standalone external assessment specification file exists in the repository, requirements below map strictly to the Phase 1–7 specifications provided in this project and verified against repository code and live tool outputs.

| Req ID | Requirement Summary | Class | Implementation File & Symbol | Supporting Evidence / Test | Observed Result | Status | Corrective Action |
|---|---|---|---|---|---|---|---|
| `SPEC-DOC` | Original external DigiPlus PDF/spec file & data dictionary on disk | Reference | N/A (not present in workspace or `data/`) | Inspected root & `data/` directory listing | Only `cells.csv`, `kpi_5min.csv`, `maintenance.csv` present | **NOT VERIFIED** | Obtain external assessment sheet if additional undisclosed rubric items exist |
| `R1` | Deduplicate by `(cell_id, ts)`; highest `ingest_seq` wins | Mandatory | `src/db.py::UPSERT_KPI_SQL`, `src/ingest.py::run_ingestion` | `tests/test_ingest.py::test_deduplication_highest_ingest_seq_wins_across_batches`, `verify_independent.py` | `278,561` raw → `273,094` clean (`5,467` duplicates removed; `0` equal-`ingest_seq` ties in CSV) | **PASS** | Add tie-case unit test & clarify tie policy (`>` vs deterministic order) |
| `R2` | Reconcile out-of-order late arrivals (up to 2h late) deterministically on disk | Mandatory | `src/ingest.py::parse_utc_timestamp`, `src/db.py::SCHEMA_SQL` (`PRIMARY KEY (cell_id, ts)`) | `tests/test_ingest.py::test_late_arrivals_and_reconciliation_on_rerun` | Out-of-order and rerun batches yield identical `A1=273,094` | **PASS** | None |
| `R3` | Running counter `dl_bytes_total` deltas in integer bytes, reset handling, `1e9` B/GB, continuous across midnight/gaps | Mandatory | `src/traffic.py::TRAFFIC_CTE_SQL`, `calculate_traffic_summary`, `iter_reading_traffic` | `tests/test_traffic.py::test_traffic_first_reading_increments_resets_missing_and_midnight`, `verify_independent.py` | Exact `66,900,802,794,584` B (`66,900.80 GB`), `86` resets | **PASS** | None |
| `R4` | Down only when `avail_sec == 0`; missing readings & decommissioned silence are not outages | Mandatory | `src/incidents.py::detect_cell_incidents` | `tests/test_incidents.py::test_single_down_missing_and_partial_avail_break_runs` | Partial avail & 5m gaps break runs; `0` post-decomm rows in DB | **PASS** | Optional: add explicit `k.ts < c.decommissioned_at` guard in SQL |
| `R5` | Min 2 consecutive down intervals; half-open `[start, end)`; site merge on strict overlap only | Mandatory | `src/incidents.py::detect_cell_incidents`, `merge_and_classify_incidents` | `tests/test_incidents.py::test_transitive_merge_adjacent_separation_and_cross_site_isolation` | `52` cell runs → `26` merged site incidents | **PASS** | None |
| `R6` | Maintenance windows converted IST→UTC; `planned` iff completely inside a single site window | Mandatory | `src/ingest.py::parse_ist_to_utc`, `src/incidents.py::_build_site_incident` | `tests/test_ingest.py::test_timestamp_normalization_ist_to_utc`, `test_incidents.py::test_maintenance_containment_exact_boundaries_and_partial_overlap` | `7` planned, `19` unplanned (`A3=19`) | **PASS** | None |
| `R7` | Profile & correct swapped vendor PRB dictionary; normalize `0–100%`; exclude `NULL`, include `0.0` | Mandatory | `src/config.py::DEFAULT_VENDOR_PRB_SCALE`, `src/ingest.py::parse_kpi_batch`, `src/analytics.py::compute_prb_summary` | `tests/test_ingest.py::test_empty_prb_values_and_vendor_normalization`, `test_analytics_and_sleeping.py::test_prb_mean_excludes_nulls_includes_zeros_and_does_not_average_vendor_means` | `CHARLIE` scaled `×100`; `ALPHA`/`BRAVO` `×1`; `A4=42.06%` (`271,754` valid, `1,340` NULL) | **PASS** | None |
| `SLEEP` | Day-1 vs Day-2 sleeping-cell detection avoiding naturally idle false positives & decomm silence | Mandatory | `src/sleeping_cells.py::detect_sleeping_cells`, `_evaluate_run`, `src/config.py::SleepingCellConfig` | `tests/test_analytics_and_sleeping.py` (2 tests), `verify_independent.py` | `5` high-confidence cells (`8` total runs), `0` borderline-only | **PASS** | Add unit tests for `11` vs `12` interval & `<50%` Day-1 coverage cutoffs |
| `ARCH-STREAM` | Stream `kpi_5min.csv` via `csv.DictReader`; bounded memory; real Windows-safe multiprocessing; single SQLite writer | Mandatory | `src/ingest.py::run_ingestion`, `parse_kpi_batch`, `init_worker`, `if __name__ == "__main__":` | Live `--benchmark` + `bench_mem.py` memory profile | Streams in `10,000`-row batches (`max_in_flight=8`); parent Python peak `41–44 MiB` | **PASS** | Document child-worker vs parent memory scope accurately |
| `BENCH` | Benchmark `1` vs `4` workers on actual dataset | Mandatory | `src/ingest.py::run_ingestion`, `--benchmark` CLI | Live Phase 8 CLI run on isolated temp DB | `1w`: `4.761s` (`58,514.3 rows/s`); `4w`: `5.207s` (`53,500.5 rows/s`) | **PASS** | Fix default `--benchmark` wiping 1w entry in `ingest_runs` (`P2`) |
| `API-BE` | Typed read-only FastAPI backend (`14` routes), validation, cache invalidation | Mandatory (Ph. 5) | `backend/main.py`, `backend/routes.py`, `backend/services.py`, `backend/schemas.py` | `tests/test_api.py` (6 tests) + live `14/14` `HTTP 200` check | All `14/14` endpoints return `HTTP 200` with Pydantic v2 validation | **PASS** | Optionally omit internal `cache_token`/`db_path` from `/api/health` (`P2`) |
| `UI-REACT` | 6-page `NIGHTWATCH` React + TS console connected to live FastAPI | Mandatory (Ph. 6–7) | `frontend/src/App.tsx`, `pages/*.tsx`, `components/*.tsx`, `api/client.ts` | `npm run typecheck` (`0` err), `npm run build` (`6.95s`), code inspection | All 6 pages implemented cleanly without hardcoded answers | **PARTIAL** | Live browser visual/DOM pass not re-run in Phase 8; fix silent cell-detail error in `SleepingCellsPage.tsx` (`P2`) |
| `UI-STREAMLIT` | Preserve functional Streamlit fallback (`app.py`, `v1.0-streamlit`) | Mandatory | `app.py`, `src/dashboard_data.py`, `tests/test_dashboard_data.py` | `AppTest` live verification across all `5` views (`ok=True`, `0` errors) + `4` unit tests | All `5` views render cleanly without errors | **PASS** | None |
| `DOC-REPO` | Public Git rules (`.gitignore`, no datasets/DBs committed, line 1 receipt, setup docs) | Mandatory | `.gitignore`, `README.md`, `requirements.txt`, `frontend/package-lock.json` | `git status --ignored`, `README.md` inspection | Working tree clean; datasets/DBs/assets excluded; `README.md` sections 1–3 stale; line 1 placeholder pending | **PARTIAL** | Replace line-1 receipt on final submission (`P1`); align `README.md` sections 1–3 with NIGHTWATCH (`P2`) |
| `CR-90M` | Locked 90-minute change request (`A6`, `A7`) | Mandatory (Phase 9) | Deferred per Phase 8 constraints | N/A | Intentionally not implemented | **PENDING** | Implement in Phase 9 upon unlock |

**Compliance Summary Counts (16 Audited Items):** `12 PASS` · `2 PARTIAL` · `0 FAIL` · `1 NOT VERIFIED` (`SPEC-DOC`) · `1 PENDING` (`CR-90M`) *(Note: 15 deliverable/engineering items + 1 external spec check = 16 matrix rows).*

---

## 3. Data Engineering Audit (`R1`–`R7`)

All processing rules are implemented in Python (`src/`) and SQLite (`night_shift.db`) without loading `data/kpi_5min.csv` fully into memory and without hardcoding dataset answers:

1. **Streaming & Bounded Concurrency (`src/ingest.py::run_ingestion`, lines 334–375):**
   - Opens `data/kpi_5min.csv` with `csv.DictReader` and builds bounded `batch` lists (`batch_size=10,000`).
   - Uses `ProcessPoolExecutor(max_workers=config.workers, initializer=init_worker, initargs=(vendor_map, config.vendor_prb_scale))` guarded by `if __name__ == "__main__":` (Windows `spawn` safe).
   - Enforces `max_in_flight=8` using `wait(..., return_when=FIRST_COMPLETED)` before admitting further batches. Only parsed tuples return to the single writer process (`upsert_kpi_batch`), preventing SQLite lock contention.
2. **R1 & R2 — Deterministic Deduplication & Out-of-Order Reconciliation (`src/db.py`, lines 35–47, 93–108):**
   - `kpi_readings` declares `PRIMARY KEY (cell_id, ts)` with `WITHOUT ROWID` absent (standard indexed rowid + unique PK index + `idx_kpi_ts` on `ts`).
   - `UPSERT_KPI_SQL` enforces `ON CONFLICT(cell_id, ts) DO UPDATE SET ... WHERE excluded.ingest_seq > kpi_readings.ingest_seq`.
   - `parse_utc_timestamp()` normalizes `Z` and explicit offset timestamps into canonical `%Y-%m-%dT%H:%M:%SZ` strings so lexicographical `ts` ordering equals chronological UTC ordering.
   - **Verified CSV Invariant:** Independent check of `data/kpi_5min.csv` confirmed `0` duplicate `(cell_id, ts, ingest_seq)` ties (`same_payload=0, differing_payload=0`), though `UPSERT_KPI_SQL` relies on strict `>` so equal-`ingest_seq` ties with differing payloads on arbitrary future feeds would retain the first worker-completed row.
3. **R3 — Exact Integer Counter Deltas & Resets (`src/traffic.py::TRAFFIC_CTE_SQL`, lines 9–58):**
   - Computes `LAG(k.dl_bytes_total) OVER (PARTITION BY k.cell_id ORDER BY k.ts)`.
   - `CASE WHEN prev_dl_bytes IS NULL THEN 0 WHEN dl_bytes_total >= prev_dl_bytes THEN dl_bytes_total - prev_dl_bytes ELSE dl_bytes_total END`.
   - Verified properties: first observation per cell contributes `0`; resets contribute `dl_bytes_total`; missing intervals bridge smoothly to the immediately preceding observed reading; midnight boundaries (`2026-12-08T00:00:00Z`) never reset baselines; SQLite 64-bit signed integers preserve exact byte sum (`66,900,802,794,584`), dividing by `1_000_000_000` only after aggregation.
4. **R4 & R5 — Outage Detection & Site Incident Merging (`src/incidents.py`, lines 114–338):**
   - `detect_cell_incidents` fetches rows in `10,000`-row chunks (`cursor.fetchmany`) ordered by `k.cell_id ASC, k.ts ASC`.
   - Requires `int(row["avail_sec"]) <= 0` (`down_avail_sec_threshold=0`) and exact spacing `(ts_dt - run_last) == timedelta(seconds=300)`. Any partial availability (`> 0`) or missing 5-minute interval immediately flushes the run; runs with `run_count < 2` are discarded.
   - Half-open intervals `[run_start, run_last + 300s)` merge per `site_id` iff `start_dt < cur_end` (capturing transitive merges while keeping adjacent `start_dt == cur_end` separate and isolating distinct sites).
   - **Subtle Edge Observation:** `detect_cell_incidents` does not add an explicit SQL `WHERE k.ts < c.decommissioned_at` filter. Instead it satisfies R4 via empirical cell silence after decommissioning (`0` post-`decommissioned_at` rows exist in `night_shift.db`), whereas `sleeping_cells.py` and `dashboard_data.py` explicitly check `ts >= decommissioned_at`.
5. **R6 — IST-to-UTC Maintenance Containment (`src/ingest.py::parse_ist_to_utc`, `src/incidents.py`, lines 80–111, 227–236):**
   - `maintenance.csv` timestamps (`start_ist`, `end_ist`) are converted using fixed `IST_TIMEZONE = UTC+05:30` during ingestion into `start_utc` / `end_utc`.
   - `load_verified_maintenance_windows()` re-validates UTC format and `start_dt < end_dt`. An incident is `"planned"` iff a **single** window on the same `site_id` contains the complete merged interval (`mw_start <= start_dt and end_dt <= mw_end`).
6. **R7 — Vendor PRB Profiling & Unweighted Mean (`src/config.py`, `src/ingest.py`, `src/analytics.py`):**
   - Streaming profile across all `278,561` raw rows confirms the dictionary swapped `BRAVO` and `CHARLIE`:
     - `ALPHA`: `135,914` rows (`664` empty), `min=0.0`, `max=99.5`, `mean=42.0090`, `gt_1=134,942` → Percentage (`scale=1.0`).
     - `BRAVO`: `95,576` rows (`480` empty), `min=0.0`, `max=99.5`, `mean=42.2066`, `gt_1=94,942` → Percentage (`scale=1.0`, **dictionary erroneously claimed ratio**).
     - `CHARLIE`: `47,071` rows (`218` empty), `min=0.0`, `max=0.995`, `mean=0.4194`, `gt_1=0` → Ratio (`scale=100.0`, **dictionary erroneously claimed percentage**).
   - `parse_kpi_batch` stores empty `prb_util` as SQL `NULL` and validates scaled values fall within `[0.0, 100.0]`.
   - `compute_prb_summary` computes SQLite `AVG(prb_util_pct)` directly across `kpi_readings` (excluding `NULL`, preserving `0.0`, unweighted by vendor).

---

## 4. Assessment Answer Verification (`A1`–`A5`)

All five primary answers were cross-checked in Phase 8 across four independent/derived execution paths:

| Answer | Metric | Independent Raw-CSV Oracle (`scripts/verify_independent.py`) | Production Analytics CLI (`python -m src.analytics`) | FastAPI Backend (`/api/overview` & endpoints) | Streamlit Fallback (`AppTest` on `app.py`) | README & Docs | Agreement |
|---|---|---|---|---|---|---|---|
| **A1** | Clean readings | `273,094` | `273,094` | `273,094` | Renders `clean_readings_count` via `run_analytics` (`ok=True`) | `273,094` | **EXACT MATCH** |
| **A2** | Total traffic (GB / exact B / resets) | `66900.8` GB (`66,900,802,794,584` B, `86` resets) | `66900.80` GB (`66,900,802,794,584` B, `86` resets) | `66900.8` GB (`66,900,802,794,584` B, `86` resets) | Renders via `run_analytics` (`ok=True`) | `66,900.80 GB` | **EXACT MATCH** |
| **A3** | Unplanned / Planned / Total / Cell runs | `19` / `7` / `26` / `52` | `19` / `7` / `26` / `52` | `19` / `7` / `26` / `52` | Renders via `detect_incidents` (`ok=True`) | `19` / `7` / `26` / `52` | **EXACT MATCH** |
| **A4** | Mean PRB % (valid / NULL) | `42.06` (`271,754` / `1,340`) | `42.06` (`42.058346`, `271,754` / `1,340`) | `42.06` (`42.058346`, `271,754` / `1,340`) | Renders via `compute_prb_summary` (`ok=True`) | `42.06%` | **EXACT MATCH** |
| **A5** | High-confidence sleeping cells | `MH3007-2,MH3323-3,MH3855-3,MH7333-1,MH8402-2` | `MH3007-2,MH3323-3,MH3855-3,MH7333-1,MH8402-2` | `["MH3007-2","MH3323-3","MH3855-3","MH7333-1","MH8402-2"]` | Renders via `detect_sleeping_cells` (`ok=True`) | Matches | **EXACT MATCH** |

> **Audit Distinction:** `scripts/verify_independent.py` does **not** import any module under `src/`; it independently re-parses `data/*.csv` with stdlib `csv` and compares against `python -m src.analytics` in a subprocess (`12/12 PASS`). FastAPI, React (`NIGHTWATCH`), and Streamlit all consume the same SQLite analytics engine (`src/`).

---

## 5. Sleeping-Cell Methodology Audit

Audited `src/sleeping_cells.py` and `src/config.py::SleepingCellConfig`:

- **Interval Eligibility:** Day 2 (`2026-12-08`) consecutive runs where `delta_bytes == 0` AND `avail_sec == 300`, explicitly excluding timestamps `>= decommissioned_at` (`5` cells decommissioned on `2026-12-07`–`2026-12-08`; `0` post-decommission readings observed in DB). Missing intervals (`(obs_dt - last_dt) != 300s`) flush and split runs so silence is never counted as zero-traffic sleeping.
- **Day-1 Baseline Matching:** Matches exact Day-1 (`2026-12-07`) UTC intervals shifted `-1 day`, requiring `baseline_matched >= max(1, interval_count // 2)` and handling resets via `TRAFFIC_CTE_SQL`.
- **Configurable Thresholds (`SleepingCellConfig`):**
  - *High confidence:* `>= 12` consecutive intervals (`60m`), Day-1 `baseline_bytes >= 500,000,000` (`0.50 GB`), `baseline_rrc_conn >= 50` (summed 5-min RRC observations — correctly never labeled unique users), `baseline_call_attempts >= 50`, `baseline_avg_prb >= 15.0%`.
  - *Borderline:* `>= 6` intervals (`30m`), `baseline_bytes >= 100,000,000`, `baseline_rrc_conn >= 20`.
- **Reproduced Output (`GET /api/sleeping-cells` & `python -m src.analytics`):**
  - `5` unique high-confidence suspects, `0` borderline-only cells, `8` total qualifying windows (`6` high + `2` borderline companion runs on `MH3855-3` and `MH8402-2`).
  - Ranked by primary-window Day-1 baseline traffic (`baseline_bytes` descending):
    1. `MH7333-1` (`CHARLIE`, `2026-12-08T08:00:00Z..11:15:00Z`, `195m`, `100.0%` avail, D1 `28.23 GB`, RRC `3,084`, calls `6,167`, PRB `54.77%` vs D2 `0.00 GB`, RRC `0`, calls `0`, PRB `2.01%`)
    2. `MH3855-3` (`CHARLIE`, primary `06:35Z..08:40Z`, `125m`, D1 `20.66 GB`, RRC `2,297`, calls `4,551`, PRB `57.93%` + companion `borderline` `05:40Z..06:30Z`, `50m`, D1 `8.51 GB`)
    3. `MH8402-2` (`BRAVO`, primary `04:35Z..07:05Z`, `150m`, D1 `15.77 GB`, RRC `1,713`, calls `3,290`, PRB `56.60%` + companion `borderline` `07:10Z..08:00Z`, `50m`, D1 `5.17 GB`)
    4. `MH3007-2` (`ALPHA`, `04:45Z..06:55Z`, `130m`, D1 `12.00 GB`, RRC `1,289`, calls `2,549`, PRB `54.96%`)
    5. `MH3323-3` (`ALPHA`, primary `07:15Z..08:45Z`, `90m`, D1 `9.98 GB`, RRC `1,137`, calls `2,258`, PRB `54.59%` + companion `high` `08:50Z..10:10Z`, `80m`, D1 `8.50 GB`)
- **Language Check:** Both backend rationales and frontend UI classify these accurately as `sleeping-cell suspects` (never claiming confirmed hardware faults or confirmed revenue loss) and distinguish summed `rrc_conn` observations from unique subscribers.

---

## 6. Performance & Memory Benchmark Results

Executed in Phase 8 against **isolated temporary SQLite DBs** (`$env:TEMP\nightwatch_audit_bench.db` deleted afterward, plus `tempfile.TemporaryDirectory()` for memory profiling) leaving production `night_shift.db` untouched (`42,254,336` bytes / `40.30 MiB` on disk).

- **Host Environment:** `Windows-11-10.0.26300-SP0` | Machine `AMD64` | `Python 3.14.4` | `8` logical CPUs | `15.81 GB` RAM
- **Dataset Scope:** `data/kpi_5min.csv` (`18,637,183` B) → `278,561` raw rows → `273,094` clean rows (`5,467` duplicates), `batch_size=10,000`, `max_in_flight=8`.

| Measurement Mode | Workers | Elapsed Time | Throughput | Parent Python Heap Peak (`tracemalloc`) | Parent RSS Before → After | Parent Peak Working Set (`psutil peak_wset`) | Isolated DB Size |
|---|---:|---:|---:|---:|---:|---:|---:|
| **CLI Benchmark** (`python -m src.ingest --benchmark --db-path ...`) | `1` | `4.761 s` | `58,514.3 rows/s` | Not instrumented | Not instrumented | Not instrumented | Not recorded (cleaned up) |
| **CLI Benchmark** (`python -m src.ingest --benchmark --db-path ...`) | `4` | `5.207 s` | `53,500.5 rows/s` | Not instrumented | Not instrumented | Not instrumented | Not recorded (cleaned up) |
| **Memory-Instrumented Run** (`tracemalloc` + `psutil` script) | `1` | `10.748 s` | `25,916.5 rows/s` | `43.80 MiB` | `30.16 → 67.20 MiB` | `190.93 MiB` | `41,500,672 B` (`39.58 MiB`) |
| **Memory-Instrumented Run** (`tracemalloc` + `psutil` script) | `4` | `10.727 s` | `25,967.7 rows/s` | `41.07 MiB` | `67.21 → 73.27 MiB` | `191.11 MiB` | `41,545,728 B` (`39.62 MiB`) |

- **Benchmark Methodology Note:** `tracemalloc` tracks parent Python heap allocations (~41–44 MiB) and incurs ~2x runtime CPU overhead (`10.7s` vs `4.8s`). `psutil` `peak_wset` (~191 MiB) captures Windows OS working-set high-water mark (including SQLite `PRAGMA cache_size = -64000` KiB, Python interpreter, C extensions, and `tracemalloc` trace tables). Child worker process RSS inside `ProcessPoolExecutor` is separate from parent process RSS/peak_wset.
- **Architectural Takeaway:** All reads stream sequentially in `10,000`-row slices with `max_in_flight=8`; `1` worker slightly outperforms `4` workers in uninstrumented wall time (`4.761s` vs `5.207s`) because Windows `spawn` startup/IPC overhead exceeds batch-parsing savings when all writes serialize through one SQLite writer.

---

## 7. Automated Test & Verification Results (Fresh Phase 8 Runs)

| Check / Command | Scope | Result | Timing | Notes |
|---|---|---|---|---|
| `python -m pytest -v` | `tests/test_*.py` (`7` files) | **25 passed, 0 failed** | `3.52 s` | `1` upstream `StarletteDeprecationWarning` (`httpx` / `httpx2`); line coverage % not measured (`pytest-cov` absent) |
| `python -m scripts.verify_independent` | Standalone raw CSV vs `python -m src.analytics` | **12/12 PASS (exit 0)** | `12 s` | Zero `src/` imports; dynamically inferred PRB scales match |
| `Set-Location frontend; npm run typecheck; npm run build` | `tsc -b --noEmit` & Vite production bundle | **0 TS errors; build OK** | `6.95 s` (Vite) | `2036` modules transformed; `charts-CWhYrY6m.js` `446.14 kB` (`118.29 kB` gzip) |
| `python -m src.analytics` | SQLite `night_shift.db` CLI verification | **Exit 0; A1–A5 match** | `< 2 s` | Exact agreement with independent oracle |
| FastAPI Live Endpoint Audit (`TestClient(create_app())` on `night_shift.db`) | All `14/14` REST endpoints (`GET /api/*`) | **14/14 HTTP 200 OK** | `< 10 s` | Verified bundle warm-up, JSON serialization, `8` sleeping runs |
| Streamlit Fallback (`AppTest` on `app.py`) | All `5` UI views (`Overview` → `Pipeline Health`) | **5/5 OK (0 exceptions, 0 errors)** | `36 s` | Confirms preserved fallback console works cleanly |

---

## 8. Edge-Case Coverage Gaps (`tests/`)

Existing `25` pytest tests cover core happy paths and primary boundaries cleanly (`test_ingest.py` 5, `test_traffic.py` 2, `test_incidents.py` 3, `test_analytics_and_sleeping.py` 3, `test_dashboard_data.py` 4, `test_verify_independent.py` 2, `test_api.py` 6). Observed missing edge-case tests:

1. **Equal `ingest_seq` Duplicate Ties (`test_ingest.py`):** No test verifies deterministic behavior or tie rejection when two rows share `(cell_id, ts, ingest_seq)` with differing payloads.
2. **Invalid Raw Telemetry Rejection (`test_ingest.py`):** No test asserts explicit `ValueError` for out-of-range PRB (`< 0` or `> 100` post-scaling), naive UTC timestamps missing offset/`Z`, or malformed numeric fields.
3. **File / Schema Failure Modes (`test_ingest.py`, `test_analytics_and_sleeping.py`):** No unit tests verify missing CSV (`FileNotFoundError`), empty CSV inputs, or `run_analytics` on a missing/uninitialized DB.
4. **Incident & Decommissioning Boundary Cases (`test_incidents.py`):** No test checks an `avail_sec == 0` row emitted strictly *after* `decommissioned_at` (currently relies on post-decommissioning silence per R4), nor runs crossing midnight (`2026-12-07T23:55:00Z` → `2026-12-08T00:05:00Z`).
5. **Sleeping-Cell Threshold & Coverage Cutoffs (`test_analytics_and_sleeping.py`):** No exact boundary test contrasting `11` vs `12` intervals (`55m` vs `60m`) or `< 50%` Day-1 matched baseline (`baseline_matched < max(1, interval_count // 2)`).
6. **API Validation & Middleware Edges (`test_api.py`):** No test verifies `min_duration > max_duration` (`HTTP 400`), `start_utc > end_utc` on `/api/incidents` or `/api/cells/{id}/history`, `?confidence=borderline` filtering, or CORS response headers (`Allow-Origin` / `GET`-only methods).

---

## 9. Architecture & API Audit

- **Layer Separation:** Clean separation across `src/config.py`, `src/db.py`, `src/ingest.py`, `src/traffic.py`, `src/incidents.py`, `src/sleeping_cells.py`, `src/analytics.py`, `src/dashboard_data.py`, `backend/`, `app.py`, and `frontend/`. Zero analytics logic is duplicated in FastAPI or React.
- **Read-Only API & Connection Lifecycle (`backend/services.py`):** Opens short-lived `?mode=ro` URI SQLite connections, guards bundle rebuilds with `threading.RLock`, and invalidates cache via `(db_path.resolve(), get_db_cache_token(db_path))` monitoring both `.db` and `-wal` `(mtime_ns, size)`.
- **Security & Validation (`backend/main.py`, `backend/routes.py`):** CORS restricted to `GET` on explicit local origins (`DEFAULT_CORS_ORIGINS` / `NIGHT_SHIFT_CORS_ORIGINS`); no authentication; strict Pydantic v2 response models (`backend/schemas.py`); malformed timestamps/states/classifications return `HTTP 400`, unknown cell/sleeping IDs return `HTTP 404`, and missing/corrupt DB returns `HTTP 503` via `DatabaseUnavailableError`. Bounded responses ensure raw 273k KPI rows are never sent over HTTP (`<= 576` points per cell history).
- **Risk Noted (`P2`):** `HealthResponse` (`backend/schemas.py`, `backend/services.py`) returns `db_path` and `cache_token` in `/api/health` JSON. While `frontend/src/components/Layout.tsx` correctly hides both from the rendered UI, excluding internal tokens/paths from the HTTP payload would harden the contract further.

---

## 10. Frontend Compliance Audit (`NIGHTWATCH`)

Audited via TypeScript compiler (`tsc -b --noEmit`), Vite bundle (`npm run build`), and source inspection of `frontend/src/api/client.ts`, `components/`, `pages/*.tsx`, and `utils/format.ts`:

- **No Duplicated Logic or Hardcoded Answers:** All KPI counts, charts, topology states, incidents, and sleeping-cell metrics read dynamically from `/api/*` responses via `client.ts` (with `AbortController` request cancellation and `60s` memory TTL cache cleared on manual refresh).
- **Historical Data Clarity:** `Layout.tsx` labels `"Audit Scope · 48h Historical Dataset"` and displays explicit dataset UTC + IST timestamps separately from live API health status (`"API Connected"` / `"DB Unavailable"`).
- **6 Pages Audited:**
  1. `NetworkOverviewPage.tsx`: 8 dynamic KPI cards, clickable incident/sleeping-cell drilldowns, Day-1 vs Day-2 bar comparison with delta badge, hourly traffic & PRB charts, incident donut breakdown, vendor PRB comparison, top 15 sites, and dynamic handover summary.
  2. `CellTopologyPage.tsx` + `TopologyGrid.tsx` + `CellDrawer.tsx`: Deterministic 8-cluster 4×2 logical grid of all `480` cells (no fabricated geo-coordinates), `576`-interval playback (`1x`/`2x`/`4x`, jump start/end/prev/next, stale-request abort), 6 accessible states (color + shape), focus/zoom controls, `0–300s` explicit availability axis with `NULL` gaps, and keyboard-accessible Escape-to-close drawer.
  3. `IncidentExplorerPage.tsx` + `IncidentTimeline.tsx` + `IncidentDrawer.tsx`: Planned/unplanned counts, 48h/Day1/Day2 Gantt timeline, cluster/site/classification/duration filters synced with URL params, sortable table, maintenance window evidence, and half-open interval filtered CSV export (`exportIncidentsCsv`).
  4. `SleepingCellsPage.tsx`: High-confidence vs borderline distinction, primary + companion window timeline highlights, D1 vs D2 aligned charts, explicit summed RRC observation labeling, expandable methodology/idle-exclusion rationale, and topology deep-links. *(Minor `P2` gap: `useEffect` lines 88–96 silently ignores cell-detail fetch errors rather than displaying an error banner.)*
  5. `PipelineHealthPage.tsx`: Dynamic ingestion flow, expected (`275,120`) vs observed (`273,094`) active completeness (`99.26%`), PRB discrepancy table, and SQLite `ingest_runs` history (honestly showing side-by-side 1w vs 4w unavailable when DB only has 1 run).
  6. `ValidationPage.tsx`: Explicitly labels backend answers as `"Backend Live"` and independent CSV oracle as `"Unavailable (Run CLI)"` with working-directory copyable PowerShell commands—never fabricates test results or triggers expensive CLI runs on page load.
- **Browser Testing Disclosure:** Live interactive headless/desktop browser automation was **not** executed during Phase 8; UI behavior is evidenced by strict TypeScript compilation, Vite bundling, `14/14` backend API responses, and code inspection (while Streamlit fallback was directly exercised via `AppTest`).

---

## 11. Repository & Reproducibility Findings

- **Clean Hygiene:** `git status --ignored` confirms `working tree clean` with no datasets (`data/`, `*.csv`), databases (`*.db*`), generated chart PNGs (`docs/assets/`), `node_modules/`, `dist/`, `.env*`, caches, or credentials tracked in Git. `frontend/.env.example` and `frontend/package-lock.json` are preserved.
- **Zero Hardcoded Local Paths or Secrets:** `Select-String` scan across `src/`, `backend/`, `scripts/`, `app.py`, `README.md`, and `frontend/src/` found `0` personal local paths (`C:\...`, `Users\...`) and `0` secrets/keys.
- **Environment Reproducibility (`P2` Docs & CLI Findings):**
  - `requirements.txt` includes all core, backend, test, and chart dependencies (`streamlit`, `plotly`, `pandas`, `matplotlib`, `fastapi`, `uvicorn`, `httpx`, `pytest`). Note `psutil` (used only in temporary scratch memory profiling) is intentionally absent and not imported by repo code.
  - Running `python -m src.ingest --benchmark` (default DB path) runs `reset=True` twice on `night_shift.db`, wiping the `1`-worker `ingest_runs` row so `night_shift.db` currently holds only `1` run (`workers=4, 8.790s, 31,689.5 rows/s`).
  - `README.md` Sections 1–3 and 12 still reference Streamlit (`app.py`) as the main console and state Chrome DevTools capture was unavailable, whereas Sections 9–11 document NIGHTWATCH React + TypeScript + FastAPI + PowerShell setup commands.
  - Clean fresh-clone setup in a new temporary clone/venv was **not** executed during this Phase 8 audit.

---

## 12. Submission Deliverable Checklist

| Deliverable | Required Format / Expectation | Repository Location | Status | Notes |
|---|---|---|---|---|
| Ingestion & Analytics Pipeline (`R1`–`R7`) | Modular Python 3.11+ + WAL SQLite | `src/*.py` | **Complete** | Deterministic, bounded memory, zero hardcoded results |
| FastAPI Backend (`14` endpoints) | Typed REST API over read-only SQLite | `backend/*.py` | **Complete** | Verified `14/14` HTTP `200 OK` |
| NIGHTWATCH Web Console | React + TypeScript + Vite SPA | `frontend/` | **Complete** | `tsc` + Vite production build pass (`npm run build`) |
| Preserved Streamlit Fallback | Working multi-view Streamlit app + tag | `app.py`, tag `v1.0-streamlit` | **Complete** | Verified `5/5` views pass `AppTest`; tag `v1.0-streamlit` intact |
| Independent CSV Cross-Check | Standalone oracle with non-zero exit on fail | `scripts/verify_independent.py` | **Complete** | `12/12 PASS` (exit `0`) |
| Automated Test Suite | Pytest suite covering R1–R7, API, UI helpers | `tests/test_*.py` (`25` tests) | **Complete** | `25/25` pass in `3.52s` (optional edge cases noted in §8) |
| Documentation & Benchmarks | Setup commands, benchmarks, PRB evidence, **Receipt on Line 1** | `README.md` | **Needs Final Edit** | Benchmarks & evidence present; **Line 1 receipt placeholder still present** (`P1`); Sections 1–3 stale (`P2`) |
| Dataset & DB Privacy | Never commit CSVs or `.db` files | `.gitignore` | **Complete** | `data/`, `*.csv`, `*.db*`, `docs/assets/` excluded |
| Locked Change Request (`A6`, `A7`) | Modular support; apply after 90-min unlock | `src/config.py` ready | **Pending Phase 9** | Explicitly withheld during Phase 8 audit |

---

## 13. Remaining Limitations

1. External original DigiPlus assessment specification sheet is not stored in the repository (mitigated by verifying against the complete Phase 1–7 engineering rules and raw CSV data).
2. Locked 90-minute change request (`A6`, `A7`) remains unimplemented until unlocked in Phase 9.
3. Live headless browser automation / cross-viewport screenshot verification (`1920×1080`, `1440×900`, `1366×768`, `1024×768`) was not re-executed in Phase 8.
4. Isolated fresh-clone (`git clone` + `pip install` + `npm ci`) end-to-end execution was not performed in Phase 8.
5. `parent_peak_wset` (`~191 MiB`) measures Windows parent working set; subprocess RSS inside `ProcessPoolExecutor` workers was not summed separately.

---

## 14. Prioritized Corrective Action Plan

### P0 — Critical Assessment Blockers
- **None in implemented code/analytics.** *(Audit-scope note: keep `SPEC-DOC` absence documented unless the original external rubric sheet is supplied.)*

### P1 — Mandatory Pre-Submission Gaps
1. **Replace `README.md` Line 1 Placeholder:** Insert the official final assessment receipt on line 1 of `README.md` before final submission.
2. **Execute Locked Change Request (`A6`, `A7`):** Apply the unlocked rule changes in Phase 9 using `src/config.py`, re-run `src.analytics`, `verify_independent.py`, `pytest`, and verify UI/API outputs.

### P2 — Non-Blocking Quality & Reproducibility Improvements
1. **Align `README.md` Sections 1, 2, 3, and 12 with `NIGHTWATCH`:** Update Executive Summary, Section 2 preview, and Section 3 Mermaid diagram to reflect `NIGHTWATCH` (`React + TypeScript + FastAPI`) as primary while clearly marking `app.py` (`v1.0-streamlit`) as the preserved fallback.
2. **Preserve Both Runs in `src/ingest.py --benchmark`:** On `--benchmark`, reset once before the `1`-worker pass and run the `4`-worker pass with `reset=False` (or `--keep-history`), or benchmark on a separate DB without wiping prior `ingest_runs`, so `GET /api/pipeline/health` always exposes side-by-side `1w` vs `4w` history.
3. **Surface Cell-Detail Fetch Errors in `SleepingCellsPage.tsx`:** Set an inline error state inside the `getSleepingCellDetail` `catch` block (`lines 92–93`) so transient backend failures show feedback instead of silently keeping old data.
4. **Expand Edge-Case Tests (`tests/`):** Add unit/API tests for equal-`ingest_seq` ties, negative/out-of-range PRB rejection, post-decommissioning incident edge behavior, `11`- vs `12`-interval sleeping boundary, `< 50%` Day-1 coverage cutoff, and `/api/incidents` range/duration `HTTP 400` validation.
5. **Sanitize `/api/health` Payload:** Return boolean readiness + `clean_readings` without exposing internal `cache_token` or filesystem path details in JSON.

### P3 — Optional Enhancements
1. Run an automated browser verification pass (Playwright / Chrome DevTools) across `1920×1080`, `1440×900`, `1366×768`, and `1024×768` against live Vite + FastAPI.
2. Execute a clean-clone smoke test (`git clone` in a fresh directory) and optional `pytest-cov` measurement before final handoff.

---

## 15. Final Submission Readiness Verdict

- **Pipeline, Analytics Engine, Independent Verification, FastAPI Backend, React Frontend, and Streamlit Fallback:** **VERIFIED & READY** for Phase 9 (`A1`–`A5` invariant, `25/25` pytest pass, `12/12` independent CSV checks pass, `14/14` live API routes `200 OK`, `5/5` Streamlit views pass `AppTest`, `0` TS/Vite build errors).
- **Final Assessment Submission Status:** **HOLD FOR TWO REQUIRED ACTIONS BEFORE FINAL TURN-IN** — (1) apply and re-verify the **Phase 9 locked change request** (`A6`/`A7`), and (2) replace line 1 of `README.md` with the **final assessment receipt** (plus optional `P2` README/benchmark polish).

