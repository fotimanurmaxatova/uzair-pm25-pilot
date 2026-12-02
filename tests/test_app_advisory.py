"""CP4 advisory view (decision 0013 sections 4, 5 and 8, items 3, 7, 9, 10, 14).  Mocked HTTP, temporary live
databases, the committed frozen models.  The 'ok forecast' test copies real assessed rows into a live database only to
prove that the adapter gives the committed prediction; those rows are test input, never analysis input."""
import csv
import json
import re
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import advisory
from app.config import ATTRIBUTION, DEFAULT_BASIS, DISCLAIMER, EXPERIMENTAL_LABEL, Settings
from app.main import create_app
from tests.conftest import load, make_fetch
from tests.test_app_collect import ROOT, SNAP, no_sleep

W, A = load("weather_ok.json"), load("aq_ok.json")
NOW = datetime(2026, 11, 2, 5, 0, tzinfo=timezone.utc)
BANNED = re.compile(r"\b(safe|unsafe|dangerous|healthy)\b", re.I)


def client(tmp_path, now=NOW, fetch=None, freeze_dir=None):
    kw = {"freeze_dir": freeze_dir} if freeze_dir else {}
    s = Settings(live_db=tmp_path / "live.db", now_fn=lambda: now, fetch=fetch, sleep=no_sleep, **kw)
    return TestClient(create_app(s)), s


@pytest.mark.parametrize("v,p,s25,s50", [(34.9, False, True, False), (35.0, True, True, False),
                                         (24.9, False, False, False), (25.0, False, True, False),
                                         (49.9, True, True, False), (50.0, True, True, True), (0.0, False, False, False)])
def test_research_threshold_flag_boundaries(v, p, s25, s50):
    f = advisory.research_flags(v)
    assert f["primary"] == {"threshold": 35, "at_or_above": p}
    assert [x["at_or_above"] for x in f["sensitivity"]] == [s25, s50]
    assert [x["threshold"] for x in f["sensitivity"]] == [25, 50]


def test_empty_live_database_gives_a_clear_state_not_an_error(tmp_path):
    r = client(tmp_path)[0].get("/api/advisory")
    b = r.json()
    assert r.status_code == 200 and len(b["cities"]) == 8
    assert all(c["latest"] is None and c["experimental_forecast"]["status"] == "unavailable" for c in b["cities"])


def test_default_is_the_latest_observed_value_and_forecast_is_separate_and_labelled(tmp_path):
    c, _ = client(tmp_path, fetch=make_fetch(W, A))
    c.post("/api/collect-now")
    b = c.get("/api/advisory").json()
    assert b["default_basis"] == DEFAULT_BASIS and b["experimental_label"] == EXPERIMENTAL_LABEL
    t = next(x for x in b["cities"] if x["city"] == "Tashkent")
    assert t["latest"]["pm2_5"] == 31.5 and t["latest"]["valid_utc"] == "2026-11-02T04:00:00Z"
    assert t["latest"]["research_threshold_flag"]["primary"]["at_or_above"] is False
    # fixture valid time 04:00Z is not on the native three-hourly UTC grid (hours 00, 03, 06, ...): no forecast
    assert t["experimental_forecast"] == {"status": "unavailable",
                                          "reason": "no stored row on the native three-hourly UTC grid"}
    assert b["evidence"] == {"rule_a": "No support", "rule_b": "Not promising",
                             "weather_adds_information": "Weather adds information: no"}


def test_attribution_disclaimer_and_wording_rules(tmp_path):
    c, _ = client(tmp_path, fetch=make_fetch(W, A))
    c.post("/api/collect-now")
    b = c.get("/api/advisory").json()
    assert b["attribution"] == ATTRIBUTION and b["disclaimer"] == DISCLAIMER
    assert not BANNED.search(json.dumps(b))
    assert b["meta"]["label"] == "Live demo — not assessed"


def test_stale_data_is_marked_stale_and_fresh_data_is_not(tmp_path):
    c, _ = client(tmp_path, fetch=make_fetch(W, A))
    c.post("/api/collect-now")                                         # valid time 04:00Z
    fresh = c.get("/api/advisory").json()["cities"][0]["latest"]
    assert fresh["data_age_hours"] == 1.0 and fresh["stale"] is False
    for now, stale in ((NOW + timedelta(hours=1), False), (NOW + timedelta(hours=1, minutes=1), True)):
        c2 = TestClient(create_app(Settings(live_db=tmp_path / "live.db", now_fn=lambda n=now: n)))
        assert c2.get("/api/advisory").json()["cities"][0]["latest"]["stale"] is stale   # 2.0 h is not stale, 2.02 h is


