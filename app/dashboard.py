"""Dashboard view-model (decisions 0013 sections 5-6 and 0015).  Pure functions over the dicts the JSON endpoints and
app.explore already return, so the page and the API cannot disagree.  Nothing here recomputes CP3 results: the
charts show committed numbers, or descriptive statistics that tests tie back to the committed Q1, Q2 and Q4."""
from html import escape

from analysis import cutoffs as cut
from app import charts as ch
from app.collect import reason_code
from app.config import THRESHOLD_PRIMARY, THRESHOLDS_SENSITIVITY

QUESTIONS = {
    "Q1": ("Wind speed, same hour (city fixed effects)", "µg/m³ per +1 m/s"),
    "Q2": ("Relative humidity, same hour", "µg/m³ per +10 percentage points"),
    "Q3": ("Wind speed, adjusted (β_wind, used by Rule A)", "µg/m³ per +1 m/s"),
    "Q4": ("High-PM2.5 share, class hours vs other hours (weekdays)", "percentage points"),
}
MODEL_LABELS = {"persistence": "Persistence (latest reading)", "noweather": "No-weather model",
                "full": "Full model (with weather)"}
MODEL_CLASS = {"persistence": "base", "noweather": "s2", "full": "s1"}      # the same colour for a model everywhere
SRC_SNAPSHOT = "snapshots/assessed_snapshot.db (read-only)"
SRC_EVAL = "results/evaluation/test_metrics.json"
NOT_INDEPENDENT = "pairs are not independent. Retrospective holdout, late freeze."
THRESHOLDS = (THRESHOLD_PRIMARY, *THRESHOLDS_SENSITIVITY)


def flag_label(flags):
    """'research-threshold flag' text: at or above 35 (primary); 25 and 50 are sensitivity thresholds."""
    p = flags["primary"]
    main = f"{'At or above' if p['at_or_above'] else 'Below'} {p['threshold']} µg/m³ (research threshold)"
    extra = ", ".join(f"{'≥' if s['at_or_above'] else '<'}{s['threshold']}" for s in flags["sensitivity"])
    return f"{main}; sensitivity: {extra}"


def _bar_chart(title, items, unit, caption, source, horizontal=True, vmax=None):
    """Kept for the unit tests: bars from zero with a value label on every bar."""
    return ch.bar(title, items, unit, caption, source, horizontal=horizontal, vmax=vmax)


def _date_label(day):
    return f"{int(day[8:])} {('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec').split()[int(day[5:7]) - 1]}"


# ---------------------------------------------------------------- model section

def model_chart(results):
    m = results["metrics"]
    order = ["persistence", "noweather", "full"]
    items = [(MODEL_LABELS[k], m[k]["rmse"], MODEL_CLASS[k]) for k in order]
    n = m["persistence"]["n"]
    fig = ch.bar("Held-out RMSE by model", items, "RMSE, µg/m³ (lower is better)",
                 f"n = {n} eligible native three-hourly forecast pairs (of {results['pairs']['maximum_pairs']} "
                 f"possible); {NOT_INDEPENDENT}", SRC_EVAL)
    fig["table"] = {"head": ["Model", "RMSE", "MAE", "Skill vs persistence"],
                    "rows": [[MODEL_LABELS[k], f"{m[k]['rmse']:.2f}", f"{m[k]['mae']:.2f}",
                              f"{m[k]['skill_vs_persistence'] * 100:+.1f}%"] for k in order]}
    return fig


def skill_chart(x):
    sk = x["bootstrap"]["skill"]
    items = [(MODEL_LABELS[k], sk[k]["skill"], sk[k]["ci95"][0], sk[k]["ci95"][1], f"{x['bootstrap']['blocks']} blocks")
             for k in ("noweather", "full")]
    return ch.intervals("Skill against persistence, with indicative interval", items, "skill (1 − RMSE ratio)",
                        f"n = 88 test pairs; paired six-hour block bootstrap, {x['bootstrap']['replications']:,} replications over "
                        f"{x['bootstrap']['blocks']} blocks; the test covers two calendar days, so the intervals are indicative "
                        "only and both include zero. Dashed line: the 10% Rule B criterion.",
                        "results/evaluation/block_bootstrap.json", "skill (0 = no better than persistence)",
                        refs=[(0.10, "Rule B: 10%")], wide=False)


