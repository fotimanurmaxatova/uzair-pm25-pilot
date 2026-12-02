"""Read-only services behind the CP4 API (decision 0013).  Nothing here writes to any database.
Coverage and run outcomes reuse the frozen monitoring code read-only; results are read from committed files."""
import json
import sqlite3
from collections import Counter
from datetime import timedelta
from pathlib import Path

from app.config import LABEL_ASSESSED, LABEL_LIVE, STALE_HOURS
from monitoring import coverage as cov
from monitoring import queries as q

FMT = "%Y-%m-%dT%H:%M:%SZ"


def meta(source):
    return {"source": source, "label": LABEL_LIVE if source == "live" else LABEL_ASSESSED}


def open_live(path):
    """Live demo database, read-only; None if it does not exist yet."""
    p = Path(path)
    return cov.open_ro(p) if p.is_file() else None


def age_hours(now, ts):
    return round((now - cov.parse(ts)).total_seconds() / 3600, 2)


def latest_observations(conn, source, limit, now):
    """Most recent stored observations of one source (is_pilot=0 assessed, 1 live), newest valid time first."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT c.name AS city, o.observation_hour_utc, o.collected_at_utc, o.pm2_5, o.pm10, o.nitrogen_dioxide, "
        "o.temperature_2m, o.relative_humidity_2m, o.wind_speed_ms, o.is_native_step, o.is_pilot, o.acquisition_mode "
        "FROM observations o JOIN cities c USING (city_id) WHERE o.is_pilot=? "
        "ORDER BY o.observation_hour_utc DESC, c.city_id LIMIT ?", (0 if source == "assessed" else 1, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["data_age_hours"] = age_hours(now, d["observation_hour_utc"])
        d["stale"] = d["data_age_hours"] > STALE_HOURS
        out.append(d)
    return out


def live_city_status(conn, cities, now):
    """Per city: latest live observation, its age and a stale flag.  Cities without a row are stale."""
    status = {c: {"latest_valid_utc": None, "data_age_hours": None, "stale": True} for c in cities}
    if conn is not None:
        for city, v in conn.execute("SELECT c.name, MAX(o.observation_hour_utc) FROM observations o "
                                    "JOIN cities c USING (city_id) WHERE o.is_pilot=1 GROUP BY c.city_id"):
            a = age_hours(now, v)
            status[city] = {"latest_valid_utc": v, "data_age_hours": a, "stale": a > STALE_HOURS}
    return status


def live_last_outcomes(conn, cities):
    """Per city: outcome of the most recent live collection, from the latest run of each endpoint.
    success | failed | quarantined | duplicate | not_collected.  (Ported from the project author's draft health
    logic; 'missed' is not used for manual runs: a city that was never polled is 'not_collected'.)"""
    out = {c: "not_collected" for c in cities}
    if conn is None:
        return out
    conn.row_factory = None
    for city in cities:
        runs = conn.execute(
            "SELECT r.endpoint, r.status, r.error_message FROM collection_runs r JOIN cities c USING (city_id) "
            "WHERE c.name=? AND r.is_pilot=1 ORDER BY r.started_at_utc DESC, r.run_id DESC", (city,)).fetchall()
        latest = {}
        for ep, st, msg in runs:
            latest.setdefault(ep, (st, msg))
        if not latest:
            continue
        statuses = {st for st, _ in latest.values()}
        if "failed" in statuses:
            out[city] = "failed"
        elif "quarantined" in statuses:
            out[city] = "quarantined"
        elif any(st == "rejected" and msg == "duplicate" for st, msg in latest.values()):
            out[city] = "duplicate"
        elif len(latest) == 2 and statuses == {"success"}:
            out[city] = "success"
        else:
            out[city] = "failed"
    return out


def poll_outcomes(cities, obs, runs):
    """complete / partial / failed / missed per hourly poll of the assessed window (as in monitoring.coverage)."""
    status = Counter()
    for k in range(cov.N_SLOTS):
        s = cov.START + k * cov.H
        n = sum(1 for c in cities if s in obs[c])
        st = ("missed" if not runs.get(s) else "complete" if n == len(cities) else "failed" if n == 0 else "partial")
        status[st] += 1
    return {k: status[k] for k in ("complete", "partial", "failed", "missed")}


def run_outcomes(conn, is_pilot):
    """Request-level outcomes of one partition (0 = assessed, 1 = live demo), straight from collection_runs.
    One collection_runs row = one logical request (city x endpoint); retries are counted inside it.
    Duplicates are runs the collector marked rejected with error_message 'duplicate' (not valid observations);
    quarantined runs are listed by reason from the quarantine table.  Nothing is written."""
    conn.row_factory = None
    total = ok = failed = dup = rej = quar = retries = 0
    failed_by = {}
    for status, msg, n, rt in conn.execute(
            "SELECT status, error_message, COUNT(*), COALESCE(SUM(retry_count), 0) FROM collection_runs "
            "WHERE is_pilot=? GROUP BY status, error_message", (int(is_pilot),)):
        total += n
        retries += rt
        if status == "success":
            ok += n
        elif status == "failed":
            failed += n
            failed_by[msg or "unknown"] = failed_by.get(msg or "unknown", 0) + n
        elif status == "rejected" and msg == "duplicate":
            dup += n
        elif status == "rejected":
            rej += n
        elif status == "quarantined":
            quar += n
    reasons = conn.execute(
        "SELECT q.reason_code, COUNT(*) FROM quarantine q JOIN collection_runs r USING (run_id) "
        "WHERE r.is_pilot=? GROUP BY q.reason_code ORDER BY 2 DESC, 1", (int(is_pilot),)).fetchall()
    return {"logical_requests": total, "success": ok, "failed": failed, "duplicate": dup,
            "rejected_other": rej, "quarantined": quar, "retries": retries, "http_attempts": total + retries,
            "failed_by_reason": [{"reason": k, "n": v} for k, v in sorted(failed_by.items(), key=lambda kv: (-kv[1], kv[0]))],
            "quarantine_by_reason": [{"reason": r, "n": n} for r, n in reasons]}


def assessed_health(conn):
    cities, obs, runs = cov.load(conn)
    total, quarantined, _ = q.quarantine_by_reason(conn)
    valid = sum(len(v) for v in obs.values())
    return {"valid_rows": valid, "possible_rows": cov.N_SLOTS * cov.N_CITIES,
            "polls": poll_outcomes(cities, obs, runs), "requests": total, "quarantined_requests": quarantined,
            "request_outcomes": run_outcomes(conn, 0),
            "latency_ms": [dict(zip(("endpoint", "n", "min", "median", "p95", "max"), r))
                           for r in q.latency_summary(conn)]}


def longest_gap(obs_city):
    best = gap = 0
    for k in range(cov.N_SLOTS):
        if cov.START + k * cov.H in obs_city:
            gap = 0
        else:
            gap += 1
            best = max(best, gap)
    return best


def native_valid_by_day(obs, cities):
    """Valid rows on the native three-hourly UTC grid per local day and city, with the possible count per city."""
    slots = [cov.START + k * cov.H for k in range(cov.N_SLOTS)]
    days = {}
    for s_ in slots:
        if cov.is_native(s_):
            days.setdefault(cov.loc(s_).date().isoformat(), []).append(s_)
    return [{"local_day": d, "possible_per_city": len(ts),
             "by_city": {c: sum(1 for t in ts if t in obs[c]) for c in cities}} for d, ts in sorted(days.items())]


def pairs_by_city(obs, cities):
    """Usable exact t -> t+6 h pairs per city and partition, hourly and native (same rule as monitoring.coverage)."""
    names = list(cov.partitions())
    out = {}
    for c in cities:
        out[c] = {kind: {n: cov.usable_pairs(obs[c], kind == "native")[n] for n in names}
                  for kind in ("hourly", "native")}
    return out


def assessed_coverage(conn):
    cities, obs, _ = cov.load(conn)
    slots = [cov.START + k * cov.H for k in range(cov.N_SLOTS)]
    native_slots = [s for s in slots if cov.is_native(s)]
    full = cov.theoretical()
    by_city = []
    for c in cities:
        hp, npairs = cov.usable_pairs(obs[c], False), cov.usable_pairs(obs[c], True)
        by_city.append({
            "city": c, "hourly_rows": sum(1 for s in slots if s in obs[c]), "hourly_possible": len(slots),
            "native_rows": sum(1 for s in native_slots if s in obs[c]), "native_possible": len(native_slots),
            "longest_gap_hours": longest_gap(obs[c]),
            "usable_pairs_test_hourly": hp["test"], "usable_pairs_test_native": npairs["test"]})
    pairs = {name: {"hourly": sum(cov.usable_pairs(obs[c], False)[name] for c in cities),
                    "hourly_max": full[False][name] * len(cities),
                    "native": sum(cov.usable_pairs(obs[c], True)[name] for c in cities),
                    "native_max": full[True][name] * len(cities)} for name in cov.partitions()}
    _, by_day = q.daily_valid_by_city(conn)
    valid = sum(len(v) for v in obs.values())
    return {"valid_rows": valid, "possible_rows": cov.N_SLOTS * cov.N_CITIES,
            "valid_pct": round(100 * valid / (cov.N_SLOTS * cov.N_CITIES), 1), "target_rows": cov.TARGET,
            "by_city": by_city, "valid_rows_by_local_day_and_city": by_day,
            "native_valid_by_local_day_and_city": native_valid_by_day(obs, cities),
            "eligible_pairs_by_city": pairs_by_city(obs, cities), "eligible_pairs_by_partition": pairs,
            "note": "Rows collected and usable forecast pairs are different quantities; pairs are not independent."}


DESCRIPTIVE_VARIABLES = (("pm2_5", "PM2.5", "µg/m³"), ("wind_speed_ms", "Wind speed", "m/s"),
                         ("relative_humidity_2m", "Relative humidity", "%"))


def descriptive_stats(conn):
    """Mean, median, standard deviation (sample, as a spreadsheet STDEV), minimum and maximum of the assessed
    primary rows: scheduled, not pilot, native three-hourly valid times.  The same five statistics as manual
    baseline V3.  Read-only SQL; a descriptive summary, not a CP3 inference result."""
    import statistics
    conn.row_factory = None
    out = []
    for col, label, unit in DESCRIPTIVE_VARIABLES:
        vals = [r[0] for r in conn.execute(
            f"SELECT {col} FROM observations WHERE is_pilot=0 AND acquisition_mode='scheduled' "
            "AND is_native_step=1 AND " + col + " IS NOT NULL")]      # col comes from the fixed tuple above
        out.append({"variable": label, "unit": unit, "n": len(vals), "mean": statistics.fmean(vals),
                    "median": statistics.median(vals), "sd": statistics.stdev(vals), "min": min(vals),
                    "max": max(vals)})
    return out


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


RULE_B_TEXT = {True: "Promising", False: "Not promising"}


def results(results_dir):
    """Committed CP3 results, read-only.  Nothing is recomputed (decision 0013 section 6)."""
    ev = read_json(Path(results_dir) / "evaluation" / "test_metrics.json")
    inf = read_json(Path(results_dir) / "inference" / "inference.json")
    rule_a, rule_b = inf["rule_a"], ev["rule_b"]
    return {
        "display": {"rule_a": rule_a["conclusion"].capitalize(),
                    "rule_b": RULE_B_TEXT[rule_b["promising"]],
                    "weather_adds_information": "Weather adds information: "
                                                + ("yes" if rule_b["weather_adds_information"] else "no")},
        "rule_a": rule_a, "rule_b": rule_b, "metrics": ev["metrics"], "pairs": ev["pairs"],
        "inference": inf["primary_native"], "evaluation_label": ev["label"],
        "disclosure": ("Exploratory pilot screening. Retrospective chronological holdout with a disclosed late "
                       "freeze and prior aggregate monitoring; not live forecasting, causal or health evidence.")}
