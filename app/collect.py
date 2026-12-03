"""POST /api/collect-now logic (decision 0013 section 3).  Writes ONLY to the live demonstration database
(is_pilot=1, acquisition_mode='manual'); never to the assessed snapshot.  Reuses the frozen collector unchanged."""
import threading

from uzair import collector, db

ALL_FAILED_REASON = "upstream_unavailable"


def reason_code(message):
    """Map a stored collection_runs.error_message to a short reason code."""
    m = (message or "").lower()
    if "timed out" in m or "timeout" in m:
        return "timeout"
    if m.startswith("http 5"):
        return "http_5xx"
    if m.startswith("http 4"):
        return "http_4xx"
    if "urlerror" in m or "getaddrinfo" in m or "connection" in m or "name or service" in m:
        return "network"
    return "error"


def run_collection(settings, lock):
    """Poll the eight cities once.  Returns (http_status, body).  409 if a poll is already running."""
    if not lock.acquire(blocking=False):
        return 409, {"status": "busy", "detail": "a collection is already running; try again when it has finished"}
    try:
        conn = db.connect(settings.live_db)
        try:
            db.init_db(conn)
            before = conn.execute("SELECT COALESCE(MAX(run_id), 0) FROM collection_runs").fetchone()[0]
            kwargs = {}
            if settings.fetch is not None:
                kwargs["fetch"] = settings.fetch
            if settings.sleep is not None:
                kwargs["sleep"] = settings.sleep
            started = collector.now_iso()
            outcomes = collector.collect_all(conn, is_pilot=1, mode="manual", **kwargs)
            finished = collector.now_iso()
            failed_runs = conn.execute(
                "SELECT c.name, r.endpoint, r.error_message, r.retry_count FROM collection_runs r "
                "JOIN cities c USING (city_id) WHERE r.run_id > ? AND r.status='failed' ORDER BY r.run_id",
                (before,)).fetchall()
            quarantined = conn.execute(
                "SELECT c.name, q.reason_code FROM quarantine q JOIN collection_runs r USING (run_id) "
                "JOIN cities c USING (city_id) WHERE r.run_id > ? ORDER BY q.quarantine_id", (before,)).fetchall()
            retries = conn.execute("SELECT COALESCE(SUM(retry_count), 0) FROM collection_runs WHERE run_id > ?",
                                   (before,)).fetchone()[0]
        finally:
            conn.close()
    finally:
        lock.release()

    cities = {}
    for name, outcome in outcomes.items():
        entry = {"outcome": "failed" if outcome.startswith("error") else outcome}
        if outcome == "failed":
            codes = sorted({reason_code(r["error_message"]) for r in failed_runs if r["name"] == name})
            entry["reason_codes"] = codes
        elif outcome.startswith("error"):
            entry["reason_codes"] = ["internal_error"]
        elif outcome == "quarantined":
            entry["reason_codes"] = sorted({q["reason_code"] for q in quarantined if q["name"] == name})
        cities[name] = entry
    counts = {k: sum(1 for c in cities.values() if c["outcome"] == k)
              for k in ("stored", "duplicate", "quarantined", "failed")}
    n = len(cities)
    body = {"cities": cities, "counts": counts, "retries": retries, "started_at_utc": started,
            "finished_at_utc": finished, "new_observations": counts["stored"],
            "read_back": "GET /api/observations/latest?source=live"}
    if counts["failed"] == n:
        all_codes = sorted({c for e in cities.values() for c in e.get("reason_codes", [])})
        return 502, {**body, "status": "failed", "reason_code": ALL_FAILED_REASON, "reason_codes": all_codes}
    if counts["stored"] == n:
        status = "complete"
    elif counts["stored"] > 0:
        status = "partial"
    else:
        status = "no_new_data"
    return 200, {**body, "status": status}


def new_lock():
    return threading.Lock()