def predicted_chart(x, results):
    pts = x["predictions"]
    series = [(MODEL_LABELS["full"], "s1", [(p["target"], p["full"]) for p in pts]),
              (MODEL_LABELS["noweather"], "s2", [(p["target"], p["noweather"]) for p in pts])]
    return ch.scatter("Observed against predicted PM2.5 (held-out pairs)", series, "µg/m³",
                      f"n = {len(pts)} eligible native pairs; points on the dashed line would be perfect forecasts. "
                      f"{NOT_INDEPENDENT}", "results/evaluation/test_predictions.csv",
                      "Observed PM2.5 six hours later, µg/m³", "Predicted PM2.5, µg/m³", diagonal=True)


def city_error_chart(x):
    cities = list(x["errors"]["by_city"])
    series = [(MODEL_LABELS[k], MODEL_CLASS[k], [x["errors"]["by_city"][c][k]["rmse"] for c in cities])
              for k in ("persistence", "noweather", "full")]
    n = sum(x["errors"]["by_city"][c]["full"]["n"] for c in cities)
    return ch.grouped_bar("RMSE by city", cities, series, "RMSE, µg/m³ (lower is better)",
                          f"n = {n} pairs over eight cities (about 11 per city), so single-city bars are noisy. "
                          "Same frozen models, no refit.", "results/evaluation/error_analysis.json")


# ---------------------------------------------------------------- inference section

def question_rows(results):
    out = []
    for q, (name, unit) in QUESTIONS.items():
        r = results["inference"][q]
        out.append({"q": q, "name": name, "unit": unit, "estimate": r["estimate"],
                    "lo": r["ci95_bootstrap_t"][0], "hi": r["ci95_bootstrap_t"][1], "n": r["n"],
                    "clusters": r["clusters"], "p_holm": r["p_holm"]})
    return out


def forest_chart(questions):
    short = {"Q1": "Q1 wind, per +1 m/s", "Q2": "Q2 humidity, per +10 pp", "Q3": "Q3 wind (adjusted), per +1 m/s",
             "Q4": "Q4 class hours, in pp"}
    items = [(short[q["q"]], q["estimate"], q["lo"], q["hi"], f"{q['unit']}; n = {q['n']}, {q['clusters']} clusters")
             for q in questions]
    return ch.intervals("Q1–Q4 estimates with 95% intervals", items, "estimate",
                        "Each row has its own axis because the units differ; the vertical line is zero. Symmetric "
                        "bootstrap-t intervals, exploratory and conditional on their assumptions; day clustering handles "
                        "dependence within a day only. Q4 rests on five weekday clusters.",
                        "results/inference/inference.json", "estimate (own scale per row)", per_row_scale=True)


def sensitivity_chart(x, results):
    primary = results["inference"]["Q3"]["estimate"]
    items = [("Primary (424 native rows)", primary)] + x["q3_sensitivity"]
    return ch.dots("Rule A: wind estimate in every sensitivity run", items, "µg/m³ per +1 m/s",
                   "n = 424 native rows (7 day clusters) in the primary run. Q3 wind estimate for the primary run and nine sensitivity runs. Rule A needs the estimate to be at "
                   "or below −2 and negative in all runs; all ten are positive, so the result is \"No support\".",
                   "results/inference/inference.json", "µg/m³ per +1 m/s (negative = more wind, less PM2.5)",
                   results["rule_a"]["threshold"], "Rule A threshold −2")


# ---------------------------------------------------------------- exploration section

