# uzair-pm25-pilot

UzAir: Predicting Modelled PM2.5 from Weather in Uzbek Cities (UDE5014CM CW2)

A seven-day exploratory pilot (approved 2026-10-28, assessed collection from
2 November 2026). It collects weather (Open-Meteo forecast API) and modelled
PM2.5 and related pollutants (Open-Meteo air-quality API, CAMS global domain)
for eight Uzbek cities into a local SQLite database, with validation,
provenance and an audit trail. The target is the API's later modelled PM2.5
estimate, not a measured concentration or a health-safety judgement.

## Status

Implemented: data collection, validation, provenance, SQLite storage, monitoring, stakeholder queries, assessed-snapshot verification, the CP3 statistical analysis pipeline, and the CP4 application (FastAPI service, dashboard, collect-now and advisory view).

**Status (2026-12-03):** CP1, CP2 and CP3 are complete. The CP4 application implementation is complete. It has been checked in a cloud environment, and the full automated test suite passed on the author's Windows machine: **399 passed in 174.83 seconds**.

The CP3 model selection, final fit and freeze, single retrospective held-out evaluation, post-test inference and full-window EDA are complete. The freeze is recorded by `late-freeze-20261125-0954`; the held-out evaluation must not be rerun.

The CP4 application was developed on the `cp4-app` branch and merged into `main` (`067a717`). It is documented in `docs/checkpoints/cp4.md` and Decisions 0013, 0014 and 0015. The CP4 submission tag is `cp4-submission` (`f3615adc8914e433bf4ee66fb395497fce23daf0`); the clean-checkout record is `docs/checkpoints/cp4-clean-checkout-2026-12-03.txt` and a live collect-now record is `docs/checkpoints/cp4-live-demo-2026-12-07.txt`. All checkpoint hashes are in `docs/checkpoints/evidence-register.md`.

**Official submission deadline:** 14 December 2026, as stated in the LMS. There are no separate submission deadlines for CP1, CP2, CP3 or CP4. All checkpoints and their supporting evidence are submitted together as part of the complete project.

## Requirements

Python 3.10 or newer (developed on 3.12, Windows). Internet access for live
collection and for the CP4 collect-now button; the tests use fake responses and need no network.
The CP4 application needs the extra packages in `requirements-app.txt` (no API key or account).

## Clean install (Windows)

```cmd
git clone https://github.com/fotimanurmaxatova/uzair-pm25-pilot.git
cd uzair-pm25-pilot
python -m venv .venv
.venv\Scripts\activate
python -m pip install -e .
python -m pip install pytest
python -m pip install -r requirements.txt
python -m pip install -r requirements-app.txt
```

## Clean install (Linux/macOS)

```bash
git clone https://github.com/fotimanurmaxatova/uzair-pm25-pilot.git
cd uzair-pm25-pilot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m pip install pytest
python -m pip install -r requirements.txt
python -m pip install -r requirements-app.txt
```

## Run the tests

```cmd
python -m pytest -v
```

Expected: all tests pass (the CP4 application tests need `requirements-app.txt`). The test suite is maintained as the project evolves.

## Collect and read back

```cmd
python -m uzair.cli collect
python -m uzair.cli latest
python -m uzair.cli latest -n 16
python -m uzair.cli provenance -n 2   # runs, HTTP status, latency, retries, hashes, collector version
python -m uzair.cli verify            # recompute SHA-256 of every stored raw response
python -m uzair.cli status            # row and run counts by pilot flag
```

- `collect` polls all eight cities once (weather + air quality). The database
  `data/uzair.db` is created automatically from `migrations/`.
- By default rows are development data (`is_pilot=1`). Assessed collection
  needs the explicit flag `--assessed` (`is_pilot=0`).
- `--scheduled` marks the run as scheduled (`acquisition_mode='scheduled'`);
  without it the run is `manual`.
- `--db data/dev.db` keeps a run in a separate database file. `--assessed` writes to
  `data/assessed.db` by default, so assessed and development data never share a database.
- `--assessed` is refused (exit code 2, nothing written) outside 2 Nov 00:00 to 9 Nov 00:00
  Asia/Tashkent, without `--scheduled`, or when `src/` or `migrations/` have uncommitted
  changes (decision 0007).

## Scheduled collection (Windows Task Scheduler)

Development (rows flagged `is_pilot=1`, database `data/uzair.db`):

```cmd
schtasks /create /tn "UzAir-dev-collect" /tr "<repo path>\scripts\run_collect.bat" /sc hourly /mo 1 /st 00:05 /f
```

