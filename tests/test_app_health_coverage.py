"""CP4 step 2 closing tests (decision 0013 sections 2, 3 and 8): request-level outcomes in /api/health
(success, failed, duplicate and quarantined shown separately) and the per-city / per-day / native / eligible-pair
views in /api/coverage.  Real assessed snapshot (read-only) plus temporary live databases; no network."""
import sqlite3

from app.config import Settings
from tests.test_app_read_api import SNAP, client, make_live  # noqa: F401  (SNAP kept for clarity)


def add_runs(path, runs):
    """Append runs to a live test database: (status, error_message, retry_count, quarantine reason or None)."""
    conn = sqlite3.connect(path)
    cid = conn.execute("SELECT city_id FROM cities ORDER BY city_id LIMIT 1").fetchone()[0]
    for i, (status, msg, retries, reason) in enumerate(runs, 1000):
        conn.execute("INSERT INTO collection_runs(run_id, city_id, endpoint, started_at_utc, http_status, latency_ms, "
                     "retry_count, status, error_message, collector_version_id, acquisition_mode, is_pilot) "
                     "VALUES (?,?,'weather','2026-12-01T11:00:00Z',?,5,?,?,?,1,'manual',1)",
                     (i, cid, 200 if status != "failed" else None, retries, status, msg))
        if reason:
            conn.execute("INSERT INTO quarantine(run_id, reason_code, detail, quarantined_at_utc) "
                         "VALUES (?,?,'t','2026-12-01T11:00:00Z')", (i, reason))
    conn.commit()
    conn.close()


def test_assessed_request_outcomes_reconcile_with_the_accepted_figures(tmp_path):
    o = client(tmp_path).get("/api/health").json()["assessed"]["request_outcomes"]
    # Module Leader accepted 2026-11-16: 2,656 + 88 = 2,744 attempts; 2,656 - 26 = 2,630 successful requests
    assert (o["logical_requests"], o["retries"], o["http_attempts"]) == (2656, 88, 2744)
    assert (o["success"], o["failed"]) == (2630, 26)
    assert (o["duplicate"], o["quarantined"], o["rejected_other"]) == (0, 0, 0)
    assert sum(r["n"] for r in o["failed_by_reason"]) == 26
    assert {"reason": "HTTP 503", "n": 8} in o["failed_by_reason"]
    assert o["quarantine_by_reason"] == []


def test_live_outcomes_separate_success_failed_duplicate_and_quarantined(tmp_path):
    live = tmp_path / "live.db"
    make_live(live, [("Tashkent", "2026-12-01T11:00:00Z", 20.0)])           # 2 successful runs
    add_runs(live, [("failed", "HTTP 503", 3, None), ("failed", "URLError: timed out", 3, None),
                    ("rejected", "duplicate", 0, None),
                    ("quarantined", "pm_inconsistent", 0, "pm_inconsistent"),
                    ("quarantined", "stale", 0, "stale")])
    o = client(tmp_path, live=live).get("/api/health").json()["live"]["request_outcomes"]
    assert (o["success"], o["failed"], o["duplicate"], o["quarantined"], o["rejected_other"]) == (2, 2, 1, 2, 0)
    assert o["logical_requests"] == 7 and o["retries"] == 6 and o["http_attempts"] == 13
    assert {r["reason"]: r["n"] for r in o["quarantine_by_reason"]} == {"pm_inconsistent": 1, "stale": 1}
    assert {r["reason"] for r in o["failed_by_reason"]} == {"HTTP 503", "URLError: timed out"}


def test_duplicate_is_not_counted_as_quarantined_or_failed(tmp_path):
    live = tmp_path / "live.db"
    make_live(live, [])
    add_runs(live, [("rejected", "duplicate", 0, None)])
    o = client(tmp_path, live=live).get("/api/health").json()["live"]["request_outcomes"]
    assert (o["duplicate"], o["quarantined"], o["failed"], o["success"]) == (1, 0, 0, 0)


def test_live_outcomes_are_none_without_a_live_database(tmp_path):
    h = client(tmp_path).get("/api/health").json()
    assert h["live"]["request_outcomes"] is None and h["live"]["database_present"] is False


def test_assessed_outcomes_never_include_live_runs(tmp_path):
    live = tmp_path / "live.db"
    make_live(live, [("Tashkent", "2026-12-01T11:00:00Z", 20.0)])
    h = client(tmp_path, live=live).get("/api/health").json()
    assert h["assessed"]["request_outcomes"]["logical_requests"] == 2656
    assert h["live"]["request_outcomes"]["logical_requests"] == 2


def test_coverage_native_rows_by_local_day_and_city(tmp_path):
    b = client(tmp_path).get("/api/coverage").json()
    days = b["native_valid_by_local_day_and_city"]
    assert len(days) == 7 and all(d["possible_per_city"] == 8 for d in days)
    assert days[0]["local_day"] == "2026-11-02" and days[-1]["local_day"] == "2026-11-08"
    for c in b["by_city"]:
        assert sum(d["by_city"][c["city"]] for d in days) == c["native_rows"]
        assert c["native_rows"] <= c["native_possible"] == 56
    # all stored rows are valid rows: the native count cannot exceed the hourly count
    assert all(c["native_rows"] <= c["hourly_rows"] for c in b["by_city"])


def test_eligible_pairs_by_city_match_the_partition_totals(tmp_path):
    b = client(tmp_path).get("/api/coverage").json()
    per_city = b["eligible_pairs_by_city"]
    assert len(per_city) == 8
    for part, tot in b["eligible_pairs_by_partition"].items():
        assert sum(v["native"][part] for v in per_city.values()) == tot["native"]
        assert sum(v["hourly"][part] for v in per_city.values()) == tot["hourly"]
    assert all(v["native"]["test"] == 11 for v in per_city.values())
    assert sum(v["hourly"]["test"] for v in per_city.values()) == 302
    assert set(next(iter(per_city.values()))["native"]) == {
        "train_final", "cv1_train", "cv1_valid", "cv2_train", "cv2_valid", "cv3_train", "cv3_valid", "test"}


def test_coverage_note_keeps_rows_and_pairs_distinct(tmp_path):
    b = client(tmp_path).get("/api/coverage").json()
    assert "different quantities" in b["note"] and "not independent" in b["note"]