def _local_ticks(series, t0):
    ticks, t = [], None
    from datetime import timedelta
    day0 = (t0 + cut.TZ).replace(hour=0, minute=0, second=0)
    d = day0 + timedelta(days=1)
    while d - cut.TZ <= series[-1]["utc"]:
        ticks.append(((d - cut.TZ - t0).total_seconds() / 3600, f"{d.day} Nov"))
        d += timedelta(days=1)
    return ticks


def series_chart(x):
    s = x["series"]
    t0 = s[0]["utc"]
    pts = [((r["utc"] - t0).total_seconds() / 3600, r["mean"]) for r in s]
    test0 = (cut.TEST_START_UTC - t0).total_seconds() / 3600
    return ch.line("Mean PM2.5 over the eight cities", [("Mean PM2.5", "s1", pts)], "µg/m³",
                   f"n = {len(s)} native three-hourly valid times (mean of up to eight cities each); ticks at local "
                   "midnight (Asia/Tashkent). Shaded: held-out weekend. Dashed line: 35 µg/m³ research threshold, not a safety limit.",
                   SRC_SNAPSHOT, _local_ticks(s, t0), "Valid time (local midnight ticks)", "µg/m³",
                   refs=[(THRESHOLD_PRIMARY, "35 research threshold")], band=(test0, pts[-1][0], "held-out weekend"))


def city_chart(x):
    items = [(r["city"], r["mean"], "s1") for r in x["by_city"]]
    fig = ch.bar("Mean PM2.5 by city", items, "µg/m³",
                 f"n = {sum(r['n'] for r in x['by_city'])} native rows ({x['by_city'][0]['n']} per city at most); "
                 "pooled over the assessed week. Dashed line: 35 µg/m³ research threshold.", SRC_SNAPSHOT,
                 refs=[(THRESHOLD_PRIMARY, "35")], vmax=max(THRESHOLD_PRIMARY, max(r["mean"] for r in x["by_city"])) * 1.25)
    fig["table"] = {"head": ["City", "n", "Mean", "Median", "Min", "Max"],
                    "rows": [[r["city"], r["n"], f"{r['mean']:.2f}", f"{r['median']:.2f}", f"{r['min']:.1f}", f"{r['max']:.1f}"]
                             for r in x["by_city"]]}
    return fig


def diurnal_chart(x):
    d = x["diurnal"]
    pts = [(i, r["mean"]) for i, r in enumerate(d)]
    ticks = [(i, f"{r['local_hour']:02d}:00") for i, r in enumerate(d)]
    return ch.line("Daily cycle: mean PM2.5 by local hour", [("Mean PM2.5", "s1", pts)], "µg/m³",
                   f"n = {sum(r['n'] for r in d)} native rows, {d[0]['n']} per hour (eight cities × seven days). Local time is "
                   "Asia/Tashkent; the model grid is three-hourly.", SRC_SNAPSHOT, ticks, "Local hour of the valid time",
                   "µg/m³")


def hist_chart(x):
    return ch.histogram("Distribution of PM2.5", x["hist"], "rows",
                        f"n = {x['n']} native rows, 5 µg/m³ bins. Dashed lines: 25, 35 and 50 µg/m³ research thresholds "
                        "(not safety limits).", SRC_SNAPSHOT, refs=[(t, str(t)) for t in sorted(THRESHOLDS)])


def wind_chart(x, results):
    s = x["wind"]["slope"]
    return ch.scatter("PM2.5 against wind speed (city-centred)", [("Native rows", "s1", x["wind"]["pts"])], "µg/m³",
                      f"n = {x['n']} native rows, each value minus its city mean. The line is the within-city slope, "
                      f"{s:+.2f} µg/m³ per m/s, equal to the committed Q1 estimate. Association only, not a causal effect.",
                      SRC_SNAPSHOT, "Wind speed minus city mean, m/s", "PM2.5 minus city mean, µg/m³",
                      fit=(s, f"slope {s:+.2f} µg/m³ per m/s"))


