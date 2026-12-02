"""CP4 stakeholder-value measures V1-V4 (decision 0013 section 7).  Run from the repository root:

    python -m tools.measure_value              # mocked HTTP, no network: writes results/cp4/value_measures.json
    python -m tools.measure_value --real 2     # also 1-5 real collect-now polls (needs internet; polite: 16 calls each)

V1 and V2 use temporary databases and mocked responses (tests/fixtures).  Nothing here touches the assessed snapshot
or data/live.db.  V4 is read from committed evaluation outputs; no model is selected, refitted or re-scored."""
import argparse
import hashlib
import json
import platform
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient            # noqa: E402

from app.config import Settings                      # noqa: E402
from app.main import create_app                      # noqa: E402
from uzair import collector, db                      # noqa: E402
from uzair.collector import HttpResult               # noqa: E402

FIX = ROOT / "tests" / "fixtures"
W, A = (FIX / "weather_ok.json").read_text(encoding="utf-8"), (FIX / "aq_ok.json").read_text(encoding="utf-8")
BASELINE = {"V1_seconds": 87.14, "V1_entries": 10, "V2_wrong": 1, "V2_entries": 10, "V3_manual_steps": 30,
            "source": "docs/baseline/manual-baseline.md (one attempt, 5 cities, PM2.5 and wind speed)"}


def _mock(weather=W, aq=A, stamps=None):
    def fetch(url, timeout):
        res = HttpResult(200, aq if "air-quality" in url else weather, 1, None)
        if stamps is not None:
            stamps.append(time.perf_counter())         # the moment this response has been received
        return res
    return fetch


def measure_v1(runs=30, real=False):
    """Seconds from the moment a city's last API response has been received (air-quality call) to the moment its
    record is returned by GET /api/observations/latest.  Processing time only: network time is excluded."""
    values = []
    for _ in range(runs):
        with tempfile.TemporaryDirectory() as d:
            stamps = []
            inner = collector.http_get if real else None
            if real:
                def fetch(url, timeout, inner=inner):
                    res = inner(url, timeout)
                    stamps.append(time.perf_counter())
                    return res
            else:
                fetch = _mock(stamps=stamps)
            s = Settings(live_db=Path(d) / "live.db", fetch=fetch, sleep=lambda x: None)
            c = TestClient(create_app(s))
            c.post("/api/collect-now")
            r = c.get("/api/observations/latest?source=live")
            visible = time.perf_counter()
            n = len(r.json()["observations"])
            if not real and n == 8 and len(stamps) == 16:
                values += [visible - stamps[2 * i + 1] for i in range(8)]        # per city: weather call, then AQ call
            elif real and n:
                values += [visible - stamps[-1]] * n                              # conservative: last response of the poll
    return {"unit": "seconds", "n": len(values), "runs": runs, "median": statistics.median(values),
            "p95": sorted(values)[int(0.95 * (len(values) - 1))], "max": max(values), "mode": "real" if real else "mocked"}


def _patch(body, **fields):
    d = json.loads(body)
    for k, v in fields.items():
        d["current"][k] = v
    return json.dumps(d)


def _unit(body, key, unit):
    d = json.loads(body)
    d["current_units"][key] = unit
    return json.dumps(d)


