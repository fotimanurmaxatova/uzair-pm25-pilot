"""CP4 dashboard (decision 0013 sections 5, 6 and 8; proposal section 10): server-rendered page, descriptive statistics,
required wording, and the new-record-updates-the-page path.  Mocked HTTP; temporary live databases."""
import json
import re
import sqlite3
import statistics
from datetime import datetime, timedelta, timezone

from app import dashboard
from app.config import ATTRIBUTION, DISCLAIMER, EXPERIMENTAL_LABEL
from tests.conftest import load, make_fetch
from tests.test_app_advisory import BANNED, NOW, client
from tests.test_app_collect import ROOT, SNAP

W, A = load("weather_ok.json"), load("aq_ok.json")


def text_of(html):
    return re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S))


def test_empty_dashboard_renders_with_required_wording_and_no_error(tmp_path):
    r = client(tmp_path)[0].get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    for must in ("Live demo — not assessed", "Assessed CP3 snapshot (read-only)", EXPERIMENTAL_LABEL,
                 "Collect now", "No support", "Not promising", "Weather adds information", "Research-threshold flag"):
        assert must in html, must
    # the footer carries both fixed statements (HTML-escaped only where needed)
    assert ATTRIBUTION in html and DISCLAIMER in html
    assert not BANNED.search(text_of(html))


def test_new_valid_record_appears_on_the_page_after_collect(tmp_path):
    c, _ = client(tmp_path, fetch=make_fetch(W, A))
    before = text_of(c.get("/").text)
    adv_before = text_of(c.get("/").text.split('id="advisory"')[1].split("</table>")[0])
    assert "no live observation stored yet" in before and "31.5" not in adv_before
    assert c.post("/api/collect-now").status_code == 200
    page = c.get("/")
    after = text_of(page.text)
    assert "no live observation stored yet" not in after
    table = text_of(page.text.split('id="advisory"')[1].split("</table>")[0])
    assert table.count("31.5") == 8 and "2026-11-02T04:00:00Z" in table             # eight cities, fixture value
    assert "16 logical (16 successful, 0 failed, 0 duplicate" in re.sub(r"\s+", " ", after)
    # collect-now needs no manual step on the page itself: opening / is one GET and shows the data (V3)
    assert page.status_code == 200


def test_page_marks_stale_data(tmp_path):
    c, s = client(tmp_path, fetch=make_fetch(W, A))
    c.post("/api/collect-now")
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.main import create_app
    late = TestClient(create_app(Settings(live_db=s.live_db, now_fn=lambda: NOW + timedelta(hours=3))))
    assert '<span class="tag stale">Stale</span>' in late.get("/").text
    assert '<span class="tag stale">' not in c.get("/").text                      # one hour old: not stale


def test_charts_show_n_source_and_the_committed_values(tmp_path):
    html = client(tmp_path)[0].get("/").text
    ev = json.loads((ROOT / "results/evaluation/test_metrics.json").read_text(encoding="utf-8"))["metrics"]
    for k in ("persistence", "noweather", "full"):
        assert f"{ev[k]['rmse']:.2f}" in html
    assert "n = 88 eligible native three-hourly forecast pairs" in html and "n = 424 of 448 possible native rows" in html
    assert "results/evaluation/test_metrics.json" in html and "snapshots/assessed_snapshot.db" in html
    assert html.count("<svg") >= 18 and html.count("<details>") == html.count("<svg")   # a table view for each chart


def test_descriptive_statistics_equal_an_independent_calculation(tmp_path):
    body = client(tmp_path)[0].get("/api/descriptive").json()
    db = sqlite3.connect(f"file:{SNAP}?mode=ro", uri=True)
    for v, col in zip(body["variables"], ("pm2_5", "wind_speed_ms", "relative_humidity_2m")):
        x = [r[0] for r in db.execute(f"SELECT {col} FROM observations WHERE is_pilot=0 AND is_native_step=1")]
        assert v["n"] == len(x) == 424
        assert v["mean"] == statistics.fmean(x) and v["median"] == statistics.median(x)
        assert abs(v["sd"] - statistics.stdev(x)) < 1e-12 and (v["min"], v["max"]) == (min(x), max(x))
    db.close()
    assert body["meta"]["label"] == "Assessed CP3 snapshot (read-only)"


def test_dashboard_values_come_from_the_json_endpoints(tmp_path):
    c, _ = client(tmp_path)
    html = c.get("/").text
    inf = c.get("/api/results").json()["inference"]["Q3"]
    assert f"{inf['estimate']:+.2f}" in html and f"[{inf['ci95_bootstrap_t'][0]:.2f}, {inf['ci95_bootstrap_t'][1]:.2f}]" in html


def test_chart_labels_are_html_escaped():
    fig = dashboard._bar_chart("t", [("<script>alert(1)</script>", 1.0, "s1")], "u", "c", "s")
    assert "<script>" not in fig["svg"] and "&lt;script&gt;" in fig["svg"]


def test_dashboard_never_writes_to_the_assessed_snapshot(tmp_path):
    import hashlib
    before = hashlib.sha256(SNAP.read_bytes()).hexdigest()
    c, _ = client(tmp_path, fetch=make_fetch(W, A))
    c.get("/")
    c.post("/api/collect-now")
    c.get("/")
    assert hashlib.sha256(SNAP.read_bytes()).hexdigest() == before
