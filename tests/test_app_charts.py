"""CP4 dashboard charts (decision 0015): at least ten charts, each well formed, labelled, sourced and tied to the
committed CP3 numbers.  Static and offline; temporary live databases only."""
import re
import sqlite3
import xml.etree.ElementTree as ET

import pytest

from app import charts, dashboard, explore
from tests.conftest import load, make_fetch
from tests.test_app_advisory import client
from tests.test_app_collect import SNAP

import json
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
INFERENCE = json.loads((ROOT / "results/inference/inference.json").read_text(encoding="utf-8"))["primary_native"]


def page(tmp_path, collect=False):
    c, _ = client(tmp_path, fetch=make_fetch(load("weather_ok.json"), load("aq_ok.json")))
    if collect:
        assert c.post("/api/collect-now").status_code == 200
    return c.get("/").text


def svgs(html):
    return re.findall(r"<svg .*?</svg>", html, flags=re.S)


def test_dashboard_has_at_least_ten_charts_and_more_after_a_collection(tmp_path):
    empty, filled = svgs(page(tmp_path)), svgs(page(tmp_path / "b", collect=True))
    assert len(empty) >= 18 >= 10
    assert len(filled) == len(empty) + 1                    # the live latest-values chart appears after collect-now


def test_every_svg_is_well_formed_and_accessible(tmp_path):
    for s in svgs(page(tmp_path, collect=True)):
        ET.fromstring(s)                                    # raises on bad markup or unescaped characters
        assert 'role="img"' in s and re.search(r'aria-label="[^"]+"', s)


def test_every_figure_has_sample_size_source_and_a_table(tmp_path):
    html = page(tmp_path)
    figs = re.findall(r"<figure.*?</figure>", html, flags=re.S)
    assert len(figs) >= 18
    for f in figs:
        assert re.search(r"\bn = ", f) or "Final HTTP attempt" in f or "Each cell" in f or "Each row" in f, f[:200]
        assert "Source: " in f and "<details>" in f and "<table>" in f


def test_two_series_charts_have_a_legend(tmp_path):
    html = page(tmp_path)
    for title in ("API latency by endpoint", "Usable forecast pairs against the maximum", "RMSE by city",
                  "Observed against predicted PM2.5", "Daily mean PM2.5"):
        fig = re.search(r"<figure.*?" + re.escape(title) + r".*?</figure>", html, flags=re.S).group(0)
        assert 'class="legend"' in fig, title


def test_descriptive_charts_reproduce_the_committed_estimates():
    db = sqlite3.connect(f"file:{SNAP}?mode=ro", uri=True)
    rows = explore.primary_rows(db)
    db.close()
    assert len(rows) == 424
    assert abs(explore.within_city_slope(rows, "wind", "pm")[0] - INFERENCE["Q1"]["estimate"]) < 1e-9
    assert abs(10 * explore.within_city_slope(rows, "hum", "pm")[0] - INFERENCE["Q2"]["estimate"]) < 1e-9
    q4 = explore.class_hours(rows)
    assert q4["n"] == INFERENCE["Q4"]["n"] == 312 and abs(q4["fe_difference_pp"] - INFERENCE["Q4"]["estimate"]) < 1e-9


def test_explore_series_cover_the_assessed_week_and_flag_the_holdout_weekend():
    db = sqlite3.connect(f"file:{SNAP}?mode=ro", uri=True)
    x = explore.collect(db, None, ROOT / "results")
    db.close()
    assert [d["label"] for d in x["daily"]] == [f"{d} Nov" for d in range(2, 9)]
    assert [d["test"] for d in x["daily"]] == [False] * 5 + [True] * 2
    assert sum(b["n"] for b in x["hist"]) == 424 and len(x["predictions"]) == 88
    assert len(x["q3_sensitivity"]) == 9 and x["live_series"] == []


def test_chart_values_come_from_the_committed_files(tmp_path):
    html = page(tmp_path)
    bs = json.loads((ROOT / "results/evaluation/block_bootstrap.json").read_text(encoding="utf-8"))
    for k in ("full", "noweather"):
        lo, hi = bs["skill"][k]["ci95"]
        assert f"[{lo:+.2f}, {hi:+.2f}]" in html
    assert "Rule A threshold" in html and "−2" in html


def test_live_trend_chart_needs_two_valid_times():
    from datetime import datetime, timezone
    t = lambda h: datetime(2026, 12, 2, h, tzinfo=timezone.utc)
    assert dashboard.live_trend_chart({"live_series": []}) is None
    assert dashboard.live_trend_chart({"live_series": [{"utc": t(1), "mean": 20.0, "n": 8}]}) is None
    fig = dashboard.live_trend_chart({"live_series": [{"utc": t(1), "mean": 20.0, "n": 8}, {"utc": t(4), "mean": 24.0, "n": 8}]})
    ET.fromstring(fig["svg"])
    assert "Live demo — not assessed" in fig["caption"]


@pytest.mark.parametrize("lo,hi", [(0, 61), (0, 1), (-9.8, 1.7), (0, 0)])
def test_nice_ticks_are_increasing_and_cover_the_range(lo, hi):
    t = charts.nice_ticks(lo, hi)
    assert t == sorted(set(t)) and t[0] <= lo and t[-1] >= hi


def test_bars_start_at_zero_and_labels_are_escaped():
    fig = charts.bar("t", [("<b>x</b>", 5.0, "s1"), ("y", 10.0, "s2")], "u", "n = 2", "s", horizontal=False)
    assert "&lt;b&gt;" in fig["svg"] and "<b>" not in fig["svg"]
    ET.fromstring(fig["svg"])
    heights = [float(h) for h in re.findall(r'<rect [^>]*height="([\d.]+)"', fig["svg"])]
    assert heights[1] > heights[0] > 0 and abs(heights[1] / heights[0] - 2) < 0.01     # proportional to the value
