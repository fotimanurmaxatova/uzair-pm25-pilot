# Decision 0015: CP4 dashboard charts and the exploration layer

Status: accepted for CP4. Date: 2026-12-03.

## Context

The first CP4 dashboard was a set of tables with two small charts. The assessment rewards visible evidence of analysis, so the dashboard now shows 20 assessed charts, increasing to 22 when the two separate live-demo charts are available. Every chart has a table view.

## Decisions

1. **Read-only exploration layer.** `app/explore.py` reads the assessed snapshot with `mode=ro` and the committed JSON/CSV files in `results/`. It never writes, refits, retunes or changes a threshold, Rule A or Rule B.
2. **Charts reproduce committed CP3 numbers.** The within-city wind and humidity slopes, the class-hour share difference and the Q3 sensitivity runs are recomputed from the snapshot only to draw them; tests assert equality with the committed Q1, Q2, Q4 estimates (424, 424, 312 rows).
3. **No JavaScript chart library, no CDN.** Charts are inline SVG generated in `app/charts.py` (offline, testable, light and dark mode through CSS variables).
4. **Chart rules.** Bars start at zero; one hue for magnitude and a second hue only for the test or second series; a legend whenever two series appear; reference lines are direct-labelled; every figure states n and its source; every figure has a table view; labels are HTML-escaped.
5. **Live charts are separate.** Latest-by-city values and the live trend come from `data/live.db`, are labelled "Live demo — not assessed", and the trend appears only with at least two valid times.
6. **Wording.** Charts describe associations. The research threshold of 35 µg/m³ (25 and 50 as sensitivity lines) is not a safety limit. The held-out weekend is marked as a weekend-only test.
7. **Unchanged:** the frozen collector, CP3 analysis, models, results and the post-test guard (decision 0011 section 8).

## Consequences

Dashboard HTML grows to roughly 150 kB. New tests: `tests/test_app_charts.py` and updated `tests/test_app_dashboard.py`.
