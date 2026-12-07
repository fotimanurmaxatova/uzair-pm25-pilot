# 0013 - CP4 scope, data separation and advisory wording, fixed before any CP4 code

**Status:** Accepted 2026-11-30 20:05:41 (Asia/Tashkent, UTC+5). Accepted by the project author before any CP4 application code commit.

**Record note (added 2026-12-07):** This decision was first committed in `409c6cc` (2026-12-02 23:49:26 +0500), after the first CP4 application commit `b3d1d85` (2026-12-02 23:34:18 +0500). Acceptance criterion 1 was therefore not met in the Git history. See "Record correction" at the end of this file.

**Related:** Decisions 0007, 0009, 0010, 0011 (section 8), 0012; issue #7 (to remain open); CP4 issues #28–#35. Relevant Module Leader communications are retained as project evidence; they do not constitute approval of every technical choice in this decision.

## Context

CP1–CP3 are complete (`cp1-submission`, `cp2-submission`, `cp3-submission` -> `49d555beb284f4e2bbc67791b23d26c5efb1e393`; collector frozen at `0726522`; model freeze tag `late-freeze-20261125-0954`). CP4 is the integrated system: collection, database, pipeline, frozen models and an application with a dashboard and an advisory view, as described in approved proposal section 10.

The Module Leader stated that the checkpoints have no separate submission deadlines and that the complete project is submitted on 6 December 2026 (LMS time to be confirmed). The CP4 dates below are personal development targets, not official deadlines. Checkpoint hashes and evidence records accompany the final report.

**Update (2026-12-07):** The LMS gives **14 December 2026** as the official final submission deadline. The 6 December 2026 date in this decision was the date recorded when the decision was written; it is kept unchanged as part of the record and is superseded by the LMS date (see `docs/checkpoints/cp4.md`, "Dates").

This decision records the CP4 choices before any CP4 application code is committed. These choices do not depend on CP4 test results and do not change any candidate, fold, cut-off, criterion, tie-break rule, Rule A or Rule B.

## Choices

### 1. Code and dependencies

1. All new application code goes into a new top-level package `app/`. New application tests go into `tests/`.
2. Following the first test evaluation, every CP4 commit must comply with Decision 0011 section 8 and pass `python -m analysis.evaluate --post-test` in a clean throwaway copy of the repository. CP4 commits must not modify the protected paths rejected by that guard: `analysis/`, `monitoring/`, `requirements.txt`, `pyproject.toml`, `pytest.ini`, `results/selection/` or `results/freeze/`.
3. New application dependencies (FastAPI, uvicorn, Jinja2 and the HTTP test client) are pinned in a separate `requirements-app.txt`, following the project's post-test dependency practice. The existing `requirements.txt` is not changed.
4. `src/` and `migrations/` are not changed. The application uses the existing collector. Collector version `0726522` remains unchanged and is distinguished from the later CP4 application. Any collector defect is recorded in a new decision and is not silently fixed.
5. After every CP4 commit, `python -m analysis.evaluate --post-test` must pass in a clean throwaway copy. The throwaway run must not add generated output to the working tree.

### 2. Data separation

1. The assessed snapshot `snapshots/assessed_snapshot.db` is opened read-only by the application using SQLite URI `mode=ro`. No application endpoint writes to it. Tests verify that its SHA-256 remains unchanged after the test suite and after a collect-now request.
2. Collect-now writes only to a separate database, `data/live.db`, with `is_pilot=1` and `acquisition_mode='manual'`. These records are development and demonstration data. They are labelled **"Live demo — not assessed"** in API responses and on the dashboard. They are never copied into the assessed snapshot and never enter Q1–Q5, frozen models or reported CP3 results.
3. The application never uses `--assessed`. The assessed collection window closed on 8 November 2026. The existing guard is not bypassed.
4. `data/` remains untracked.

### 3. Collect-now behaviour

1. One collect-now request polls the eight configured cities once through the existing collector, retaining its existing timeouts, bounded retries, validation, quarantine and raw-response SHA-256 storage.
2. Receipt timestamps represent actual receipt times. Data is never backdated, and missed hours are never fabricated or filled.
3. A second collect-now request received while a collection is running returns HTTP 409 and does not start another poll. Overlapping collect-now runs are not permitted.
4. Collection results are reported per city:
   - successful collection is reported as successful;
   - a partial result reports each city's individual status and does not hide successful city results;
   - a timeout, exhausted HTTP 5xx retries or network failure is reported with a reason code for the affected city;
   - if all eight cities fail because of upstream or network errors, the request returns HTTP 502 with an overall reason code.

   Failed requests are recorded by the existing collector. A failed request does not create a valid observation. A failure for one city does not discard valid observations collected for other cities.
