# Checkpoint 4: Integrated data-producing system

**Tag:** `cp4-submission` (annotated; created after the clean-checkout run, see below)  
**Full commit hash:** Recorded in `docs/checkpoints/evidence-register.md` in a commit made after the tag (a commit cannot contain its own hash).  
**Issues:** CP4 issues #28–#35 (closed with links to this report); #7 remains open by decision.  
**Decisions:** 0013 (scope; first committed after the first application commit, see its record correction), 0014 (implementation notes, including the use of the frozen row derivation); 0006 section 4 (attribution).  
**Application commits on `cp4-app`:** `b3d1d85` (app, read API, collect-now, advisory, dashboard), `c44f527` (application tests), `d7333b5` (value measures V1–V4), `1540795` (dashboard charts and exploration). Documentation commit: recorded in the evidence register.
**Frozen CP1–CP3 state:** collector `0726522`; `cp3-submission` `49d555beb284f4e2bbc67791b23d26c5efb1e393`; model freeze `late-freeze-20261125-0954`. None of it was changed.

**Dates.** The Module Leader confirmed that checkpoints have no separate deadlines and that checkpoint hashes and evidence are submitted with the final report (`docs/approval/approval-record.md`, email of 2026-10-28). The official final project submission deadline is **14 December 2026**, as stated in the LMS. All four checkpoints are submitted together as part of the complete project. The dates in Decision 0013 section 10 are personal development targets only; they are not official deadlines.

## Value statement

This component enables the university student support and campus safety office to see the latest modelled PM2.5 and weather for eight Uzbek cities, with data age, a research-threshold flag and clearly labelled experimental forecasts, in one dashboard, by collecting, validating and storing new Open-Meteo records on request and presenting them next to the committed CP3 evidence, resulting in a descriptive view and a screening conclusion (Rule A "No support", Rule B "Not promising") that previously took manual spreadsheet work.

Measured against the manual baseline (`docs/baseline/manual-baseline.md`, one attempt, five cities):

| Measure | Manual baseline | CP4 achieved | Limitation |
|---|---|---|---|
| V1 Time | 87.14 s for ten entries | Median 38.5 ms, 95th percentile 87.0 ms, maximum 1.06 s (values from the committed `results/cp4/value_measures.json`; the earlier 17.5 / 28.0 / 33.3 ms figures came from a run that was not committed) from a city's last API response to its record appearing in `GET /api/observations/latest` (240 measurements, 30 mocked collect-now runs) | Processing only, network excluded, mocked responses; timing boundaries differ from the manual baseline, so the comparison is indicative, not equivalent (Decision 0014 section 3) |
| V2 Errors | 1 wrong entry in 10 (10%) | 23 of 23 seeded invalid inputs caught (100%); 5 of 5 valid boundary controls accepted; assessed collection: 0 quarantined records among 1,311 valid rows | Seeded and assessed denominators differ and are not like-for-like; stale-timestamp and location-echo checks are audited after collection (Decision 0008), not by the frozen collector |
| V3 Steps | 30 manual spreadsheet steps (2 columns × 5 statistics × 3 actions) | 0 manual analysis steps; 1 navigation step (open `/`); table lists n, mean, median, SD, min and max for PM2.5, wind speed and relative humidity (n = 424 each) | Descriptive only, pooled over eight cities that are not independent; includes the held-out weekend and is labelled so |
| V4 Forecast error | Persistence RMSE 8.8687 µg/m³ on 88 held-out pairs | Full model 8.12 (skill +8.4%, indicative 95% block-bootstrap interval −0.24 to +0.31); no-weather model 7.37 (skill +16.9%, interval −0.14 to +0.44) | Exploratory two-day holdout; intervals include zero; Rule B returned "Not promising" and "Weather adds information: no"; "best by test RMSE" (no-weather) is descriptive only |

Source of V1–V4: `results/cp4/value_measures.json` (checksum `results/cp4/value_measures.sha256`), produced by `python -m tools.measure_value`. V1 timings vary slightly between runs; the committed file is the record.

