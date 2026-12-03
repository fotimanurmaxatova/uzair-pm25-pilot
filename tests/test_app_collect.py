"""CP4 collect-now (decision 0013 sections 2, 3 and 8).  All HTTP is mocked (fixtures in tests/fixtures);
no network.  Live data goes to a temporary live.db; the assessed snapshot is only hashed, never opened for writing."""
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.collect import reason_code
from app.config import ATTRIBUTION, DISCLAIMER, LABEL_LIVE, Settings
from app.main import create_app
from tests.conftest import load, make_fetch
from uzair.collector import HttpResult

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
SNAP = ROOT / "snapshots" / "assessed_snapshot.db"
NOW = datetime(2026, 11, 2, 5, 0, tzinfo=timezone.utc)      # one hour after the fixture valid time 04:00Z
W, A = load("weather_ok.json"), load("aq_ok.json")
no_sleep = lambda s: None
TASHKENT_LAT = "latitude=41.2995&"


def app_client(tmp_path, fetch):
    s = Settings(live_db=tmp_path / "live.db", now_fn=lambda: NOW, fetch=fetch, sleep=no_sleep)
    return TestClient(create_app(s)), s


def live_rows(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute("SELECT * FROM observations ORDER BY city_id")]
    finally:
        c.close()


def test_valid_collect_now_creates_records_visible_through_the_api(tmp_path):
    c, s = app_client(tmp_path, make_fetch(W, A))
    r = c.post("/api/collect-now")
    b = r.json()
    assert r.status_code == 200 and b["status"] == "complete" and b["new_observations"] == 8
    assert b["counts"] == {"stored": 8, "duplicate": 0, "quarantined": 0, "failed": 0}
    assert b["meta"]["label"] == LABEL_LIVE and b["attribution"] == ATTRIBUTION and b["disclaimer"] == DISCLAIMER
    latest = c.get("/api/observations/latest?source=live").json()                  # read back (end-to-end)
    assert len(latest["observations"]) == 8
    assert {o["pm2_5"] for o in latest["observations"]} == {31.5}
    assert all(o["is_pilot"] == 1 and o["acquisition_mode"] == "manual" for o in latest["observations"])


def test_live_database_holds_only_manual_pilot_rows_and_stays_separate(tmp_path):
    before = hashlib.sha256(SNAP.read_bytes()).hexdigest()
    c, s = app_client(tmp_path, make_fetch(W, A))
    c.post("/api/collect-now")
    rows = live_rows(s.live_db)
    assert len(rows) == 8 and all(r["is_pilot"] == 1 and r["acquisition_mode"] == "manual" for r in rows)
    assert s.live_db != SNAP and hashlib.sha256(SNAP.read_bytes()).hexdigest() == before
    health = c.get("/api/health").json()
    assert health["assessed"]["request_outcomes"]["logical_requests"] == 2656      # assessed counts unchanged
    assert health["live"]["request_outcomes"]["success"] == 16
    assert set(c_["last_outcome"] for c_ in health["live"]["cities"].values()) == {"success"}


@pytest.mark.parametrize("body", [{"cities": ["Atlantis"]}, {"cities": ["Tashkent"]}, {"unexpected": 1}])
def test_unexpected_request_body_is_rejected_with_422_and_nothing_is_polled(tmp_path, body):
    calls = []
    c, s = app_client(tmp_path, make_fetch(W, A, calls))
    assert c.post("/api/collect-now", json=body).status_code == 422
    assert calls == [] and not s.live_db.exists()


def test_get_is_not_allowed(tmp_path):
    c, _ = app_client(tmp_path, make_fetch(W, A))
    assert c.get("/api/collect-now").status_code == 405


def test_duplicate_hour_is_reported_and_the_stored_row_is_unchanged(tmp_path):
    c, s = app_client(tmp_path, make_fetch(W, A))
    c.post("/api/collect-now")
    first = live_rows(s.live_db)
    r = c.post("/api/collect-now")
    b = r.json()
    assert r.status_code == 200 and b["status"] == "no_new_data" and b["counts"]["duplicate"] == 8
    assert b["new_observations"] == 0
    assert live_rows(s.live_db) == first                                            # nothing changed
    assert c.get("/api/health").json()["live"]["request_outcomes"]["duplicate"] == 8


def test_http_500_then_success_is_retried_and_stored(tmp_path):
    seen = {}

    def flaky(url, timeout):
        seen[url] = seen.get(url, 0) + 1
        if seen[url] == 1:
            return HttpResult(500, "server error", 5, "HTTP 500")
        return HttpResult(200, A if "air-quality" in url else W, 5, None)

    c, s = app_client(tmp_path, flaky)
    b = c.post("/api/collect-now").json()
    assert b["status"] == "complete" and b["counts"]["stored"] == 8 and b["retries"] == 16
    assert c.get("/api/health").json()["live"]["request_outcomes"]["retries"] == 16