def humidity_chart(x, results):
    s = x["hum"]["slope"]
    return ch.scatter("PM2.5 against relative humidity (city-centred)", [("Native rows", "s1", x["hum"]["pts"])], "µg/m³",
                      f"n = {x['n']} native rows, each value minus its city mean. The line is the within-city slope, "
                      f"{s * 10:+.2f} µg/m³ per +10 percentage points, equal to the committed Q2 estimate.",
                      SRC_SNAPSHOT, "Humidity minus city mean, percentage points", "PM2.5 minus city mean, µg/m³",
                      fit=(s, f"slope {s * 10:+.2f} µg/m³ per +10 pp"))


def daily_chart(x):
    days = x["daily"]
    items = [(f"{d['label']}", round(d["mean"], 1), "s2" if d["test"] else "s1") for d in days]
    fig = ch.bar("Daily mean PM2.5 (training days and held-out weekend)", items, "µg/m³",
                 f"n = {sum(d['n'] for d in days)} native rows over {len(days)} local days (Asia/Tashkent). Orange: the "
                 "held-out weekend (7–8 Nov), a weekend-only test after weekday training, not a typical week. "
                 "Dashed line: 35 µg/m³ research threshold.", SRC_SNAPSHOT, horizontal=False, refs=[(THRESHOLD_PRIMARY, "35")],
                 vmax=THRESHOLD_PRIMARY * 1.3, legend=[("s1", "Training and validation days"), ("s2", "Held-out weekend")])
    fig["table"] = {"head": ["Local day", "n", "Mean PM2.5"], "rows": [[d["label"], d["n"], f"{d['mean']:.2f}"] for d in days]}
    return fig


def class_chart(x):
    c = x["class"]
    items = [(name, g["pct"], "s1") for name, g in c["groups"].items()]
    parts = "; ".join(f"{name}: {g['high']} of {g['n']}" for name, g in c["groups"].items())
    fig = ch.bar("Share of rows at or above 35 µg/m³, weekdays", [(a, round(b, 1), cls) for a, b, cls in items],
                 "% of rows", f"Weekday native rows only (n = {c['n']}; five weekday clusters). {parts}. City fixed-effects "
                 f"difference {c['fe_difference_pp']:+.2f} percentage points, equal to the committed Q4 estimate.",
                 SRC_SNAPSHOT, horizontal=False, vmax=40)
    return fig


# ---------------------------------------------------------------- collection section

def coverage_chart(coverage):
    days = coverage["native_valid_by_local_day_and_city"]
    cities = len(coverage["by_city"])
    items = [(_date_label(d["local_day"]), sum(d["by_city"].values()), "s1") for d in days]
    possible = sum(d["possible_per_city"] for d in days) * cities
    fig = ch.bar("Valid native three-hourly rows per local day", items, "rows, all eight cities",
                 f"n = {sum(v for _, v, _ in items)} of {possible} possible native rows (assessed window "
                 "2–8 Nov 2026, Asia/Tashkent days). Collection coverage; usable forecast pairs are fewer.",
                 SRC_SNAPSHOT, horizontal=False, vmax=max(d["possible_per_city"] for d in days) * cities)
    fig["table"] = {"head": ["Local day", "Valid rows", "Possible"],
                    "rows": [[d["local_day"], sum(d["by_city"].values()), d["possible_per_city"] * cities] for d in days]}
    return fig


def heat_chart(coverage):
    days = coverage["native_valid_by_local_day_and_city"]
    cities = [c["city"] for c in coverage["by_city"]]
    values = [[d["by_city"][c] for d in days] for c in cities]
    return ch.heatmap("Valid native rows per city and local day", cities, [_date_label(d["local_day"]) for d in days],
                      values, "rows", "n = 424 native rows; each cell counts native three-hourly rows (at most 8 per city-day). The gaps are "
                      "shared across cities: 6 Nov (one Tashkent row) and 8 Nov (collection ended early).",
                      SRC_SNAPSHOT, vmax=max(d["possible_per_city"] for d in days))


