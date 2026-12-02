# 0014 - CP4 implementation notes: use of the frozen row derivation, definitions and clarifications

**Status:** Accepted 2026-12-03 00:01 (Asia/Tashkent) by the project author, recorded after the CP4 application commits `b3d1d85`, `c44f527` and `d7333b5` and before the CP4 checkpoint evidence is finalised. This decision records implementation choices that Decision 0013 left open or described more briefly. It does not change Decision 0013, any candidate, fold, cut-off, criterion, tie-break rule, Rule A or Rule B.

**Related:** Decisions 0006 (section 4), 0008, 0009, 0010, 0011 (section 8), 0012, 0013; issue #7 (remains open).

## Context

The CP4 application needs a forecast for each city from its live observations. A forecast needs the same derived features as the frozen CP3 models (exact valid-time lags at t-3 h and t-6 h, cyclical wind direction, pressure change, local-time terms). Re-implementing those derivations in `app/` would create a second, untested copy of the feature definitions and could silently differ from the frozen ones.

## 1. Use of `analysis.data.derive_rows` (the point that needs explicit approval)

1. `analysis/data.py` documents `derive_rows` as unguarded and says that only `analysis.evaluate` and the post-test modules may call it. The purpose of that restriction is to keep model selection and the freeze from loading rows without the receipt-time and test-period guards. Selection and freeze use the guarded `build` and `load_development`; their code and outputs are complete and frozen.
2. `app/forecast.py` calls `derive_rows` so that live forecasts use exactly the frozen feature definitions. This is a documented, approved exception to the docstring wording. It is not a change to the guards. The docstring cannot be edited because `analysis/` is a protected path (Decision 0013 section 1).
3. Safeguards, each covered by a test (`tests/test_app_boundaries.py`, `tests/test_app_forecast.py`, `tests/test_freeze.py`):
   - Outside `analysis/data.py` and `analysis/evaluate.py`, the only module that mentions `derive_rows` is `app/forecast.py`. Any new caller fails the test.
   - Selection and freeze code never reference `derive_rows` (existing test in `tests/test_freeze.py`).
   - The only production call that reads rows for forecasting passes `is_pilot=1`, i.e. `data/live.db`. The assessed partition (`is_pilot=0`) is read by the application only for display, coverage and descriptive statistics, and by tests that reproduce the 88 committed predictions.
   - No frozen model is refitted, retuned or replaced. Model files are loaded only after their SHA-256 matches `results/freeze/freeze_manifest.json`; a mismatch gives the "Model unavailable" state.
   - `analysis/`, `monitoring/`, `src/` never import `app` (test `test_core_packages_never_import_the_app`).
4. `fetch_raw` in `app/forecast.py` applies no CP3 receipt-time cut-off. This is deliberate: the cut-offs protect CP3 selection and evaluation. Live demonstration rows are never used in CP3 analysis (Decision 0013 section 2). The strict receipt rule for lag rows still holds in practice because a lag row is stored before the origin row.
5. The live forecast was reproduced against committed CP3 output as a spike check: applied to the assessed rows, the adapter reproduces all 88 committed test predictions of both models within 1e-9 (`test_adapter_reproduces_committed_test_predictions`).

## 2. Definitions

1. **Data age.** Age is calculated from the observation valid time (`observation_hour_utc`), the time the value describes, as Decision 0013 section 5 item 6 requires ("the actual relevant timestamp"). Data older than 2 hours by valid time is marked "Stale"; the boundary is exactly 2.0 h (not stale) versus above 2.0 h (stale). The receipt time (`collected_at_utc`) is stored with each record and returned by `GET /api/observations/latest`, but the stale rule does not use it. A forecast's age is the age of its origin row.
2. **Native grid.** Only origins whose valid time is on the native three-hourly UTC grid receive a model forecast (Decision 0013 section 4.3). If the latest stored observation is not on that grid, the forecast is "Unavailable" with the reason "no stored row on the native three-hourly UTC grid". A first forecast needs six hours of exact-time history (t, t-3 h, t-6 h), so a new `data/live.db` shows "Unavailable" forecasts until enough three-hourly rows exist.
3. **Default advisory value** remains the latest observed modelled value (persistence baseline). The two frozen model forecasts are shown separately, under the fixed label in Decision 0013 section 5.
4. **Research-threshold flag:** 35 µg/m³ primary; 25 and 50 µg/m³ sensitivity. The flag is not a health or safety limit.

## 3. Clarifications of Decision 0013

1. **V1 timing boundary.** Decision 0013 describes V1 from the stored receipt time. `collected_at_utc` has one-second resolution, so `tools/measure_value.py` instead times, per city, from the moment the mocked air-quality response is received to the moment the record is returned by `GET /api/observations/latest`. It measures processing only and excludes network time. The manual baseline (87.14 s for ten entries) has different boundaries, so the comparison is indicative only.
2. **V2 coverage.** Twenty-three seeded invalid inputs and five valid boundary controls are used. Stale-timestamp and location-echo checks are not applied by the frozen collector (Decision 0008 audits them after collection) and are therefore not in the seeded set.
3. **V3 evidence.** The dashboard shows descriptive statistics (n, mean, median, sample standard deviation, minimum, maximum) for PM2.5, wind speed and relative humidity, computed by read-only SQL over the assessed primary rows (scheduled, not pilot, native three-hourly: n = 424 per variable). These are descriptive and are not CP3 inference results. The rows include the held-out weekend; the table is labelled accordingly. The pooled rows come from eight cities and are not independent samples.
4. **V4 reporting.** The V4 output lists both frozen models. "Best by test RMSE" (no-weather) is descriptive only; Rule B and the frozen choice are unchanged.
5. **Attribution.** The dashboard footer carries the two fixed statements of Decision 0013 section 5, and in addition the CAMS statement with DOI, the source links and the no-endorsement sentence required by Decision 0006 section 4. The `best_match` setting is not presented as one fixed weather model.
6. **Collect-now is synchronous.** One request waits for all eight cities (about 16 API calls). With the network down, retries and timeouts (10 s, up to 3 retries, back-off 2/4/8 s) make a request take several minutes before the 502 response. This is the frozen collector's behaviour and is recorded as a limitation, not changed.
7. **Command-line polling for a demonstration.** `python -m uzair.cli --db data\live.db collect` stores manual pilot rows in `data/live.db`, consistent with Decision 0013. `--assessed` and `--scheduled` are not used for the live database.

## 4. Known limitations recorded

- The live database is demonstration data, labelled "Live demo — not assessed", and not part of any CP3 result.
- Forecast skill is not demonstrated: Rule B returned "Not promising" and the held-out evaluation covers two weekend days.
- The test client warns that Starlette prefers `httpx2`; the pinned `httpx` is left unchanged.
- No authentication, Docker deployment, model refitting or retuning is included (Decision 0013 section 9).