5. An observation hour already stored is reported as a duplicate. The existing stored observation is not changed.
6. Quarantined records are reported with their reason code and are not presented as valid observations.
7. The API does not claim that a collection succeeded merely because the request was accepted. It reports the actual per-city collection outcomes.

### 4. Prediction service — frozen models only

1. The two frozen primary models (`results/freeze/model_full.pkl` and `results/freeze/model_noweather.pkl`) and their required preprocessing artefacts are loaded only after their SHA-256 hashes match the corresponding entries in `results/freeze/freeze_manifest.json`. A mismatch prevents prediction. The advisory displays **"Model unavailable"**. No model is refitted, retuned or replaced.
2. Features are constructed for the same city and exact valid times. The required PM2.5 values are at the origin time, t−3 hours and t−6 hours. Weather and nitrogen dioxide features are taken from the origin row. The frozen CP3 feature and preprocessing definitions are reused read-only; CP4 does not fit or recalculate preprocessing statistics. The strict receipt-time eligibility rules in Decisions 0009, 0010 and 0012 apply.
3. Only origins on the native three-hourly UTC grid receive model forecasts. This follows the approved primary-analysis clarification.
4. If a required lag or feature row is missing, the forecast is reported as **"Unavailable"**, together with a reason. A different or later observation is never substituted for a missing exact-time row.
5. Every forecast includes:
   - `issued_at_utc`;
   - origin valid time;
   - target valid time (origin + 6 hours);
   - model identifier;
   - freeze tag.
6. A regression test changes a future value while keeping the prediction origin and eligible inputs unchanged, then verifies that the forecast does not change. No values after the origin may be used as prediction inputs.

### 5. Advisory wording

1. The default displayed value for each city is its latest observed, modelled PM2.5 value, representing the persistence baseline. This is because Rule B did not establish the full weather model as promising: its skill was approximately 8.4% against the 10% criterion, and the weather model did not demonstrate added information. Rule A found no support for the low-wind indicator.
2. The two frozen model forecasts appear separately from the default value, in a block labelled:

   **"Experimental. Retrospective two-day holdout of 88 forecasts; not evidence of operational skill."**

3. The classification is called **"research-threshold flag"**. The primary event threshold is 35 µg/m³; 25 and 50 µg/m³ are sensitivity thresholds, as specified in Decision 0010 item 20 and Decision 0012 section 38. These are research thresholds, not health or safety limits.
4. The words "safe", "unsafe", "dangerous" and "healthy" are not used to describe a value, city or forecast.
5. Every advisory response and page includes both statements:

   **"General information, not medical advice. The research threshold is not a safety limit."**

   **"Weather data by Open-Meteo.com (CC BY 4.0); air quality from CAMS Global via the Open-Meteo Air Quality API. Values are modelled grid-cell estimates, not station readings."**
6. Every displayed observation or forecast shows its data age. Data older than two hours is marked **"Stale"**. The age is calculated from the actual relevant timestamp; stale data is not presented as current.

### 6. Results shown on the dashboard

1. Q1–Q4 inference, model comparison, Rule A and Rule B outcomes, coverage and pair counts are read from committed files in `results/` and `snapshots/`.
2. The dashboard does not recompute, refit or re-estimate CP3 results.
3. Rule A is displayed as **"No support"**. Rule B is displayed as **"Not promising"**, with **"Weather adds information: no"**.
4. These findings retain their exploratory pilot-screening label and the late-freeze disclosure. They are not presented as causal, operational or health conclusions.
5. The dashboard distinguishes assessed CP3 evidence from CP4 live demonstration data.

### 7. Stakeholder-value measures

| Measure | Baseline | CP4 achieved measure | Measurement method and limitation |
|---|---|---|---|
| V1 — Time | Manual lookup of five city readings: 87.14 seconds (`docs/baseline/manual-baseline.md`) | Median seconds from stored receipt time of a valid observation to its appearance in `GET /api/observations/latest` | Measurement script over repeated collect-now calls with mocked responses. Processing time is measured separately from network time. The baseline and CP4 timing boundaries differ; the comparison is indicative, not directly equivalent. |
| V2 — Errors | One incorrect entry in ten manual entries (10%) | Share of seeded invalid inputs caught by tests, plus the actual quarantine rate in the assessed collection (0 of 1,311 observations) | Test suite and quarantine table. The seeded-test denominator and assessed-collection denominator are different; they are reported separately and not treated as a like-for-like comparison. |
| V3 — Steps | 30 manual spreadsheet steps to obtain descriptive statistics | Dashboard steps required for the equivalent descriptive view (target: zero) | Counting method and evidence are recorded in `docs/checkpoints/cp4.md`. |
| V4 — Forecast error | Persistence RMSE on the held-out period: 8.8687 | RMSE and indicative interval for the best frozen model, read from committed evaluation outputs | Reported as exploratory. The no-weather model's committed test RMSE and persistence comparison are used; the full weather model's result and Rule B outcome are shown separately. No new model selection is performed. |

