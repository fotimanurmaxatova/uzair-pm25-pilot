"""Dashboard view-model and inline SVG charts (decision 0013 sections 5 and 6).  Pure functions over the dicts the
JSON endpoints already return, so the page and the API cannot disagree.  Nothing here recomputes CP3 results."""
from html import escape

from app.config import THRESHOLD_PRIMARY, THRESHOLDS_SENSITIVITY

QUESTIONS = {
    "Q1": ("Wind speed, same hour (city fixed effects)", "µg/m³ per +1 m/s"),
    "Q2": ("Relative humidity, same hour", "µg/m³ per +10 percentage points"),
    "Q3": ("Wind speed, adjusted (β_wind, used by Rule A)", "µg/m³ per +1 m/s"),
    "Q4": ("High-PM2.5 share, class hours vs other hours (weekdays)", "percentage points"),
}
MODEL_LABELS = {"persistence": "Persistence (latest reading)", "noweather": "No-weather model",
                "full": "Full model (with weather)"}


def flag_label(flags):
    """'research-threshold flag' text: at or above 35 (primary); 25 and 50 are sensitivity thresholds."""
    p = flags["primary"]
    main = f"{'At or above' if p['at_or_above'] else 'Below'} {p['threshold']} µg/m³"
    extra = ", ".join(f"{'≥' if s['at_or_above'] else '<'}{s['threshold']}" for s in flags["sensitivity"])
    return f"{main} (research threshold); sensitivity: {extra}"


def _bar_chart(title, items, unit, caption, source, horizontal=True, vmax=None):
    """Single-hue bars from the zero baseline, value label on every bar (<= 8 bars, so labels stay readable)."""
    vmax = vmax or max(v for _, v, _ in items) * 1.15 or 1
    w, bh, gap, left = 560, 26, 10, 190
    if horizontal:
        h = len(items) * (bh + gap) + 14
        rows = []
        for i, (label, v, cls) in enumerate(items):
            y = 6 + i * (bh + gap)
            bw = max(0.0, (w - left - 80) * v / vmax)
            rows.append(f'<text x="{left - 8}" y="{y + 17}" text-anchor="end" class="lbl">{escape(label)}</text>'
                        f'<rect x="{left}" y="{y}" width="{bw:.1f}" height="{bh}" rx="3" class="{cls}"/>'
                        f'<text x="{left + bw + 6:.1f}" y="{y + 17}" class="val">{v:.2f}</text>')
        body = "".join(rows) + f'<line x1="{left}" y1="0" x2="{left}" y2="{h}" class="axis"/>'
        return _figure(title, f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title)}">{body}</svg>',
                       unit, caption, source)
    cw, ch, top, bottom = 560, 190, 18, 34
    n = len(items)
    slot = (cw - 20) / n
    bw = min(48, slot * 0.6)
    rows = []
    for i, (label, v, cls) in enumerate(items):
        bh_ = (ch - top - bottom) * v / vmax
        x = 10 + i * slot + (slot - bw) / 2
        y = ch - bottom - bh_
        rows.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh_:.1f}" rx="3" class="{cls}"/>'
                    f'<text x="{x + bw / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle" class="val">{v:g}</text>'
                    f'<text x="{x + bw / 2:.1f}" y="{ch - 14}" text-anchor="middle" class="lbl">{escape(label)}</text>')
    body = "".join(rows) + f'<line x1="10" y1="{ch - bottom}" x2="{cw - 10}" y2="{ch - bottom}" class="axis"/>'
    return _figure(title, f'<svg viewBox="0 0 {cw} {ch}" role="img" aria-label="{escape(title)}">{body}</svg>',
                   unit, caption, source)


def _figure(title, svg, unit, caption, source):
    return {"title": title, "svg": svg, "unit": unit, "caption": caption, "source": source}


def model_chart(results):
    m = results["metrics"]
    order = ["persistence", "noweather", "full"]
    items = [(MODEL_LABELS[k], m[k]["rmse"], "base" if k == "persistence" else "s1") for k in order]
    n = m["persistence"]["n"]
    fig = _bar_chart("Held-out RMSE by model", items, "RMSE, µg/m³ (lower is better)",
                     f"n = {n} eligible native three-hourly forecast pairs (of {results['pairs']['maximum_pairs']} "
                     "possible); pairs are not independent. Retrospective holdout, late freeze.",
                     "results/evaluation/test_metrics.json")
    fig["table"] = [{"label": MODEL_LABELS[k], "rmse": m[k]["rmse"], "mae": m[k]["mae"],
                     "skill": m[k]["skill_vs_persistence"]} for k in order]
    return fig


def coverage_chart(coverage):
    days = coverage["native_valid_by_local_day_and_city"]
    cities = len(coverage["by_city"])
    items = [(d["local_day"][5:], sum(d["by_city"].values()), "s1") for d in days]
    possible = sum(d["possible_per_city"] for d in days) * cities
    fig = _bar_chart("Valid native three-hourly rows per local day", items, "rows, all eight cities",
                     f"n = {sum(v for _, v, _ in items)} of {possible} possible native rows (assessed window "
                     "2–8 Nov 2026, Asia/Tashkent days). Collection coverage; usable forecast pairs are fewer.",
                     "snapshots/assessed_snapshot.db (read-only)", horizontal=False,
                     vmax=max(d["possible_per_city"] for d in days) * cities)
    fig["table"] = [{"day": d["local_day"], "rows": sum(d["by_city"].values()),
                     "possible": d["possible_per_city"] * cities} for d in days]
    return fig


def question_rows(results):
    out = []
    for q, (name, unit) in QUESTIONS.items():
        r = results["inference"][q]
        out.append({"q": q, "name": name, "unit": unit, "estimate": r["estimate"],
                    "lo": r["ci95_bootstrap_t"][0], "hi": r["ci95_bootstrap_t"][1], "n": r["n"],
                    "clusters": r["clusters"], "p_holm": r["p_holm"]})
    return out


def build_context(health, advisory, coverage, results, descriptive):
    return {
        "health": health, "advisory": advisory, "coverage": coverage, "results": results, "descriptive": descriptive,
        "model_chart": model_chart(results), "coverage_chart": coverage_chart(coverage),
        "questions": question_rows(results), "flag_label": flag_label,
        "thresholds": (THRESHOLD_PRIMARY, *THRESHOLDS_SENSITIVITY),
        "limitations": [
            "Values are modelled grid-cell estimates, not station readings.",
            "One 7-day autumn pilot, eight cities that are not independent samples; the test is a weekend only.",
            "Forecast pairs and rows are not independent observations; intervals are indicative and exploratory.",
            "Observational data: associations only, no causal claim.",
            "The 35 µg/m³ cut-off is a research threshold applied to hourly values, not a safety limit.",
            "Live demo data (collect-now) are development records and never enter the CP3 analysis.",
        ],
    }
