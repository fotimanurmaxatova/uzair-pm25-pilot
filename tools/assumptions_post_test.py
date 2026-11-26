
"""Post-test supplementary regression diagnostics for the Q1-Q4 models.

Run only after the first held-out test evaluation:
    python tools/assumptions_post_test.py --db snapshots/assessed_snapshot.db

These diagnostics describe the models used in analysis/inference.py.
They do NOT change any estimate, rule or frozen configuration.
All output is labelled post-test supplementary.
"""

import argparse
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import stats

from analysis import evaluate, inference as inf, modelling as m, provenance as prov


LABEL = (
    "post-test supplementary diagnostics; "
    "no estimate, rule or frozen configuration was changed"
)
OUT_REL = Path("results/post_test/assumptions")
MAX_LAG = 4
FIGURES = (
    "q3_residuals_vs_fitted.png",
    "q3_residual_qq.png",
    "q3_residual_acf_by_city.png",
)


# ---------------------------------------------------------------------
# Shared validation and formatting helpers

def require_finite_array(name, values):
    values = np.asarray(values, dtype=float)
    if not np.all(np.isfinite(values)):
        raise ValueError(f"{name} contains non-finite values")
    return values


def finite_or_none(value):
    """Convert a numeric result to a JSON-safe float or None."""
    if value is None:
        return None
    value = float(value)
    return value if np.isfinite(value) else None


def format_number(value, digits=3):
    if value is None:
        return "n/a"
    value = float(value)
    if not np.isfinite(value):
        return "n/a"
    return f"{value:.{digits}f}"


# ---------------------------------------------------------------------
# Pure diagnostic functions

def ols(X, y):
    """Least-squares fit; rank checks belong to the primary model caller."""
    X = require_finite_array("X", X)
    y = require_finite_array("y", y)

    if X.ndim != 2 or y.ndim != 1:
        raise ValueError("X must be 2D and y must be 1D")
    if X.shape[0] != len(y):
        raise ValueError("X and y must have equal row counts")

    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    fitted = X @ beta
    return beta, fitted, y - fitted


def r_squared(X, y):
    """R-squared for auxiliary regressions, including rank-deficient designs."""
    _, _, residual = ols(X, y)
    y = np.asarray(y, dtype=float)
    tss = float(np.sum((y - y.mean()) ** 2))

    if tss <= np.finfo(float).eps:
        return 0.0

    return finite_or_none(1.0 - float(residual @ residual) / tss)


def breusch_pagan(X, resid):
    """Koenker studentised Breusch-Pagan LM test."""
    X = require_finite_array("X", X)
    resid = require_finite_array("resid", resid)

    if X.ndim != 2 or resid.ndim != 1 or len(X) != len(resid):
        raise ValueError("Invalid X or residual dimensions")

    n = len(resid)
    df = int(np.linalg.matrix_rank(X)) - 1

    if df < 1:
        return {"lm": None, "df": df, "p": None}

    lm = n * r_squared(X, resid ** 2)

    if lm is None:
        return {"lm": None, "df": df, "p": None}

    lm = max(0.0, float(lm))
    p = float(stats.chi2.sf(lm, df))

    return {
        "lm": finite_or_none(lm),
        "df": int(df),
        "p": finite_or_none(p),
    }


def shapiro(resid):
    resid = require_finite_array("resid", resid)

    if len(resid) < 3 or np.allclose(resid, resid[0]):
        return {"w": None, "p": None}

    w, p = stats.shapiro(resid)

    return {
        "w": finite_or_none(w),
        "p": finite_or_none(p),
    }


def validate_time_index(values, valid_dt):
    values = require_finite_array("series", values)
    times = list(valid_dt)

    if values.ndim != 1:
        raise ValueError("series must be one-dimensional")

    if len(values) != len(times):
        raise ValueError("series and valid_dt must have equal lengths")

    if len(set(times)) != len(times):
        raise ValueError("valid_dt contains duplicate timestamps")

    for timestamp in times:
        if not isinstance(timestamp, datetime):
            raise TypeError("valid_dt must contain datetime values")
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("valid_dt timestamps must be timezone-aware")

    return values, times