### 8. Tests

At least 15 new automated tests are added. Tests use mocked HTTP responses stored in clearly separated fixtures and do not make network requests.

The test suite covers at least:

1. A valid collect-now request creates a new live observation visible through the API.
2. Invalid request input returns HTTP 422.
3. Boundary values: humidity 0 and 100; PM2.5 equal to 0; threshold values 34.9 and 35.0.
4. Duplicate observation hour is reported and the existing row remains unchanged.
5. HTTP 500 followed by a successful retry.
6. Timeout or exhausted retries are recorded as failed, with no valid observation created for the failed request.
7. Stale data is marked stale.
8. An overlapping collect-now request returns HTTP 409.
9. A model hash mismatch prevents prediction and produces the model-unavailable advisory state.
10. A missing exact-time lag produces an unavailable forecast with a reason.
11. Future values do not affect a forecast at an earlier origin.
12. The assessed snapshot SHA-256 is unchanged after the test suite.
13. The assessed snapshot is opened read-only.
14. Required advisory wording and data attribution are present.
15. The results endpoint matches the corresponding committed JSON.
16. Partial collection failures are reported per city without discarding successful city results.
17. The live database contains only CP4 pilot/manual collection records and is separate from the assessed snapshot.

### 9. Out of scope

Docker, authentication, a new model, model refitting, retuning, changes to frozen CP3 analysis, changes to Rule A or Rule B, and any use of `data/live.db` rows in CP3 analysis are out of scope.

Any later correction, addition or change to these fixed choices must be documented in a subsequent decision before implementation. Post-test work must continue to comply with Decisions 0011 and 0012.

### 10. Personal development targets — not deadlines

- Code and tests complete: 3 December 2026.
- CP4 evidence, `cp4-submission` tag and clean-checkout run: 4 December 2026.
- Final report: 5 December 2026.
- Final project submission: 6 December 2026 (LMS submission time to be confirmed).

These are personal development targets, not official checkpoint deadlines. The Module Leader's communication about the final submission date is retained as written project evidence and linked from `docs/checkpoints/cp4.md`.

## Acceptance criteria

1. This decision is explicitly accepted and committed before the first commit under `app/`.
2. Every choice above is implemented and covered by a test, or explicitly deferred in a later decision before the relevant implementation.
3. The assessed snapshot remains unchanged and read-only throughout CP4.
4. Live demonstration data remains isolated in `data/live.db` and is never used in CP3 analysis or reported CP3 results.
5. After the last CP4 commit, `python -m analysis.evaluate --post-test` passes in a clean throwaway copy of the repository.
6. Issue #7 remains open unless separately resolved through its own acceptance criteria.

## Record correction (added 2026-12-07)

**What the Git history shows.** The first commit containing this file is `409c6cc3ca14a6c8fd82b359bdf0121567d34f18` (2026-12-02 23:49:26 +0500, "Restore accepted CP4 decision 0013"). The first CP4 application commit is `b3d1d85e63330f9d4c5f45ba7d3d1f0da28319a9` (2026-12-02 23:34:18 +0500). Acceptance criterion 1 ("committed before the first commit under `app/`") is **not met**.

**What happened.** I wrote and accepted this decision locally on 2026-11-30 at 20:05:41, the time in the Status line, but I did not commit it. The uncommitted file was later deleted from my working copy. After the application commits I restored it from my saved local copy with the same content and committed it as `409c6cc`; "Restore" in the commit message refers to this. The text was not changed to match the implementation. Because the file was never committed before `409c6cc`, the 2026-11-30 acceptance time and the unchanged content are my own record; the Git history cannot confirm them.

**Effect.** The CP4 constraints in this decision (frozen paths, read-only assessed snapshot, separate `data/live.db`, advisory wording) are checked by tests (`tests/test_app_boundaries.py`, `tests/test_app_collect.py`) and by the post-test guard, not by the order of commits. The history was not rewritten; this note was added in a new commit.

**Lesson.** Decision records are now committed as soon as they are accepted, before any related implementation work.