## What this checkpoint covers (brief: integrated system)

| Requirement | Evidence |
|---|---|
| Data collection and database | Frozen collector (`src/uzair/collector.py`) driven by `POST /api/collect-now` (`app/collect.py`); live rows in `data/live.db` (pilot, manual), separate from `snapshots/assessed_snapshot.db`, which is opened read-only (`mode=ro`) |
| Pipeline and frozen models | `app/forecast.py` loads the two frozen models only after their SHA-256 matches `results/freeze/freeze_manifest.json`; reproduces the 88 committed predictions within 1e-9; no refit or retuning (Decisions 0013 section 4, 0014 section 1) |
| Application and dashboard | `app/main.py`, `app/dashboard.py`, `app/charts.py`, `app/explore.py`, `app/templates/dashboard.html`; JSON API and server-rendered page |
| Advisory view | `app/advisory.py`: default value is the latest observed value (persistence); forecasts in a separate experimental block; research-threshold flag 35 (25/50 sensitivity); Stale after 2 h; "Unavailable" and "Model unavailable" states |
| Attribution and disclaimer | On every response and page; footer carries the Decision 0006 section 4 wording and links; tests in `tests/test_app_read_api.py`, `tests/test_app_advisory.py`, `tests/test_app_boundaries.py` |
| CP3 results shown, not recomputed | `/api/results` equals the committed JSON (test); dashboard shows Rule A "No support", Rule B "Not promising" |
| Stakeholder value measures | `tools/measure_value.py`, `tests/test_cp4_value.py`, `results/cp4/` |
| Architecture boundaries | `tests/test_app_boundaries.py`: `analysis/`, `monitoring/`, `src/` never import `app`; `derive_rows` has only the documented callers; production forecasts read the live partition only |
| Frozen CP3 safeguards preserved | `python -m analysis.evaluate --post-test` passes in a throwaway copy after the CP4 commits; no change under `analysis/`, `monitoring/`, `src/`, `migrations/`, `requirements.txt`, `results/selection/`, `results/freeze/` |

## Independent test specification

- **Purpose:** show that a new genuine record can be collected, validated, stored with provenance, shown on the dashboard and used by the advisory view, that invalid input is rejected or reported, and that the CP3 evidence and its safeguards are unchanged.
- **Inputs:** mocked Open-Meteo responses in `tests/fixtures/` (tests, no network); the committed assessed snapshot and `results/`; live Open-Meteo responses for the manual demonstration.
- **Expected outputs:** a collect-now response with eight per-city outcomes; new rows visible in `GET /api/observations/latest?source=live`, `/api/health`, `/api/advisory` and on `/`; HTTP 409 for an overlapping request; HTTP 422 for invalid input; the fixed wording, attribution and disclaimer on every response; an unchanged assessed-snapshot SHA-256.

### Commands (clean checkout, Windows CMD)

```cmd
git clone https://github.com/fotimanurmaxatova/uzair-pm25-pilot.git
cd uzair-pm25-pilot
git checkout cp4-submission
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-app.txt
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m uzair.cli --db snapshots\assessed_snapshot.db verify
.venv\Scripts\python.exe -m tools.measure_value --out %TEMP%\value_measures.json
.venv\Scripts\python.exe -m uvicorn app.main:app
```

Linux/macOS: the same with `python3`, `.venv/bin/python` and `/` path separators.


### Post-test guard in a throwaway copy (Windows CMD)

`evaluate --post-test` writes into the repository, so it is run only in a copy:

```cmd
cd ..
git clone uzair-pm25-pilot uzair-guardcheck
cd uzair-guardcheck
git checkout cp4-app
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-post-test.txt -r requirements-app.txt
.venv\Scripts\python.exe -m analysis.evaluate --post-test
```

Expected: the guard passes and the evaluation completes (88 eligible pairs; full RMSE 8.1223, no-weather 7.3725, persistence 8.8687). Delete the copy afterwards.

### Acceptance criteria

