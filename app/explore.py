"""Chart datasets for the CP4 dashboard (decision 0015).  Everything here is read-only and descriptive: SQL over
the assessed snapshot opened `mode=ro`, or committed files under results/.  Nothing is refitted and no CP3 result
is recomputed; the within-city slopes below are descriptive and are tested to equal the committed Q1, Q2 and Q4
estimates, which uses the same sample definition."""
import csv
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

from analysis import cutoffs as cut
from app import services as svc

TZ = timedelta(hours=5)                     # Asia/Tashkent, no daylight saving
CLASS_HOURS = (8, 17)                       # local 08:00-17:59 (analysis protocol)
PRIMARY_SQL = ("SELECT c.name, o.observation_hour_utc, o.pm2_5, o.wind_speed_ms, o.relative_humidity_2m "
               "FROM observations o JOIN cities c USING (city_id) "
               "WHERE o.is_pilot=0 AND o.acquisition_mode='scheduled' AND o.is_native_step=1 "
               "AND o.pm2_5 IS NOT NULL AND o.wind_speed_ms IS NOT NULL AND o.relative_humidity_2m IS NOT NULL "
               "ORDER BY c.city_id, o.observation_hour_utc")


def _utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def primary_rows(conn):
    """Assessed primary rows (native three-hourly, scheduled, not pilot) with local-time fields."""
    conn.row_factory = None
    out = []
    for city, hour, pm, wind, hum in conn.execute(PRIMARY_SQL):
        t = _utc(hour)
        lt = t + TZ
        out.append({"city": city, "utc": t, "local_hour": lt.hour, "local_date": lt.date(),
                    "weekday": lt.weekday() < 5, "pm": pm, "wind": wind, "hum": hum,
                    "test": t >= cut.TEST_START_UTC})
    return out


def within_city_slope(rows, xkey, ykey):
    """OLS slope of y on x with city fixed effects (= slope of the city-centred data); the descriptive twin of Q1/Q2."""
    by = {}
    for r in rows:
        by.setdefault(r["city"], []).append(r)
    sxy = sxx = 0.0
    pts = []
    for rs in by.values():
        mx = statistics.fmean(r[xkey] for r in rs)
        my = statistics.fmean(r[ykey] for r in rs)
        for r in rs:
            dx, dy = r[xkey] - mx, r[ykey] - my
            sxy += dx * dy
            sxx += dx * dx
            pts.append((dx, dy))
    return sxy / sxx, pts


def by_city(rows):
    out = []
    for c in dict.fromkeys(r["city"] for r in rows):
        v = [r["pm"] for r in rows if r["city"] == c]
        out.append({"city": c, "n": len(v), "mean": statistics.fmean(v), "median": statistics.median(v),
                    "min": min(v), "max": max(v)})
    return out


def time_series(rows):
    """Mean PM2.5 over the eight cities at every native valid time (one point per time; cities not independent)."""
    by = {}
    for r in rows:
        by.setdefault(r["utc"], []).append(r["pm"])
    return [{"utc": t, "mean": statistics.fmean(v), "n": len(v), "test": t >= cut.TEST_START_UTC}
            for t, v in sorted(by.items())]


def daily(rows):
    """Mean PM2.5 per local day (native rows, all cities); the held-out weekend is flagged."""
    by = {}
    for r in rows:
        by.setdefault(r["local_date"], []).append(r)
    return [{"label": f"{d.day} Nov", "date": d.isoformat(), "mean": statistics.fmean(x["pm"] for x in v), "n": len(v),
             "test": all(x["test"] for x in v)} for d, v in sorted(by.items())]


def diurnal(rows):
    by = {}
    for r in rows:
        by.setdefault(r["local_hour"], []).append(r["pm"])
    return [{"local_hour": h, "mean": statistics.fmean(v), "n": len(v)} for h, v in sorted(by.items())]