SEEDED = [  # (name, weather body, air-quality body): each must NOT produce a stored observation
    ("humidity below 0", _patch(W, relative_humidity_2m=-1), A),
    ("humidity above 100", _patch(W, relative_humidity_2m=101), A),
    ("humidity not a number", _patch(W, relative_humidity_2m="abc"), A),
    ("negative wind speed", _patch(W, wind_speed_10m=-0.1), A),
    ("missing wind speed", _patch(W, wind_speed_10m=None), A),
    ("wind in km/h", _unit(W, "wind_speed_10m", "km/h"), A),
    ("wind direction above 360", _patch(W, wind_direction_10m=361), A),
    ("temperature above 60", _patch(W, temperature_2m=61), A),
    ("pressure below 700", _patch(W, surface_pressure=699), A),
    ("pressure in kPa", _unit(W, "surface_pressure", "kPa"), A),
    ("negative precipitation", _patch(W, precipitation=-0.5), A),
    ("weather bad timestamp", _patch(W, time="x"), A),
    ("weather not JSON", "<html>error</html>", A),
    ("weather without current", json.dumps({"latitude": 41.3}), A),
    ("PM2.5 negative", W, _patch(A, pm2_5=-1)),
    ("PM2.5 above 1000", W, _patch(A, pm2_5=1001)),
    ("PM2.5 missing", W, _patch(A, pm2_5=None)),
    ("PM2.5 greater than PM10", W, _patch(A, pm2_5=60.0, pm10=48.0)),
    ("PM2.5 wrong unit", W, _unit(A, "pm2_5", "mg/m³")),
    ("NO2 negative", W, _patch(A, nitrogen_dioxide=-1)),
    ("air quality not JSON", W, "not json"),
    ("air quality without current", W, json.dumps({"latitude": 41.3})),
    ("weather and air-quality times 3 h apart", _patch(W, time=json.loads(W)["current"]["time"] + 10800), A),
]
CONTROLS = [  # valid boundary inputs: each MUST be stored (no false alarm)
    ("humidity 0", _patch(W, relative_humidity_2m=0), A),
    ("humidity 100", _patch(W, relative_humidity_2m=100), A),
    ("PM2.5 0", W, _patch(A, pm2_5=0)),
    ("PM2.5 equal to PM10", W, _patch(A, pm2_5=48.0, pm10=48.0)),
    ("unmodified fixture", W, A),
]


def _run_case(weather, aq):
    with tempfile.TemporaryDirectory() as d:
        conn = db.connect(Path(d) / "t.db")
        db.init_db(conn)
        try:
            out = collector.collect_all(conn, is_pilot=1, mode="manual", fetch=_mock(weather, aq), sleep=lambda x: None)
            stored = conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
            reasons = sorted({r[0] for r in conn.execute("SELECT reason_code FROM quarantine")})
        finally:
            conn.close()
    return out, stored, reasons


def measure_v2(snapshot=ROOT / "snapshots" / "assessed_snapshot.db"):
    import sqlite3
    seeded = []
    for name, w, a in SEEDED:
        out, stored, reasons = _run_case(w, a)
        seeded.append({"case": name, "caught": stored == 0 and "stored" not in out.values(), "outcomes": sorted(set(out.values())),
                       "reason_codes": reasons})
    controls = []
    for name, w, a in CONTROLS:
        out, stored, _ = _run_case(w, a)
        controls.append({"case": name, "accepted": stored == 8})
    con = sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True)
    try:
        valid = con.execute("SELECT COUNT(*) FROM observations WHERE is_pilot=0 AND acquisition_mode='scheduled'").fetchone()[0]
        quarantined = con.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
        requests = con.execute("SELECT COUNT(*) FROM collection_runs WHERE is_pilot=0").fetchone()[0]
    finally:
        con.close()
    caught = sum(c["caught"] for c in seeded)
    return {"seeded_total": len(seeded), "seeded_caught": caught, "seeded_caught_share": caught / len(seeded),
            "controls_total": len(controls), "controls_accepted": sum(c["accepted"] for c in controls),
            "seeded_cases": seeded, "control_cases": controls,
            "assessed_quarantined_records": quarantined, "assessed_valid_rows": valid, "assessed_logical_requests": requests,
            "assessed_quarantine_rate_of_valid_rows": quarantined / valid,
            "note": ("The frozen collector does not apply the stale-timestamp and location-echo checks; they are audited "
                     "after collection (decision 0008) and are not in the seeded set. Seeded and assessed denominators "
                     "differ and are not a like-for-like comparison.")}