def autocorr(series, valid_dt, step_hours=3, max_lag=MAX_LAG):
    """Residual ACF using pairs separated by exact native-grid intervals."""
    values, times = validate_time_index(series, valid_dt)

    if step_hours <= 0 or max_lag < 1:
        raise ValueError("step_hours and max_lag must be positive")

    if len(values) == 0:
        return [None] * max_lag

    centered = values - np.mean(values)
    denominator = float(np.sum(centered ** 2))

    if denominator <= np.finfo(float).eps:
        return [None] * max_lag

    positions = {timestamp: i for i, timestamp in enumerate(times)}
    result = []

    for lag in range(1, max_lag + 1):
        delta = timedelta(hours=step_hours * lag)

        pairs = [
            (i, positions[timestamp + delta])
            for i, timestamp in enumerate(times)
            if timestamp + delta in positions
        ]

        if not pairs:
            result.append(None)
            continue

        numerator = sum(
            centered[i] * centered[j]
            for i, j in pairs
        )

        result.append(finite_or_none(numerator / denominator))

    return result


def durbin_watson(series, valid_dt, step_hours=3):
    """Durbin-Watson using only adjacent exact native-grid observations."""
    values, times = validate_time_index(series, valid_dt)

    if step_hours <= 0:
        raise ValueError("step_hours must be positive")

    denominator = float(np.sum(values ** 2))

    if denominator <= np.finfo(float).eps:
        return None

    positions = {timestamp: i for i, timestamp in enumerate(times)}
    delta = timedelta(hours=step_hours)

    differences = [
        values[positions[timestamp + delta]] - values[i]
        for i, timestamp in enumerate(times)
        if timestamp + delta in positions
    ]

    if not differences:
        return None

    result = float(np.sum(np.square(differences)) / denominator)
    return finite_or_none(result)


def vif(continuous, city_dummies):
    """VIF for continuous regressors, controlling for city fixed effects."""
    continuous = require_finite_array("continuous", continuous)
    city_dummies = require_finite_array("city_dummies", city_dummies)

    if continuous.ndim != 2 or city_dummies.ndim != 2:
        raise ValueError("VIF inputs must be two-dimensional")

    if len(continuous) != len(city_dummies):
        raise ValueError("VIF inputs must have equal row counts")

    if len(continuous) == 0:
        raise ValueError("VIF requires observations")

    output = []

    for j in range(continuous.shape[1]):
        target = continuous[:, j]

        if np.allclose(target, target[0]):
            output.append(None)
            continue

        other_continuous = np.delete(continuous, j, axis=1)

        controls = np.column_stack([
            other_continuous,
            city_dummies,
            np.ones(len(continuous)),
        ])

        r2 = r_squared(controls, target)

        if r2 is None or r2 >= 1.0 - 1e-12:
            output.append(None)
        else:
            value = 1.0 / (1.0 - max(0.0, r2))
            output.append(finite_or_none(value))

    return output


def leverage_cooks(X, resid):
    """OLS leverage and Cook's distance for a full-rank design."""
    X = require_finite_array("X", X)
    resid = require_finite_array("resid", resid)

    if X.ndim != 2 or resid.ndim != 1:
        raise ValueError("X must be 2D and resid must be 1D")

    n, k = X.shape

    if len(resid) != n:
        raise ValueError("X and resid must have equal row counts")

    if n <= k:
        raise ValueError("Cook's distance requires n > k")

    if np.linalg.matrix_rank(X) != k:
        raise ValueError("Cook's distance requires a full-rank design")

    # X @ pinv(X) is the projection matrix. Its diagonal is leverage.
    projection = X @ np.linalg.pinv(X)
    h = np.clip(np.diag(projection), 0.0, 1.0)

    rss = float(resid @ resid)

    if rss <= np.finfo(float).eps:
        cooks = np.zeros(n, dtype=float)
    else:
        s2 = rss / (n - k)
        denominator = np.maximum(1.0 - h, np.finfo(float).eps)
        cooks = (
            (resid ** 2 / (k * s2))
            * h
            / denominator ** 2
        )

    return h, cooks


def day_influence(X, y, cl, G, j=0):
    """Coefficient j when each day cluster is left out in turn."""
    estimates = {}

    for g in range(G):
        keep = cl != g
        X_keep = X[keep]
        y_keep = y[keep]

        if len(y_keep) <= X.shape[1]:
            continue

        if np.linalg.matrix_rank(X_keep) != X.shape[1]:
            continue

        estimates[int(g)] = finite_or_none(
            ols(X_keep, y_keep)[0][j]
        )

    return estimates


# ---------------------------------------------------------------------
# Design construction and alignment checks