def histogram(rows, width=5, top=65):
    edges = list(range(0, top + width, width))
    counts = [0] * (len(edges) - 1)
    for r in rows:
        i = min(int(r["pm"] // width), len(counts) - 1)
        counts[i] += 1
    return [{"lo": edges[i], "hi": edges[i + 1], "n": counts[i]} for i in range(len(counts))]


def class_hours(rows, threshold=35):
    """Share of PM2.5 >= threshold in class hours vs other hours, weekdays only (the Q4 sample), plus the
    city fixed-effects difference in percentage points (the descriptive twin of Q4)."""
    wk = [dict(r, high=100.0 * (r["pm"] >= threshold), cls=1.0 * (CLASS_HOURS[0] <= r["local_hour"] <= CLASS_HOURS[1]))
          for r in rows if r["weekday"]]
    share = {}
    for name, flag in (("Class hours (08:00-17:59)", 1.0), ("Other hours", 0.0)):
        sel = [r for r in wk if r["cls"] == flag]
        share[name] = {"n": len(sel), "high": sum(r["high"] > 0 for r in sel),
                       "pct": 100.0 * sum(r["high"] > 0 for r in sel) / len(sel)}
    slope, _ = within_city_slope(wk, "cls", "high")
    return {"groups": share, "fe_difference_pp": slope, "n": len(wk)}


def live_series(conn):
    """Mean PM2.5 across cities at each live valid time (empty list when there is no live data)."""
    if conn is None:
        return []
    conn.row_factory = None
    by = {}
    for hour, pm in conn.execute("SELECT o.observation_hour_utc, o.pm2_5 FROM observations o "
                                 "WHERE o.is_pilot=1 AND o.pm2_5 IS NOT NULL ORDER BY o.observation_hour_utc"):
        by.setdefault(hour, []).append(pm)
    return [{"utc": _utc(h), "mean": statistics.fmean(v), "n": len(v)} for h, v in sorted(by.items())]


def predictions(results_dir):
    """Committed held-out predictions (88 rows): observed target and the three models' predictions."""
    path = Path(results_dir) / "evaluation" / "test_predictions.csv"
    with open(path, encoding="utf-8", newline="") as fh:
        return [{"city": r["city"], "target": float(r["target"]), "full": float(r["pred_full"]),
                 "noweather": float(r["pred_noweather"]), "persistence": float(r["pred_persistence"])}
                for r in csv.DictReader(fh)]


def q3_sensitivity(inference):
    """Labelled Q3 wind estimates of the committed sensitivity runs (same values as Rule A's nine estimates)."""
    sens = inference["sensitivity"]
    out = [(f"Leave out {day[5:]}", r["Q3"]["estimate"]) for day, r in sens["leave_one_day_out"].items()]
    out.append(("Weekdays only", sens["weekday_only"]["Q3"]["estimate"]))
    out.append(("All eligible hourly rows", sens["all_eligible_hourly_rows"]["Q3"]["estimate"]))
    return out


def committed_extras(results_dir):
    d = Path(results_dir)
    inference = svc.read_json(d / "inference" / "inference.json")
    return {"q3_sensitivity": q3_sensitivity(inference), "rule_a": inference["rule_a"],
            "bootstrap": svc.read_json(d / "evaluation" / "block_bootstrap.json"),
            "errors": svc.read_json(d / "evaluation" / "error_analysis.json"),
            "loco": svc.read_json(d / "evaluation" / "loco.json")}


def collect(snap, live, results_dir):
    """Everything the chart sections need, from one read-only pass."""
    rows = primary_rows(snap)
    wind_slope, wind_pts = within_city_slope(rows, "wind", "pm")
    hum_slope, hum_pts = within_city_slope(rows, "hum", "pm")
    return {"n": len(rows), "by_city": by_city(rows), "series": time_series(rows), "daily": daily(rows), "diurnal": diurnal(rows),
            "hist": histogram(rows), "class": class_hours(rows), "wind": {"slope": wind_slope, "pts": wind_pts},
            "hum": {"slope": hum_slope, "pts": hum_pts}, "live_series": live_series(live),
            "predictions": predictions(results_dir), **committed_extras(results_dir)}
