"""CP4 forecast adapter (decision 0013 sections 3 and 4).

Thin, read-only layer over the frozen CP3 code.  It
  * loads the two frozen models only after their SHA-256 matches freeze_manifest.json,
  * derives features with the frozen `analysis.data.derive_rows` (exact valid-time lags, no row-position matching),
  * refuses (returns "Unavailable" with a reason) instead of substituting a missing lag row,
  * never refits, retunes or recalculates preprocessing statistics.
It imports `analysis/` read-only and changes nothing in it.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from analysis import cutoffs as cut
from analysis import data, freeze
from analysis import modelling as m
from monitoring.coverage import parse
from monitoring.prepare import FEATURES

ROOT = Path(__file__).resolve().parents[1]
FREEZE_DIR = ROOT / "results" / "freeze"
FEATURE_SETS = ("full", "noweather")
FMT = "%Y-%m-%dT%H:%M:%SZ"


class ModelUnavailable(RuntimeError):
    """A frozen artefact is missing or does not match its hash.  Nothing is predicted."""


def load_models(freeze_dir=FREEZE_DIR):
    freeze_dir = Path(freeze_dir)
    try:
        manifest = json.loads((freeze_dir / freeze.MANIFEST_NAME).read_text(encoding="utf-8"))
        freeze.verify_artefacts(freeze_dir, manifest)
        bundles = {fs: freeze.load_model(freeze_dir / f"model_{fs}.pkl", manifest["artefacts_sha256"][f"model_{fs}.pkl"])
                   for fs in FEATURE_SETS}
    except (OSError, KeyError, ValueError, freeze.FreezeError) as exc:
        raise ModelUnavailable(str(exc)) from exc
    return {"bundles": bundles, "manifest": manifest, "freeze_label": manifest.get("label")}


def fetch_raw(conn, is_pilot):
    """All stored rows of one partition (0 = assessed snapshot, 1 = live demo database), oldest first.
    Same columns as analysis.data.load_raw, without the CP3 cut-off (this is not the analysis path)."""
    conn.row_factory = lambda cur, r: dict(zip([d[0] for d in cur.description], r))
    sel = ", ".join(f"o.{f}" for f in FEATURES)
    return conn.execute(
        f"SELECT c.name AS city, o.observation_hour_utc, o.collected_at_utc, o.weather_time_utc, {sel} "
        "FROM observations o JOIN cities c USING (city_id) WHERE o.is_pilot=? "
        "ORDER BY c.city_id, o.observation_hour_utc", (int(is_pilot),)).fetchall()


def _unavailable(reason, row=None):
    return {"status": "unavailable", "reason": reason,
            "origin_valid_utc": row["valid_utc"] if row else None}


def forecast_row(row, models, issued_at=None):
    """Forecast for one derived row (origin t) or an 'unavailable' record with the reason."""
    if not row["native"]:
        return _unavailable("origin is not on the native three-hourly UTC grid", row)
    if row["pm25_lag3"] is None:
        return _unavailable("no stored row at exactly t-3 h", row)
    if row["pm25_lag6"] is None:
        return _unavailable("no stored row at exactly t-6 h", row)
    if not data.features_available(row):
        return _unavailable("a lag row was received at or after the origin receipt time", row)
    issued = issued_at or datetime.now(timezone.utc)
    origin = row["valid_dt"]
    target = origin + 6 * cut.H
    out = {"status": "ok", "city": row["city"], "issued_at_utc": issued.strftime(FMT),
           "origin_valid_utc": row["valid_utc"], "origin_receipt_utc": row["receipt_utc"],
           "target_valid_utc": target.strftime(FMT), "freeze_tag": models["freeze_label"],
           "persistence": float(row["pm2_5"])}
    for fs, b in models["bundles"].items():
        try:
            value = float(m.predict(b["preprocessor"], b["estimator"], [row])[0])
        except (m.PreprocessError, ValueError) as exc:
            return _unavailable(f"features could not be prepared by the frozen preprocessing: {exc}", row)
        out[fs] = {"model_id": f"{fs}:{m.candidate_id(b['spec'])}", "forecast": value}
    return out


def forecast_city(derived, city, origin_utc, models, issued_at=None):
    """Forecast for `city` at the origin valid time (ISO string), from rows derived by analysis.data.derive_rows."""
    for r in derived:
        if r["city"] == city and r["valid_utc"] == origin_utc:
            return forecast_row(r, models, issued_at)
    return {"status": "unavailable", "reason": "no stored row for this city and origin time",
            "origin_valid_utc": origin_utc}


def derive(raw):
    return data.derive_rows(raw)