def design_in_time_order(rows, question):
    ordered = sorted(
        rows,
        key=lambda r: (r["city"], r["valid_dt"]),
    )

    if question == "Q4":
        ordered = [
            r for r in ordered
            if inf.WEEKDAYS[0] <= inf.local_date(r) <= inf.WEEKDAYS[1]
        ]

    ycol, xs = inf.QUESTIONS[question]

    complete = [
        r for r in ordered
        if r[ycol] is not None
        and all(inf.REG[x](r) is not None for x in xs)
    ]

    X, y, cl, G, _ = inf.build_design(ordered, question)

    if not complete:
        raise ValueError(f"{question}: no complete rows")

    if not (len(complete) == len(X) == len(y) == len(cl)):
        raise ValueError(
            f"{question}: complete-case row counts do not align"
        )

    cities = [
        c for c in m.CITIES
        if any(r["city"] == c for r in complete)
    ]

    expected_X = np.column_stack(
        [[float(inf.REG[x](r)) for r in complete] for x in xs]
        + [
            [1.0 if r["city"] == c else 0.0 for r in complete]
            for c in cities
        ]
    )

    scale = 100.0 if question == "Q4" else 1.0

    expected_y = np.array([
        float(r[ycol]) * scale
        for r in complete
    ])

    dates = sorted({
        inf.local_date(r)
        for r in complete
    })

    expected_cl = np.array([
        dates.index(inf.local_date(r))
        for r in complete
    ])

    if not np.array_equal(X, expected_X):
        raise ValueError(
            f"{question}: design matrix row/order mismatch"
        )

    if not np.array_equal(y, expected_y):
        raise ValueError(
            f"{question}: target row/order mismatch"
        )

    if not np.array_equal(cl, expected_cl) or G != len(dates):
        raise ValueError(
            f"{question}: cluster labels do not align"
        )

    return complete, X, y, cl, G, len(xs)


# ---------------------------------------------------------------------
# Per-question report

def question_report(rows, question):
    complete, X, y, cl, G, n_reg = design_in_time_order(
        rows, question
    )

    n, k = X.shape

    if n <= k:
        raise ValueError(
            f"{question}: insufficient observations for residual diagnostics "
            f"(n={n}, parameters={k})"
        )

    rank = int(np.linalg.matrix_rank(X))

    if rank != k:
        raise ValueError(
            f"{question}: rank-deficient design matrix "
            f"(rank={rank}, parameters={k})"
        )

    beta, fitted, resid = ols(X, y)

    cities = [r["city"] for r in complete]
    per_city = {}

    for city in dict.fromkeys(cities):
        idx = [
            i for i, current_city in enumerate(cities)
            if current_city == city
        ]

        city_times = [
            complete[i]["valid_dt"]
            for i in idx
        ]

        city_resid = resid[idx]

        per_city[city] = {
            "n": len(idx),
            "durbin_watson": durbin_watson(
                city_resid, city_times
            ),
            "acf": autocorr(
                city_resid, city_times
            ),
        }

    h, cooks = leverage_cooks(X, resid)

    acf_mean = []

    for lag_index in range(MAX_LAG):
        available = [
            pc["acf"][lag_index]
            for pc in per_city.values()
            if pc["acf"][lag_index] is not None
        ]

        acf_mean.append(
            finite_or_none(np.mean(available))
            if available else None
        )

    residual_sd = (
        float(resid.std(ddof=k))
        if n > k else None
    )

    residual_skew = (
        finite_or_none(stats.skew(resid))
        if not np.allclose(resid, resid[0]) else None
    )

    residual_kurtosis = (
        finite_or_none(stats.kurtosis(resid))
        if not np.allclose(resid, resid[0]) else None
    )

    rep = {
        "n": int(n),
        "clusters": int(G),
        "coefficient_of_interest": finite_or_none(beta[0]),
        "residual_summary": {
            "mean": finite_or_none(resid.mean()),
            "sd": finite_or_none(residual_sd),
            "skewness": residual_skew,
            "excess_kurtosis": residual_kurtosis,
        },
        "shapiro_wilk": shapiro(resid),
        "breusch_pagan": breusch_pagan(X, resid),
        "residual_autocorrelation": {
            "lag_step": "3 hours (native grid)",
            "mean_acf_by_lag": acf_mean,
            "per_city": per_city,
        },
        "leverage": {
            "max": finite_or_none(h.max()),
            "rule_of_thumb_2k_over_n": finite_or_none(2 * k / n),
            "n_above_rule": int(np.sum(h > 2 * k / n)),
        },
        "cooks_distance": {
            "max": finite_or_none(cooks.max()),
            "n_above_4_over_n": int(np.sum(cooks > 4 / n)),
        },
        "leave_one_day_out_coefficient": day_influence(
            X, y, cl, G
        ),
    }

    if question == "Q3":
        names = inf.QUESTIONS["Q3"][1]
        continuous = X[:, :n_reg]

        # First city dummy is the omitted reference category.
        city_dummies = X[:, n_reg + 1:]

        rep["vif"] = dict(zip(
            names,
            vif(continuous, city_dummies),
        ))

    return rep, (fitted, resid, per_city)