def polls_chart(health):
    p = health["assessed"]["polls"]
    items = [("Complete", p["complete"], "s1"), ("Partial", p["partial"], "s1"), ("Failed", p["failed"], "s1"),
             ("Missed", p["missed"], "s1")]
    return ch.bar("Scheduled polls by outcome", items, "polls", f"n = {sum(p.values())} scheduled hourly polls "
                  "(2–8 Nov 2026). Missed polls stay as gaps; nothing was back-filled.", SRC_SNAPSHOT,
                  vmax=max(p.values()) * 1.1)


def failure_chart(health):
    o = health["assessed"]["request_outcomes"]
    agg = {}
    for r in o["failed_by_reason"]:
        k = reason_code(r["reason"])
        agg[k] = agg.get(k, 0) + r["n"]
    items = [(k, v, "s1") for k, v in sorted(agg.items(), key=lambda kv: -kv[1])] or [("none", 0, "s1")]
    return ch.bar("Failed requests by reason", items, "requests",
                  f"n = {o['failed']} failed of {o['logical_requests']:,} logical requests; {o['retries']} retries added "
                  f"{o['http_attempts']:,} HTTP attempts in total; {o['quarantined']} quarantined.", SRC_SNAPSHOT,
                  vmax=max([v for _, v, _ in items] + [1]) * 1.2)


def latency_chart(health):
    lat = health["assessed"]["latency_ms"]
    cats = [r["endpoint"] for r in lat]
    series = [("Median", "s1", [r["median"] for r in lat]), ("95th percentile", "s2", [r["p95"] for r in lat])]
    return ch.grouped_bar("API latency by endpoint", cats, series, "milliseconds",
                          "Final HTTP attempt per logical request (earlier retries and back-off excluded); n = "
                          + " and ".join(f"{r['n']:,}" for r in lat) + " successful responses. Maximum "
                          + ", ".join(f"{r['endpoint']} {r['max']:,} ms" for r in lat) + ".", SRC_SNAPSHOT)


def pairs_chart(coverage):
    p = coverage["eligible_pairs_by_partition"]
    order = ["train_final", "cv1_valid", "cv2_valid", "cv3_valid", "test"]
    series = [("Eligible pairs", "s1", [p[k]["native"] for k in order]),
              ("Possible pairs", "base", [p[k]["native_max"] for k in order])]
    return ch.grouped_bar("Usable forecast pairs against the maximum", order, series, "native pairs",
                          "n = 88 test pairs of 112 possible; native three-hourly exact t → t+6 h pairs by partition. Collected rows and usable pairs are "
                          "different quantities; pairs are not independent observations.", SRC_SNAPSHOT)


# ---------------------------------------------------------------- live section

def live_latest_chart(advisory):
    got = [(c["city"], c["latest"]["pm2_5"]) for c in advisory["cities"] if c["latest"]]
    if not got:
        return None
    return ch.bar("Latest live PM2.5 by city", [(c, round(v, 1), "s1") for c, v in got], "µg/m³",
                  f"n = {len(got)} cities with a live record. Live demo — not assessed. "
                  "Dashed line: 35 µg/m³ research threshold, not a safety limit.", "data/live.db (collect-now records)",
                  refs=[(THRESHOLD_PRIMARY, "35")], vmax=max(THRESHOLD_PRIMARY, max(v for _, v in got)) * 1.25)


