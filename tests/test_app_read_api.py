"""CP4 read endpoints (decision 0013 sections 2, 5, 6 and 8): health, latest, coverage, results.
Uses the committed assessed snapshot (read-only) and temporary live databases; no network."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import ATTRIBUTION, DISCLAIMER, LABEL_ASSESSED, LABEL_LIVE, Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "snapshots" / "assessed_snapshot.db"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def client(tmp_path, now=NOW, live=None):
    return TestClient(create_app(Settings(live_db=live or tmp_path / "none.db", now_fn=lambda: now)))


def make_live(path, rows):
    """Minimal live database with the real schema (migrations applied) and given (city, valid, pm25) rows."""
    from uzair import db
    conn = db.connect(str(path))
    db.init_db(conn)
    conn.execute("INSERT INTO collector_versions(version, git_commit, registered_at_utc) VALUES ('t','t','x')")
    for i, (city, valid, pm) in enumerate(rows, 1):
        cid = conn.execute("SELECT city_id FROM cities WHERE name=?", (city,)).fetchone()[0]
        for ep in ("weather", "air_quality"):
            conn.execute("INSERT INTO collection_runs(run_id, city_id, endpoint, started_at_utc, http_status, "
                         "latency_ms, status, collector_version_id, acquisition_mode, is_pilot) "
                         "VALUES (?,?,?,?,200,5,'success',1,'manual',1)", (i * 2 + (ep == 'air_quality'), cid, ep, valid))
        conn.execute(
            "INSERT INTO observations(city_id, observation_hour_utc, weather_time_utc, collected_at_utc, "
            "weather_run_id, aq_run_id, wind_speed_ms, pm2_5, wind_speed_unit, aq_domain, aq_interval_s, "
            "weather_interval_s, is_native_step, acquisition_mode, is_pilot) "
            "VALUES (?,?,?,?,?,?,2.0,?,'m/s','cams_global',10800,3600,1,'manual',1)",
            (cid, valid, valid, valid, i * 2, i * 2 + 1, pm))
    conn.commit()
    conn.close()


def test_every_response_carries_attribution_and_disclaimer(tmp_path):
    c = client(tmp_path)
    for url in ("/api/health", "/api/coverage", "/api/results", "/api/observations/latest"):
        body = c.get(url).json()
        assert body["attribution"] == ATTRIBUTION and body["disclaimer"] == DISCLAIMER


def test_coverage_matches_the_approved_cp3_counts(tmp_path):
    b = client(tmp_path).get("/api/coverage").json()
    assert (b["valid_rows"], b["possible_rows"]) == (1311, 1344)
    test = b["eligible_pairs_by_partition"]["test"]
    assert (test["native"], test["native_max"], test["hourly"], test["hourly_max"]) == (88, 112, 302, 336)
    assert len(b["by_city"]) == 8 and all(c["usable_pairs_test_native"] == 11 for c in b["by_city"])
    assert b["meta"]["label"] == LABEL_ASSESSED


def test_health_reports_poll_outcomes_of_the_assessed_collection(tmp_path):
    h = client(tmp_path).get("/api/health").json()
    assert h["assessed"]["polls"] == {"complete": 163, "partial": 1, "failed": 2, "missed": 2}
    assert h["assessed"]["quarantined_requests"] == 0


def test_stale_city_alert_when_live_database_is_missing_or_old(tmp_path):
    h = client(tmp_path).get("/api/health").json()
    assert h["live"]["database_present"] is False and h["live"]["stale_alert"] is True
    assert len(h["live"]["stale_cities"]) == 8
    live = tmp_path / "live.db"
    make_live(live, [("Tashkent", "2026-12-01T11:00:00Z", 20.0), ("Nukus", "2026-12-01T08:00:00Z", 30.0)])
    h = client(tmp_path, live=live).get("/api/health").json()
    assert h["live"]["cities"]["Tashkent"]["stale"] is False
    assert h["live"]["cities"]["Nukus"]["stale"] is True            # 4 h old
    assert "Tashkent" not in h["live"]["stale_cities"] and "Nukus" in h["live"]["stale_cities"]


def test_latest_live_is_labelled_and_marks_stale_data(tmp_path):
    live = tmp_path / "live.db"
    make_live(live, [("Tashkent", "2026-12-01T11:00:00Z", 20.0), ("Nukus", "2026-12-01T08:00:00Z", 30.0)])
    b = client(tmp_path, live=live).get("/api/observations/latest?source=live").json()
    assert b["meta"]["label"] == LABEL_LIVE
    by = {o["city"]: o for o in b["observations"]}
    assert by["Tashkent"]["stale"] is False and by["Nukus"]["stale"] is True and by["Nukus"]["data_age_hours"] == 4.0
    assert all(o["is_pilot"] == 1 for o in b["observations"])


def test_latest_without_live_database_is_empty_not_an_error(tmp_path):
    b = client(tmp_path).get("/api/observations/latest?source=live").json()
    assert b["observations"] == [] and b["meta"]["label"] == LABEL_LIVE


@pytest.mark.parametrize("query", ["source=other", "limit=0", "limit=201", "limit=abc"])
def test_invalid_query_input_returns_422(tmp_path, query):
    assert client(tmp_path).get(f"/api/observations/latest?{query}").status_code == 422


def test_assessed_latest_is_not_live_data(tmp_path):
    b = client(tmp_path).get("/api/observations/latest?source=assessed&limit=5").json()
    assert len(b["observations"]) == 5 and all(o["is_pilot"] == 0 for o in b["observations"])
    assert b["meta"]["label"] == LABEL_ASSESSED


def test_results_endpoint_equals_committed_json_and_shows_rule_outcomes(tmp_path):
    b = client(tmp_path).get("/api/results").json()
    ev = json.loads((ROOT / "results/evaluation/test_metrics.json").read_text(encoding="utf-8"))
    inf = json.loads((ROOT / "results/inference/inference.json").read_text(encoding="utf-8"))
    assert b["metrics"] == ev["metrics"] and b["rule_b"] == ev["rule_b"] and b["rule_a"] == inf["rule_a"]
    assert b["inference"] == inf["primary_native"]
    assert b["display"] == {"rule_a": "No support", "rule_b": "Not promising",
                            "weather_adds_information": "Weather adds information: no"}
    assert "late freeze" in b["disclosure"] and "Exploratory" in b["disclosure"]


def test_read_endpoints_leave_the_assessed_snapshot_unchanged(tmp_path):
    before = hashlib.sha256(SNAP.read_bytes()).hexdigest()
    c = client(tmp_path)
    for url in ("/api/health", "/api/coverage", "/api/observations/latest?source=assessed", "/api/results"):
        assert c.get(url).status_code == 200
    assert hashlib.sha256(SNAP.read_bytes()).hexdigest() == before


def test_snapshot_connection_is_read_only():
    from monitoring.coverage import open_ro
    conn = open_ro(SNAP)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM observations")
    conn.close()
