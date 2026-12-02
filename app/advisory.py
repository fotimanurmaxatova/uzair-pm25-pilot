"""Advisory view (decision 0013 sections 4 and 5).  Read-only over the live demonstration database.
Default value = latest observed modelled PM2.5 (persistence).  The two frozen model forecasts are shown separately
and labelled experimental.  The research-threshold flag is not a safety limit."""
from app import forecast as fc
from app import services as svc
from app.config import (DEFAULT_BASIS, EXPERIMENTAL_LABEL, STALE_HOURS, THRESHOLD_PRIMARY,
                        THRESHOLDS_SENSITIVITY)

FMT = fc.FMT


def research_flags(value):
    """research-threshold flag: at or above 35 ug/m3 (primary); 25 and 50 are sensitivity thresholds."""
    return {"primary": {"threshold": THRESHOLD_PRIMARY, "at_or_above": value >= THRESHOLD_PRIMARY},
            "sensitivity": [{"threshold": t, "at_or_above": value >= t} for t in THRESHOLDS_SENSITIVITY]}


def _age(now, valid_utc):
    h = svc.age_hours(now, valid_utc)
    return h, h > STALE_HOURS


def _latest_block(row, now):
    age, stale = _age(now, row["valid_utc"])
    return {"valid_utc": row["valid_utc"], "received_utc": row["receipt_utc"], "pm2_5": row["pm2_5"],
            "data_age_hours": age, "stale": stale, "research_threshold_flag": research_flags(row["pm2_5"])}


def _forecast_block(row, models, models_error, now, issued):
    if models is None:
        return {"status": "model_unavailable", "reason": models_error}
    out = fc.forecast_row(row, models, issued)
    if out["status"] != "ok":
        return out
    age, stale = _age(now, out["origin_valid_utc"])
    for k in ("persistence",):
        out[k] = {"forecast": out[k], "research_threshold_flag": research_flags(out[k])}
    for fs in fc.FEATURE_SETS:
        out[fs]["research_threshold_flag"] = research_flags(out[fs]["forecast"])
    out["origin_data_age_hours"], out["stale"] = age, stale
    return out


def build(raw_live, models, models_error, now, cities):
    derived = fc.derive(raw_live) if raw_live else []
    issued = now
    out = []
    for city in cities:
        rows = sorted((r for r in derived if r["city"] == city), key=lambda r: r["valid_dt"])
        if not rows:
            out.append({"city": city, "latest": None, "note": "no live observation stored yet; use collect-now",
                        "experimental_forecast": {"status": "unavailable", "reason": "no stored row for this city"}})
            continue
        native = [r for r in rows if r["native"]]
        if models is None:                  # decision 0013 section 4.1: a hash mismatch always shows this state
            fcast = {"status": "model_unavailable", "reason": models_error}
        elif native:
            fcast = _forecast_block(native[-1], models, models_error, now, issued)
        else:
            fcast = {"status": "unavailable", "reason": "no stored row on the native three-hourly UTC grid"}
        out.append({"city": city, "latest": _latest_block(rows[-1], now), "experimental_forecast": fcast})
    return {"default_basis": DEFAULT_BASIS, "experimental_label": EXPERIMENTAL_LABEL,
            "stale_after_hours": STALE_HOURS, "issued_at_utc": issued.strftime(FMT), "cities": out}