# ---------------------------------------------------------------------
# Figures

def make_figures(extra, out):
    fitted, resid, per_city = extra
    tag = f"Q3 model, native rows. {LABEL}."

    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    ax.scatter(fitted, resid, s=14, alpha=0.7)
    ax.axhline(0, color="k", lw=0.8)
    ax.set(
        xlabel="Fitted PM2.5 (ug/m3)",
        ylabel="Residual (ug/m3)",
        title="Q3 residuals vs fitted values",
    )
    fig.text(0.01, 0.01, tag, fontsize=6.5)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / FIGURES[0], dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    stats.probplot(resid, dist="norm", plot=ax)
    ax.set_title("Q3 residual normal Q-Q plot")
    fig.text(0.01, 0.01, tag, fontsize=6.5)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / FIGURES[1], dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    plotted = False

    for city, values in per_city.items():
        available = [
            (lag + 1, value)
            for lag, value in enumerate(values["acf"])
            if value is not None
        ]

        if available:
            x, y = zip(*available)
            ax.plot(
                x, y,
                marker="o",
                lw=1,
                label=city,
            )
            plotted = True

    ax.axhline(0, color="k", lw=0.8)
    ax.set(
        xlabel="Lag (3-hour native steps)",
        ylabel="Residual autocorrelation",
        title="Q3 residual ACF by city",
    )

    if plotted:
        ax.legend(fontsize=6, ncol=2)

    fig.text(0.01, 0.01, tag, fontsize=6.5)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / FIGURES[2], dpi=140)
    plt.close(fig)


# ---------------------------------------------------------------------
# Main

def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0]
    )
    ap.add_argument(
        "--db",
        default="snapshots/assessed_snapshot.db",
    )
    ap.add_argument(
        "--repo",
        default=str(prov.ROOT),
    )

    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    db = Path(args.db)

    if not db.is_absolute():
        db = repo / db

    out = repo / OUT_REL

    targets = [
        out / name
        for name in (*FIGURES, "assumption_checks.json")
    ]

    existing = [
        path.name
        for path in targets
        if path.exists()
    ]

    if existing:
        raise FileExistsError(
            "Refusing to overwrite existing post-test outputs: "
            + ", ".join(existing)
        )

    # Critical ordering: the guard runs before assessed/test rows load.
    evaluate.check_guard(repo, db, post_test=True)

    rows, _ = evaluate.load_all_rows(db)
    sample = inf.sample(rows)

    report = {
        "label": LABEL,
        "sample": (
            "native three-hourly rows, 2-8 Nov 2026 "
            "(Q4: weekdays 2-6 Nov)"
        ),
        "questions": {},
    }

    q3_extra = None

    for question in ("Q1", "Q2", "Q3", "Q4"):
        report["questions"][question], extra = question_report(
            sample, question
        )

        if question == "Q3":
            q3_extra = extra

    # Validate the entire report before creating any output files.
    json_text = json.dumps(
        report,
        indent=2,
        sort_keys=True,
        allow_nan=False,
    ) + "\n"

    # Stage all outputs first. Only move them into the final directory
    # after the figures and JSON have been created successfully.
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="assumptions_stage_",
        dir=out.parent,
    ) as temporary_directory:

        stage = Path(temporary_directory)

        make_figures(q3_extra, stage)

        prov.write_text_lf(
            stage / "assumption_checks.json",
            json_text,
        )

        # Recheck targets immediately before publishing.
        existing = [
            path.name
            for path in targets
            if path.exists()
        ]

        if existing:
            raise FileExistsError(
                "Refusing to overwrite existing post-test outputs: "
                + ", ".join(existing)
            )

        out.mkdir(parents=True, exist_ok=True)

        for name in (*FIGURES, "assumption_checks.json"):
            (stage / name).replace(out / name)

    for question, result in report["questions"].items():
        bp = result["breusch_pagan"]
        sw = result["shapiro_wilk"]
        acf_lag1 = result["residual_autocorrelation"][
            "mean_acf_by_lag"
        ][0]

        print(
            f"{question}: n={result['n']} "
            f"Shapiro p={format_number(sw['p'])} "
            f"Breusch-Pagan p={format_number(bp['p'])} "
            f"mean ACF lag1={format_number(acf_lag1, 2)}"
        )

    print(
        "Q3 VIF:",
        {
            name: (
                round(value, 2)
                if value is not None else "undefined"
            )
            for name, value
            in report["questions"]["Q3"]["vif"].items()
        },
    )

    print(f"written: {out}")


if __name__ == "__main__":
    main()