def make_live_from_snapshot(path, city, origin_utc):
    """Copy the origin row and its t-3 h / t-6 h rows of one city from the assessed snapshot into a live database
    (is_pilot=1, manual).  Test input only."""
    from uzair import db
    conn = db.connect(str(path))
    db.init_db(conn)
    conn.close()
    src = sqlite3.connect(f"file:{SNAP}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    o = datetime.strptime(origin_utc, "%Y-%m-%dT%H:%M:%SZ")
    hours = [(o - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in (6, 3, 0)]
    rows = [dict(r) for r in src.execute(
        "SELECT o.* FROM observations o JOIN cities c USING (city_id) WHERE c.name=? AND o.observation_hour_utc IN (?,?,?)",
        (city, *hours))]
    src.close()
    assert len(rows) == 3
    dst = sqlite3.connect(path)                                         # foreign keys off: runs are not copied
    for r in rows:
        r.pop("obs_id")
        r["is_pilot"], r["acquisition_mode"] = 1, "manual"
        cols = ", ".join(r)
        dst.execute(f"INSERT INTO observations ({cols}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
    dst.commit()
    dst.close()


def test_forecast_for_an_origin_with_exact_lags_equals_the_committed_prediction(tmp_path):
    with open(ROOT / "results/evaluation/test_predictions.csv", newline="", encoding="utf-8") as f:
        committed = next(csv.DictReader(f))
    make_live_from_snapshot(tmp_path / "live.db", committed["city"], committed["valid_utc"])
    origin = datetime.strptime(committed["valid_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    c, _ = client(tmp_path, now=origin + timedelta(hours=1))
    b = c.get("/api/advisory").json()
    city = next(x for x in b["cities"] if x["city"] == committed["city"])
    fc = city["experimental_forecast"]
    assert fc["status"] == "ok" and fc["origin_valid_utc"] == committed["valid_utc"]
    assert fc["target_valid_utc"] == committed["target_valid_utc"] and fc["freeze_tag"] == "late freeze"
    assert fc["full"]["forecast"] == pytest.approx(float(committed["pred_full"]), abs=1e-9)
    assert fc["noweather"]["forecast"] == pytest.approx(float(committed["pred_noweather"]), abs=1e-9)
    assert fc["persistence"]["forecast"] == pytest.approx(float(committed["pred_persistence"]), abs=1e-9)
    assert fc["issued_at_utc"] and fc["full"]["model_id"].startswith("full:") and fc["stale"] is False
    assert "research_threshold_flag" in fc["full"] and not BANNED.search(json.dumps(b))
    # a missing exact-time lag gives 'unavailable' for this city, never a substituted row
    conn = sqlite3.connect(tmp_path / "live.db")
    t3 = (origin - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("DELETE FROM observations WHERE observation_hour_utc=?", (t3,))
    conn.commit()
    conn.close()
    c2, _ = client(tmp_path, now=origin + timedelta(hours=1))
    fc2 = next(x for x in c2.get("/api/advisory").json()["cities"] if x["city"] == committed["city"])["experimental_forecast"]
    assert fc2["status"] == "unavailable" and "t-3" in fc2["reason"]


def test_model_hash_mismatch_shows_model_unavailable_but_keeps_the_default_value(tmp_path):
    bad = tmp_path / "freeze"
    shutil.copytree(ROOT / "results" / "freeze", bad)
    with open(bad / "model_full.pkl", "ab") as f:
        f.write(b"x")
    c, _ = client(tmp_path, fetch=make_fetch(W, A), freeze_dir=bad)
    c.post("/api/collect-now")
    r = c.get("/api/advisory")
    t = next(x for x in r.json()["cities"] if x["city"] == "Tashkent")
    assert r.status_code == 200 and t["latest"]["pm2_5"] == 31.5
    assert t["experimental_forecast"]["status"] == "model_unavailable"
    assert t["experimental_forecast"]["reason"].startswith("Model unavailable")


def test_advisory_never_reads_or_changes_the_assessed_snapshot_rows(tmp_path):
    c, _ = client(tmp_path)
    b = c.get("/api/advisory").json()
    assert all(x["latest"] is None for x in b["cities"])               # assessed rows (is_pilot=0) are not live data