def test_timeout_everywhere_returns_502_records_failed_runs_and_creates_no_observation(tmp_path):
    timeout = HttpResult(None, None, 10000, "TimeoutError: timed out")
    c, s = app_client(tmp_path, make_fetch(timeout, timeout))
    r = c.post("/api/collect-now")
    b = r.json()
    assert r.status_code == 502 and b["status"] == "failed" and b["reason_code"] == "upstream_unavailable"
    assert b["reason_codes"] == ["timeout"] and b["counts"]["failed"] == 8 and b["new_observations"] == 0
    assert all(e["reason_codes"] == ["timeout"] for e in b["cities"].values())
    assert live_rows(s.live_db) == []
    o = c.get("/api/health").json()["live"]["request_outcomes"]
    assert o["failed"] == 16 and o["success"] == 0                                   # audited, not valid data


def test_partial_failure_reports_each_city_and_keeps_the_successful_ones(tmp_path):
    down = HttpResult(503, "unavailable", 5, "HTTP 503")

    def one_city_down(url, timeout):
        if TASHKENT_LAT in url and "air-quality" not in url:
            return down
        return HttpResult(200, A if "air-quality" in url else W, 5, None)

    c, s = app_client(tmp_path, one_city_down)
    r = c.post("/api/collect-now")
    b = r.json()
    assert r.status_code == 200 and b["status"] == "partial"
    assert b["counts"] == {"stored": 7, "duplicate": 0, "quarantined": 0, "failed": 1}
    assert b["cities"]["Tashkent"] == {"outcome": "failed", "reason_codes": ["http_5xx"]}
    assert all(e["outcome"] == "stored" for n, e in b["cities"].items() if n != "Tashkent")
    assert len(live_rows(s.live_db)) == 7
    h = c.get("/api/health").json()["live"]
    assert h["cities"]["Tashkent"]["last_outcome"] == "failed" and h["cities"]["Nukus"]["last_outcome"] == "success"


def test_quarantined_record_is_reported_with_its_reason_and_not_stored_as_valid(tmp_path):
    bad = json.loads(A)
    bad["current"]["pm2_5"] = 5000.0                                                 # outside 0-1,000
    c, s = app_client(tmp_path, make_fetch(W, json.dumps(bad)))
    r = c.post("/api/collect-now")
    b = r.json()
    assert r.status_code == 200 and b["status"] == "no_new_data" and b["counts"]["quarantined"] == 8
    assert all(e["outcome"] == "quarantined" and e["reason_codes"] for e in b["cities"].values())
    assert live_rows(s.live_db) == []
    assert c.get("/api/health").json()["live"]["request_outcomes"]["quarantine_by_reason"][0]["n"] >= 8


def test_overlapping_request_returns_409_and_does_not_start_a_second_poll(tmp_path):
    started, release, calls = threading.Event(), threading.Event(), []

    def slow(url, timeout):
        calls.append(url)
        started.set()
        release.wait(10)
        return HttpResult(200, A if "air-quality" in url else W, 5, None)

    c, s = app_client(tmp_path, slow)
    first = {}
    t = threading.Thread(target=lambda: first.update(r=c.post("/api/collect-now")))
    t.start()
    assert started.wait(10)
    n_calls = len(calls)
    second = c.post("/api/collect-now")
    release.set()
    t.join(30)
    assert second.status_code == 409 and second.json()["status"] == "busy"
    assert len(calls) >= n_calls and first["r"].status_code == 200 and first["r"].json()["counts"]["stored"] == 8
    assert c.post("/api/collect-now").status_code == 200                              # lock released afterwards


def test_new_record_is_visible_in_health_and_advisory_after_collect(tmp_path):
    c, _ = app_client(tmp_path, make_fetch(W, A))
    assert c.get("/api/health").json()["live"]["stale_alert"] is True
    c.post("/api/collect-now")
    h = c.get("/api/health").json()["live"]
    assert h["stale_alert"] is False and h["stale_cities"] == []
    adv = c.get("/api/advisory").json()
    assert all(x["latest"]["pm2_5"] == 31.5 for x in adv["cities"])


@pytest.mark.parametrize("msg,code", [("TimeoutError: timed out", "timeout"), ("URLError: <urlopen error timed out>", "timeout"),
                                      ("HTTP 503", "http_5xx"), ("HTTP 404", "http_4xx"),
                                      ("URLError: <urlopen error [Errno 11001] getaddrinfo failed>", "network"),
                                      (None, "error")])
def test_reason_codes(msg, code):
    assert reason_code(msg) == code