def measure_v3():
    return {"baseline_manual_steps": BASELINE["V3_manual_steps"],
            "baseline_breakdown": "2 columns x 5 statistics (mean, median, SD, min, max) x 3 actions (select, formula, Enter)",
            "dashboard_manual_analysis_steps": 0, "dashboard_navigation_steps": 1,
            "evidence": "GET / returns the descriptive statistics table (tests/test_app_dashboard.py, tests/test_cp4_value.py)"}


def measure_v4():
    ev = json.loads((ROOT / "results/evaluation/test_metrics.json").read_text(encoding="utf-8"))
    bb = json.loads((ROOT / "results/evaluation/block_bootstrap.json").read_text(encoding="utf-8"))
    m = ev["metrics"]
    best = min(("full", "noweather"), key=lambda k: m[k]["rmse"])
    return {"baseline_persistence_rmse": m["persistence"]["rmse"], "best_frozen_model_by_test_rmse": best,
            "note": "The best-by-test label is descriptive only; the frozen choice and Rule B are unchanged (decision 0013 section 7).",
            "models": {k: {"rmse": m[k]["rmse"], "skill_vs_persistence": m[k]["skill_vs_persistence"],
                           "skill_ci95_indicative": bb["skill"][k]["ci95"],
                           "rmse_diff_vs_persistence": bb["comparisons"][f"{k}_minus_persistence"]["rmse_difference"],
                           "rmse_diff_ci95_indicative": bb["comparisons"][f"{k}_minus_persistence"]["ci95"]}
                       for k in ("full", "noweather")},
            "pairs": ev["pairs"]["eligible_pairs"], "rule_b_promising": ev["rule_b"]["promising"],
            "sources": ["results/evaluation/test_metrics.json", "results/evaluation/block_bootstrap.json"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=int, default=30, help="mocked collect-now runs for V1 (default 30)")
    ap.add_argument("--real", type=int, default=0, help="also N real polls (max 5) against Open-Meteo")
    ap.add_argument("--out", default=str(ROOT / "results" / "cp4" / "value_measures.json"))
    a = ap.parse_args(argv)
    result = {"generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "python": platform.python_version(), "platform": platform.platform(), "baseline": BASELINE,
              "V1": {"mocked": measure_v1(a.runs)}, "V2": measure_v2(), "V3": measure_v3(), "V4": measure_v4()}
    result["V1"]["definition"] = ("median seconds from a city's last API response being received to its record being "
                                  "returned by GET /api/observations/latest; processing only, network excluded; the "
                                  "manual baseline (87.14 s for 10 entries) has different timing boundaries, so the "
                                  "comparison is indicative, not equivalent")
    if a.real:
        result["V1"]["real"] = measure_v1(min(a.real, 5), real=True)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, indent=1, ensure_ascii=False)
    out.write_text(text + "\n", encoding="utf-8")
    out.with_suffix(".sha256").write_text(hashlib.sha256((text + "\n").encode()).hexdigest() + "\n", encoding="utf-8")
    v1, v2 = result["V1"]["mocked"], result["V2"]
    print(f"V1 mocked median {v1['median'] * 1000:.1f} ms (p95 {v1['p95'] * 1000:.1f} ms, n={v1['n']}) vs manual {BASELINE['V1_seconds']} s")
    print(f"V2 seeded caught {v2['seeded_caught']}/{v2['seeded_total']}; controls accepted {v2['controls_accepted']}/{v2['controls_total']}; "
          f"assessed quarantine {v2['assessed_quarantined_records']}/{v2['assessed_valid_rows']} valid rows")
    print(f"V3 manual analysis steps 30 -> {result['V3']['dashboard_manual_analysis_steps']}")
    print(f"V4 persistence RMSE {result['V4']['baseline_persistence_rmse']:.4f}; wrote {out}")
    return result


if __name__ == "__main__":
    main()