Assessed (2 Nov 00:05 to 8 Nov 23:05, 168 hourly runs, database `data/assessed.db`):
delete the development task first, then run
`powershell -ExecutionPolicy Bypass -File scripts\register_assessed_task.ps1`.
The task runs `scripts/run_collect_assessed.bat` and appends to `logs/assessed.log`.
The computer must stay on, awake and set to Tashkent time; missed hours remain gaps
(no catch-up run, no back-filling).

## How the data is handled

- Requests ask explicitly for `wind_speed_unit=ms`, `timeformat=unixtime` and
  `timezone=GMT`; the response unit is checked (km/h is rejected).
- Valid time (`observation_hour_utc`, `weather_time_utc`) and receipt time
  (`collected_at_utc`) are stored separately. All times are UTC (ISO 8601).
- The original response body and its SHA-256 are stored unchanged in
  `raw_responses`; every request is logged in `collection_runs`.
- Invalid responses go to `quarantine` with a reason code instead of
  `observations`. Duplicates (same city and valid time) are rejected, never
  overwritten.
- Transient failures (timeouts, HTTP 429/5xx) are retried with exponential
  backoff (2, 4, 8 s); other 4xx errors are not retried.
- CAMS global is natively three-hourly, so hourly polling does not create
  independent hourly measurements. `is_native_step=1` marks valid times on
  3-hourly UTC boundaries. Native three-hourly rows are the primary analysis;
  all eligible hourly rows are a labelled sensitivity analysis (see
  `docs/protocol/analysis-protocol.md`).

## Monitoring and data quality

The monitoring tools provide read-only reports against the assessed SQLite
snapshot. They do not modify the source database.

Run coverage and forecast-eligibility reporting:

```cmd
python -m monitoring.coverage --db snapshots\assessed_snapshot.db
```

Verify raw-response hashes inside the snapshot:

```cmd
python -m uzair.cli --db snapshots\assessed_snapshot.db verify
```

Run the post-collection quality audit:

```cmd
python -m monitoring.audit --db snapshots\assessed_snapshot.db
```

Run all six stakeholder queries (daily coverage, hourly completeness,
request outcomes, quarantine, API latency and failures):

```cmd
python -m monitoring.queries --db snapshots\assessed_snapshot.db
```

Run one stakeholder query, for example request outcomes:

```cmd
python -m monitoring.queries --db snapshots\assessed_snapshot.db --query outcomes
```

Prepare analysis-ready rows:

```cmd
python -m monitoring.prepare --db snapshots\assessed_snapshot.db --out derived\analysis_rows.csv
```

This preparation step writes a derived CSV file; it does not modify the
assessed database. The resulting file is an input to the subsequent analysis
stage.

The CSV contains every valid assessed row, including the test period. Only
counts are printed on screen, and under decision 0009 the file is not opened
or analysed before the late model freeze.

### Assessed snapshot

The versioned `snapshots/` directory contains:

- `assessed_snapshot.db` — SQLite online-backup copy of the assessed database, including raw response bodies.
- `MANIFEST.json` — creation time, source database name, row counts, raw-response hash-check result and SHA-256 hashes of the snapshot files.
- `ATTRIBUTION.md` — attribution statement for the redistributed data.
- `cities.csv`, `collector_versions.csv`, `collection_runs.csv`, `observations.csv` and `quarantine.csv` — CSV exports of the corresponding database tables.
- `collection_log.txt` — copy of the assessed collection log.

Raw response bodies are retained inside the SQLite database and are not exported into a separate CSV file. The snapshot creation process verifies all stored raw-response hashes before writing the snapshot.