1. The full automated suite passes (`python -m pytest -q`).
2. A valid collect-now request creates records visible through the API and the dashboard; the live database holds only pilot/manual rows.
3. Invalid input returns 422; duplicates, HTTP 500 followed by success, timeouts, partial failures, quarantine and an overlapping request (409) behave as in Decision 0013 section 3.
4. The assessed snapshot SHA-256 is unchanged after the tests and after a collect-now request; the snapshot is opened read-only.
5. Attribution, disclaimer, the experimental label, the research-threshold wording and the Stale marker are present; the banned words ("safe", "unsafe", "dangerous", "healthy") are not used for values, cities or forecasts.
6. A model hash mismatch gives "Model unavailable"; a missing exact-time lag gives "Unavailable" with a reason; a future value does not change an earlier forecast.
7. `python -m analysis.evaluate --post-test` passes in a throwaway copy of the final commit.
8. No change to frozen CP3 code, selection or freeze outputs, Rule A or Rule B.

## Actual results

| Verification | Actual result |
|---|---|
| Full automated suite (author's Windows machine) | **399 passed in 174.83 seconds**; Python 3.12, Windows, after Decision 0015 dashboard changes |
| Full automated suite (cloud verification) | **399 passed** after the chart dashboard (Decision 0015) |
| New CP4 boundary tests | 6 tests; all passed as part of the full test suite |
| Post-test guard in a throwaway copy | Passed on final commit `1540795` in clean clone `uzair-guardcheck-final`; 88 eligible pairs; full RMSE 8.1223, no-weather 7.3725, persistence 8.8687; Rule B promising=false; weather_adds_information=false. Output: `results/post_test/20261202T205316Z` |
| Manual dashboard check | Page renders with attribution, disclaimer, 20 assessed charts and table views; two additional live-demo charts appear when live data is available |
| Live collect-now (author) | All eight cities have live records; live charts display latest-by-city values and the trend from two valid times |
| Assessed snapshot | SHA-256 unchanged by the test suite and by collect-now, as verified by tests |
| Clean checkout | `docs/checkpoints/cp4-clean-checkout-2026-12-03.txt`: 399 passed, 1 warning in 196.93 seconds; annotated tag `cp4-submission`, commit `f3615adc8914e433bf4ee66fb395497fce23daf0` |

## Substantive change since Checkpoint 3

Checkpoint 3 produced the statistical evidence and the frozen models. Checkpoint 4 adds the integrated, runnable system around them: `app/` (FastAPI service, dashboard, collect-now, advisory), `requirements-app.txt`, `tools/measure_value.py`, `results/cp4/`, eight application test files, Decisions 0013 and 0014, and the README run instructions. No file in `analysis/`, `monitoring/`, `src/` or `migrations/` changed, and no CP3 result was recomputed.

## Failures, deviations and corrections (traceability evidence)

- **`derive_rows` docstring.** `app/forecast.py` calls the function that `analysis/data.py` documents as callable only by the evaluation and post-test modules. This was identified during review of the implementation, discussed before acceptance and recorded as an approved exception with safeguards in Decision 0014 section 1. The docstring itself is unchanged because `analysis/` is protected.
- **Live collection depends on the network.** With no network the frozen collector's timeouts and retries make collect-now take minutes before returning 502 (Decision 0014 section 3 item 6). It was not changed.
- **V1 boundary.** Decision 0013 defines V1 from the stored receipt time; the measurement uses the response-received moment because the stored time has one-second resolution (Decision 0014 section 3 item 1).
- **Attribution footer.** Decision 0006 requires the CAMS DOI and links on the dashboard; the first dashboard version showed only the fixed statements of Decision 0013. The footer and a test were added in the documentation commit.
- **Local drafts.** Earlier local drafts of `app/database.py`, `app/models.py` and `tests/test_app.py` were replaced by the consolidated structure; they were not committed.

## Limitations

- The live data are demonstration records, labelled "Live demo — not assessed", and not part of any CP3 result.
- Forecast skill is not demonstrated: Rule B returned "Not promising" on a two-day weekend holdout.
- The application has no authentication and is run locally; Docker, model refitting and retuning are out of scope.
- Descriptive statistics pool eight cities and include the held-out weekend; they are not inference.

## Live demonstration record (added 2026-12-07, after the `cp4-submission` tag)

A live collect-now run against the Open-Meteo APIs was recorded on 2026-12-07 (Windows, Python 3.12.6, fresh clone at commit `70780515b097b9b77accf17386607ef967cb9f86`): `docs/checkpoints/cp4-live-demo-2026-12-07.txt`.

- First `POST /api/collect-now`: 8 of 8 cities stored, 0 failed, 0 quarantined (2 retries).
- The 8 new rows are returned by `GET /api/observations/latest?source=live` (`is_pilot=1`, `acquisition_mode=manual`, not stale) and appear in `/api/health` and `/api/advisory`. Tashkent (49.5 µg/m³) is at or above the 35 µg/m³ research threshold. Experimental forecasts are "unavailable: no stored row at exactly t-3 h", as expected for a new `data/live.db`.
- Second request in the same hour: 8 of 8 duplicates, no rows written.
- CLI read-back, provenance (HTTP status, retries, SHA-256, collector version) and hash verification: 32 raw responses, 0 mismatches.
- Assessed snapshot SHA-256 `9ff58bb40ffc09ed2a7ff929d7a2f6ecce85b12b9c5bcdf55ef427ae1693d6c2` before and after, matching `snapshots/MANIFEST.json`.

The label appears as `вЂ”` instead of an em dash because the Windows `curl | python -m json.tool` pipe decoded the UTF-8 output as cp1251. This is a recording artefact, not an application error; the file is kept unedited. This record was added after the checkpoint tag and does not change the `cp4-submission` commit.

## Issue-to-implementation traceability (added 2026-12-07)

The CP4 commits do not contain issue references. The table below links each CP4 issue to the commits, tests and evidence that implement and verify it. It was compiled after the tag from the Git history; it does not change any commit.

| Issue | Work item | Implementation commits | Verification | Status |
|---|---|---|---|---|
| #28 | Decision 0013: scope, data separation, advisory wording | `409c6cc` (first committed after `b3d1d85`; see the record correction in Decision 0013) | `tests/test_app_boundaries.py`; post-test guard in a throwaway copy | Closed; acceptance criterion 1 not met and disclosed |
| #29 | App skeleton, read endpoints, health and coverage | `b3d1d85` | `tests/test_app_read_api.py`, `tests/test_app_health_coverage.py` (`c44f527`) | Closed |
| #30 | `POST /api/collect-now` into `data/live.db` | `b3d1d85` | `tests/test_app_collect.py` (`c44f527`), including the end-to-end new-record test; live record `docs/checkpoints/cp4-live-demo-2026-12-07.txt` | Closed |
| #31 | Advisory and frozen-model forecast service | `b3d1d85` | `tests/test_app_advisory.py`, `tests/test_app_forecast.py` (`c44f527`) | Closed |
| #32 | Dashboard | `b3d1d85`, `1540795` | `tests/test_app_dashboard.py` (`c44f527`, `1540795`), `tests/test_app_charts.py` (`1540795`) | Closed |
| #33 | Automated tests and end-to-end new-record test | `c44f527`, `521a65d`, `1540795` | 386 tests at `521a65d`; 399 at `1540795` and in `docs/checkpoints/cp4-clean-checkout-2026-12-03.txt` | Closed |
| #34 | Stakeholder-value measures V1–V4 | `d7333b5` | `tests/test_cp4_value.py` (`c44f527`); `results/cp4/value_measures.json` | Closed |
| #35 | Checkpoint evidence, README and clean-checkout reproduction | `521a65d`, `b54920c`, `f3615ad`, `4e115c8` | `docs/checkpoints/cp4-clean-checkout-2026-12-03.txt`; tag `cp4-submission` | Closed |
| #7 | Final attribution | — | Attribution test in `tests/test_app_dashboard.py` | Open by decision |
