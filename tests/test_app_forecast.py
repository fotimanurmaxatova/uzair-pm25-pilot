"""CP4 spike and unit tests for app/forecast.py (decision 0013 sections 3, 4 and 8, items 9-11).
Real-snapshot test: the adapter must reproduce the committed single-evaluation predictions exactly."""
import csv
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

from analysis import data, freeze
from app import forecast as fc
from monitoring.coverage import open_ro
from tests.cp3_synth import SELECTED, all_and_dev

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "snapshots" / "assessed_snapshot.db"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def synthetic_models():
    all_rows, dev = all_and_dev()
    bundles = freeze.fit_frozen_models(dev, SELECTED)
    models = {"bundles": {fs: {k: b[k] for k in ("feature_set", "spec", "preprocessor", "estimator")}
                          for fs, b in bundles.items()}, "manifest": {}, "freeze_label": "synthetic"}
    return all_rows, models


def test_adapter_reproduces_committed_test_predictions():
    models = fc.load_models()
    conn = open_ro(SNAP)
    try:
        derived = fc.derive(fc.fetch_raw(conn, is_pilot=0))
    finally:
        conn.close()
    with open(ROOT / "results" / "evaluation" / "test_predictions.csv", newline="", encoding="utf-8") as f:
        committed = list(csv.DictReader(f))
    assert len(committed) == 88
    for c in committed:
        out = fc.forecast_city(derived, c["city"], c["valid_utc"], models, NOW)
        assert out["status"] == "ok"
        assert out["full"]["forecast"] == pytest.approx(float(c["pred_full"]), abs=1e-9)
        assert out["noweather"]["forecast"] == pytest.approx(float(c["pred_noweather"]), abs=1e-9)
        assert out["persistence"] == pytest.approx(float(c["pred_persistence"]), abs=1e-9)
        assert out["target_valid_utc"] == c["target_valid_utc"]


def test_hash_mismatch_makes_models_unavailable(tmp_path):
    d = tmp_path / "freeze"
    shutil.copytree(fc.FREEZE_DIR, d)
    with open(d / "model_full.pkl", "ab") as f:
        f.write(b"x")
    with pytest.raises(fc.ModelUnavailable):
        fc.load_models(d)


def test_missing_freeze_directory_is_unavailable(tmp_path):
    with pytest.raises(fc.ModelUnavailable):
        fc.load_models(tmp_path / "nothing")


def test_missing_exact_time_lag_is_unavailable_with_reason():
    all_rows, models = synthetic_models()
    origin = next(r for r in all_rows if r["native"] and r["pm25_lag3"] is not None and r["pm25_lag6"] is not None)
    drop_t = origin["valid_dt"] - 3 * data.cut.H
    raw = [{**{k: v for k, v in r.items()}} for r in all_rows]
    kept = [r for r in raw if not (r["city"] == origin["city"] and r["valid_dt"] == drop_t)]
    # rebuild raw-like rows for derive(): reuse the original raw columns
    raw_cols = ["city", "observation_hour_utc", "collected_at_utc", "weather_time_utc"] + list(fc.FEATURES)
    src = [{**{c: (r["valid_utc"] if c == "observation_hour_utc" else r["receipt_utc"] if c == "collected_at_utc"
                   else r[c]) for c in raw_cols if c in r or c in ("observation_hour_utc", "collected_at_utc")}}
           for r in kept]
    out = fc.forecast_city(fc.derive(src), origin["city"], origin["valid_utc"], models, NOW)
    assert out["status"] == "unavailable" and "t-3" in out["reason"]


def test_future_values_do_not_change_forecast():
    all_rows, models = synthetic_models()
    origin = next(r for r in all_rows if r["native"] and fc.data.features_available(r) and r["valid_dt"].day == 5)
    base = fc.forecast_row(origin, models, NOW)
    changed = dict(origin, target_pm25_t6=999.0, target_receipt_utc="2026-12-31T00:00:00Z")
    assert fc.forecast_row(changed, models, NOW)["full"] == base["full"]
    assert fc.forecast_row(changed, models, NOW)["noweather"] == base["noweather"]


def test_snapshot_sha256_unchanged_by_reading():
    before = hashlib.sha256(SNAP.read_bytes()).hexdigest()
    conn = open_ro(SNAP)
    try:
        fc.derive(fc.fetch_raw(conn, 0))
        with pytest.raises(Exception):
            conn.execute("DELETE FROM observations")
    finally:
        conn.close()
    assert hashlib.sha256(SNAP.read_bytes()).hexdigest() == before