To create or refresh a snapshot from the original assessed database (maintainer operation; requires access to the collection machine's files):

```cmd
python -m monitoring.snapshot --db C:\UzAir_collect\data\assessed.db --log C:\UzAir_collect\logs\assessed.log --out snapshots
```

The snapshot is redistributed under CC BY 4.0. See [Data sources and attribution](#data-sources-and-attribution) and `snapshots/ATTRIBUTION.md` for attribution details.

### Assessed snapshot quality summary

Coverage report generated on 11 November 2026:

- 1,311 valid primary rows out of 1,344 possible (97.5%).
- 163 complete polls, 1 partial poll, 2 failed polls and 2 missed polls.
- 302/336 usable hourly test pairs and 88/112 native 3-hourly test pairs.

Post-collection audit:

- No stale rows, large hourly PM2.5 jumps or location-echo mismatches.
- No shared grid cells between cities for either endpoint.
- No city pair met the 50% identical-value similarity threshold.

These are results for the versioned assessed snapshot, not guarantees about future collections. API latency measures the final HTTP attempt; it excludes earlier retries and backoff delays.

## CP3 analysis pipeline (decisions 0009–0012)

All CP3 analysis commands use the versioned assessed snapshot by default. The analysis sequence is guarded to preserve the held-out test period.

### 1. Pre-selection integrity check

Run the dry-run checks before model selection:

```cmd
python -m analysis.integrity
```

This command checks repository and snapshot integrity and creates no files. Resolve any reported issue before continuing.

### 2. Development-period model selection

```cmd
python -m analysis.selection
```

The command creates a numbered run directory under `results/selection/` (for example, `run-001`). Commit the completed selection output before running the freeze step.

### 3. Final fit and freeze

```cmd
python -m analysis.freeze
```

The command uses the assessed snapshot and selection results by default. It writes freeze artefacts and a manifest under `results/freeze/`. Commit these outputs, then create the annotated `late-freeze` tag for the completed freeze.

### 4. Between the freeze tag and the first test evaluation

Before the first evaluation, commits after the freeze tag may change only `results/`, `docs/`, `README.md` and `.gitignore`. Do not commit code or configuration changes in this interval.

### 5. Single held-out test evaluation

```cmd
python -m analysis.evaluate
```

The first evaluation creates `results/evaluation/FIRST_TEST_EVALUATION.json` before loading test rows. A failure after this marker is created still spends the first evaluation. Commit the evaluation output.

Subsequent evaluation runs must use:

```cmd
python -m analysis.evaluate --post-test
```

Post-test outputs are labelled separately. The post-test guard prevents changes to frozen analysis code, configuration, selection and freeze artefacts.

### 6. Inference and exploratory analysis

Q1–Q4 inference is run after the single test evaluation:

```cmd
python -m analysis.inference
```

Pre-freeze EDA uses only rows received before the final-fit cutoff:

```cmd
python -m analysis.eda --mode pre_freeze
```

Full-window EDA, including the test period, is allowed only after the first test evaluation:

```cmd
python -m analysis.eda --mode full
```

Commit generated outputs under `results/` and retain the distinction between pre-freeze and post-evaluation analysis.

## CP4 application (decisions 0013 and 0014)

### Run the app

A FastAPI service with a server-rendered dashboard. It reads the assessed CP3 snapshot read-only, collects new
live demonstration data on request, and shows an advisory view. No API key, account, Docker or authentication
is needed.

Install and run (Windows CMD, from the repository root with the virtual environment active):

```cmd
pip install -r requirements-app.txt
python -m uvicorn app.main:app
```

Open http://127.0.0.1:8000/ . On Linux/macOS use the same commands. Stop the server with Ctrl+C.

What it does:

- **Dashboard (`/`):** advisory table, six-hour forecasts, collection health, descriptive statistics, Rule A and
  Rule B outcomes and Q1-Q4 results, shown through 20 assessed inline-SVG charts, increasing to 22 when the two separate live-demo charts are available in four sections:
  collection and data quality, exploration of the assessed data, statistical results, and forecast models. Every chart
  states n and its source and has a table view (Decision 0015).
- **Collect now:** the button (or `POST /api/collect-now`) polls the eight cities once through the frozen
  collector and stores the records in `data/live.db` as pilot, manual rows labelled "Live demo — not assessed".
  It reports the outcome per city (stored, failed, quarantined, duplicate). A second request while one is
  running returns 409; all cities failing returns 502. It waits for the poll to finish, so with a poor network
  it can take minutes. `data/live.db` is created automatically, is not committed (`data/*.db` is ignored) and
  never enters CP3 analysis.
- **Advisory:** the default value per city is the latest observed modelled PM2.5 (the persistence baseline).
  The two frozen model forecasts are shown separately under the label "Experimental. Retrospective two-day
  holdout of 88 forecasts; not evidence of operational skill." The "research-threshold flag" uses 35 µg/m³
  (25 and 50 as sensitivity values); it is not a health or safety limit.
- **Stale data:** data age is calculated from the observation valid time. Data older than 2 hours is marked
  "Stale"; a city with no live row is shown as stale. A forecast needs a model-grid (three-hourly UTC) origin
  and exact t-3 h and t-6 h rows, so on a new `data/live.db` forecasts are "Unavailable" with a reason until
  enough rows exist. If a frozen model file does not match its recorded SHA-256, the advisory shows
  "Model unavailable".
- **Attribution and disclaimer** appear on every page and API response.

JSON endpoints: `/api/health`, `/api/observations/latest?source=live|assessed&limit=N`, `/api/advisory`,
`/api/coverage`, `/api/results`, `/api/descriptive`, and `POST /api/collect-now`. Interactive API documentation
is served at `/docs`.

To add live rows from the command line instead of the button (manual pilot rows, same database):

```cmd
python -m uzair.cli --db data\live.db collect
```

Do not use `--assessed` for the live database; the assessed window closed on 8 November 2026.

Stakeholder-value measures V1-V4 (mocked HTTP, no network) are regenerated with:

```cmd
python -m tools.measure_value
```

This rewrites `results/cp4/value_measures.json` and its `.sha256`; V1 timings differ slightly between runs.
Validate the whole project with `python -m pytest -q`. The post-test guard (`python -m analysis.evaluate --post-test`)
writes into the repository, so run it only in a throwaway copy (see `docs/checkpoints/cp4.md`).

## Data sources and attribution

- Weather and air-quality data:
  [Weather data by Open-Meteo.com](https://open-meteo.com/), licensed
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The data snapshot
  stored in this repository is redistributed under the same licence. Raw values
  are stored unchanged; derived values are labelled as derived.
- Weather: Open-Meteo Forecast API with `models=best_match`. The underlying
  weather model may depend on location; see the
  [Open-Meteo documentation](https://open-meteo.com/en/docs).
- Air quality: Open-Meteo Air Quality API with the `cams_global` domain. The
  underlying forecasts come from the Copernicus Atmosphere Monitoring Service
  (CAMS global atmospheric composition forecasts); see the
  [Open-Meteo Air Quality API documentation](https://open-meteo.com/en/docs/air-quality-api).
- Request volume: about 384 requests per day (8 cities x 2 endpoints x 24
  runs), at most 1,536 per day with maximum retries, below the free-API limits
  (see `docs/decisions/0006-data-licence-and-rate-limits.md`). This assumes the
  scheduler is configured and running.
- Attribution: the dashboard footer carries the wording and links required by
  decision 0006 section 4 (Open-Meteo, CAMS Global with DOI 10.24381/04a0b097,
  CC BY 4.0); a test checks it. The report and figures repeat it.
- City coordinates: reference table, see
  `docs/decisions/0005-city-coordinates.md`.

## Project structure

```text
src/uzair/        collector, validation, database, queries, CLI
analysis/         CP3: guarded data layer, selection, freeze, single test evaluation, Q1-Q4 inference, EDA
app/              CP4: FastAPI service, dashboard, collect-now, advisory (never imported by the packages above)
tools/            CP4: value-measure script (V1-V4)
migrations/       SQL schema and city seed (applied in order)
scripts/          scheduler script
tests/            automated tests; tests/fixtures/ holds fake API responses
docs/decisions/   decision records
docs/approval/    written approval record
docs/protocol/    analysis protocol fixed before assessed collection (class hours, features, rules)
docs/baseline/    manual baseline for value measures V1 to V3
docs/checkpoints/ checkpoint specifications and evidence register
docs/incidents/   incident records for the assessed collection
docs/coverage/    coverage, audit and query reports
docs/ai/          AI-use log
data/, logs/      databases and logs (not committed)
monitoring/       coverage, audit, stakeholder queries, preparation, snapshot
snapshots/        assessed SQLite snapshot, CSV exports, manifest and attribution
derived/          generated analysis-ready data (not committed)
results/          selection runs, freeze artefacts, evaluation, inference and EDA outputs (committed)
```

## Documentation

- `docs/decisions/` (API parameters, time alignment, weather model, city
  coordinates, data licence and rate limits, assessed-collection controls,
  operating the assessed collection, late model freeze, CP4 scope 0013 and
  implementation notes 0014)
- `docs/approval/approval-record.md`
- `docs/incidents/`
- `docs/coverage/`
- `docs/protocol/analysis-protocol.md`
- `docs/checkpoints/cp4.md` (CP4 report) and `docs/checkpoints/evidence-register.md`
- `docs/ai/ai-log.md`

## Scope and limits

Seven days, eight cities, exploratory screening only; weekend-only test after
weekday training. Results do not establish a causal weather effect or general
forecasting performance.