def live_trend_chart(x):
    s = x["live_series"]
    if len(s) < 2:
        return None
    t0 = s[0]["utc"]
    pts = [((r["utc"] - t0).total_seconds() / 3600, r["mean"]) for r in s]
    ticks = [(px, r["utc"].strftime("%d %H:%M")) for (px, _), r in list(zip(pts, s))[:: max(1, len(s) // 6)]]
    return ch.line("Live mean PM2.5 over time", [("Mean PM2.5", "s1", pts)], "µg/m³",
                   f"n = {len(s)} live valid times (UTC). Live demo — not assessed; development records only.",
                   "data/live.db (collect-now records)", ticks, "Valid time, UTC (day hour:minute)", "µg/m³",
                   refs=[(THRESHOLD_PRIMARY, "35 research threshold")])


# ---------------------------------------------------------------- page

def kpis(health, coverage, results, advisory):
    a = health["assessed"]
    p = a["polls"]
    live = sum(1 for c in advisory["cities"] if c["latest"])
    return [
        {"label": "Valid rows", "value": f"{coverage['valid_rows']:,} of {coverage['possible_rows']:,}",
         "note": f"{coverage['valid_pct']}% (target at least {coverage['target_rows']:,})"},
        {"label": "Scheduled polls", "value": f"{p['complete']} of {sum(p.values())} complete",
         "note": f"{p['partial']} partial · {p['failed']} failed · {p['missed']} missed"},
        {"label": "Forecast pairs", "value": f"{results['pairs']['eligible_pairs']} of {results['pairs']['maximum_pairs']}",
         "note": "native three-hourly held-out origins"},
        {"label": "Rule A", "value": results["display"]["rule_a"], "note": "low-wind indicator (screening)"},
        {"label": "Rule B", "value": results["display"]["rule_b"],
         "note": results["display"]["weather_adds_information"]},
        {"label": "Live demo", "value": f"{live} of {len(advisory['cities'])} cities", "note": "Live demo — not assessed"},
    ]


def build_context(health, advisory, coverage, results, descriptive, explore):
    questions = question_rows(results)
    live = [f for f in (live_latest_chart(advisory), live_trend_chart(explore)) if f]
    sections = [
        {"id": "collection", "title": "Collection and data quality",
         "intro": "How reliable the assessed collection was, and how many rows turned into usable forecast pairs.",
         "figures": [coverage_chart(coverage), heat_chart(coverage), polls_chart(health), failure_chart(health),
                     latency_chart(health), pairs_chart(coverage)]},
        {"id": "explore", "title": "Exploring the assessed data",
         "intro": "Descriptive views of the native three-hourly rows. Associations only; the eight cities are not "
                  "independent samples.",
         "figures": [series_chart(explore), daily_chart(explore), city_chart(explore), diurnal_chart(explore), hist_chart(explore),
                     wind_chart(explore, results), humidity_chart(explore, results), class_chart(explore)]},
        {"id": "inference", "title": "Statistical results (Q1–Q4) and Rule A",
         "intro": "Committed CP3 estimates, shown as intervals. They are exploratory and enter no rule except Rule A's "
                  "estimate and sign.",
         "figures": [forest_chart(questions), sensitivity_chart(explore, results)]},
        {"id": "models", "title": "Forecast models (retrospective holdout)",
         "intro": "Persistence, a no-weather model and a full model on the same 88 eligible pairs. Frozen before the test; "
                  "never refitted.",
         "figures": [model_chart(results), skill_chart(explore), predicted_chart(explore, results),
                     city_error_chart(explore)]},
    ]
    return {
        "health": health, "advisory": advisory, "coverage": coverage, "results": results, "descriptive": descriptive,
        "kpis": kpis(health, coverage, results, advisory), "live_figures": live, "sections": sections,
        "questions": questions, "flag_label": flag_label, "thresholds": THRESHOLDS,
        "figure_count": len(live) + sum(len(s["figures"]) for s in sections),
        "limitations": [
            "Values are modelled grid-cell estimates, not station readings.",
            "One 7-day autumn pilot, eight cities that are not independent samples; the test is a weekend only.",
            "Forecast pairs and rows are not independent observations; intervals are indicative and exploratory.",
            "Observational data: associations only, no causal claim.",
            "The 35 µg/m³ cut-off is a research threshold applied to hourly values, not a safety limit.",
            "Late model freeze and prior aggregate monitoring are disclosed (decision 0009); this is not live forecasting.",
            "Live demo data (collect-now) are development records and never enter the CP3 analysis.",
        ],
    }
