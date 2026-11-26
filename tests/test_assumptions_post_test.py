
"""Unit tests for pure post-test diagnostic functions.

All tests use synthetic arrays and timestamps only.
No assessed CP3 database or frozen inference is loaded.
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import assumptions_post_test as ap  # noqa: E402


def make_times(n):
    start = datetime(2026, 11, 2, tzinfo=timezone.utc)
    return [
        start + timedelta(hours=3 * i)
        for i in range(n)
    ]


def test_durbin_watson_white_noise_near_two_and_trend_near_zero():
    rng = np.random.default_rng(1)

    white_noise = rng.normal(size=2000)
    random_walk = np.cumsum(rng.normal(size=500))

    assert 1.7 < ap.durbin_watson(
        white_noise, make_times(len(white_noise))
    ) < 2.3

    assert ap.durbin_watson(
        random_walk, make_times(len(random_walk))
    ) < 0.2


def test_autocorr_detects_ar1_and_handles_short_series():
    rng = np.random.default_rng(2)
    e = rng.normal(size=3000)
    x = np.zeros_like(e)

    for t in range(1, len(e)):
        x[t] = 0.7 * x[t - 1] + e[t]

    result = ap.autocorr(x, make_times(len(x)))

    assert result[0] == pytest.approx(0.7, abs=0.05)

    start = make_times(1)[0]
    short_times = [
        start,
        start + timedelta(hours=15),
    ]
    short = ap.autocorr(
        [1.0, 2.0],
        short_times,
    )
    assert short == [None] * ap.MAX_LAG


def test_autocorr_respects_missing_time_intervals():
    times = make_times(4)
    # Remove the second timestamp, creating a six-hour gap.
    times_with_gap = [times[0], times[2], times[3]]
    values = np.array([1.0, 3.0, 4.0])

    result = ap.autocorr(
        values,
        times_with_gap,
        max_lag=2,
    )

    assert result[0] is not None
    assert result[1] is not None


def test_vif_flags_collinearity_and_is_one_for_independent_columns():
    rng = np.random.default_rng(3)
    a = rng.normal(size=500)
    b = rng.normal(size=500)

    no_city_dummies = np.empty((500, 0))

    independent = ap.vif(
        np.column_stack([a, b]),
        no_city_dummies,
    )
    assert all(value < 1.1 for value in independent)

    correlated = ap.vif(
        np.column_stack([
            a,
            a + 0.01 * rng.normal(size=500),
        ]),
        no_city_dummies,
    )
    assert correlated[0] > 100


def test_vif_returns_none_for_constant_regressor():
    continuous = np.column_stack([
        np.ones(30),
        np.arange(30, dtype=float),
    ])

    result = ap.vif(
        continuous,
        np.empty((30, 0)),
    )

    assert result[0] is None
    assert result[1] is not None


def test_breusch_pagan_detects_heteroskedasticity_only():
    rng = np.random.default_rng(4)
    x = rng.uniform(1, 10, 800)
    X = np.column_stack([x, np.ones(800)])

    homo = ap.breusch_pagan(
        X,
        rng.normal(size=800),
    )
    hetero = ap.breusch_pagan(
        X,
        rng.normal(size=800) * x,
    )

    assert homo["p"] > 0.01
    assert hetero["p"] < 1e-6
    assert homo["df"] == 1


def test_shapiro_rejects_strongly_skewed_residuals():
    rng = np.random.default_rng(5)

    normal_result = ap.shapiro(rng.normal(size=300))
    skewed_result = ap.shapiro(rng.exponential(size=300))

    assert normal_result["p"] > 0.01
    assert skewed_result["p"] < 1e-6
    assert ap.shapiro([1.0, 2.0])["p"] is None


def test_leverage_sums_to_number_of_parameters_and_day_influence_keys():
    rng = np.random.default_rng(6)
    X = np.column_stack([
        rng.normal(size=60),
        np.ones(60),
    ])
    y = 2 * X[:, 0] + rng.normal(size=60)

    beta, fitted, resid = ap.ols(X, y)
    leverage, cooks = ap.leverage_cooks(X, resid)

    assert leverage.sum() == pytest.approx(2.0, abs=1e-8)
    assert np.all(cooks >= 0)

    cl = np.repeat(np.arange(6), 10)
    estimates = ap.day_influence(X, y, cl, 6)

    assert set(estimates) == set(range(6))
    assert all(
        abs(value - 2) < 1
        for value in estimates.values()
    )


def test_cooks_distance_is_zero_for_zero_residuals():
    x = np.arange(20, dtype=float)
    X = np.column_stack([np.ones(20), x])

    leverage, cooks = ap.leverage_cooks(
        X,
        np.zeros(20),
    )

    assert np.all(np.isfinite(leverage))
    assert np.all(cooks == 0)


def test_leverage_cooks_rejects_small_sample():
    X = np.array([
        [1.0, 1.0],
        [1.0, 2.0],
    ])

    with pytest.raises(ValueError):
        ap.leverage_cooks(X, np.array([1.0, 2.0]))


def test_ols_rejects_non_finite_values():
    X = np.array([
        [1.0, 2.0],
        [1.0, np.nan],
    ])
    y = np.array([1.0, 2.0])

    with pytest.raises(ValueError):
        ap.ols(X, y)


def test_format_number_handles_none_and_non_finite_values():
    assert ap.format_number(None) == "n/a"
    assert ap.format_number(float("nan")) == "n/a"
    assert ap.format_number(float("inf")) == "n/a"
    assert ap.format_number(1.23456) == "1.235"


def test_finite_or_none_converts_non_finite_values():
    assert ap.finite_or_none(float("nan")) is None
    assert ap.finite_or_none(float("inf")) is None
    assert ap.finite_or_none(2.5) == 2.5


def test_report_json_rejects_non_finite_values():
    report = {"value": float("nan")}

    with pytest.raises(ValueError):
        import json
        json.dumps(report, allow_nan=False)



def make_q1_rows():
    """Build synthetic Q1 rows with one incomplete observation."""
    base = datetime(2026, 11, 2, tzinfo=timezone.utc)
    city_a, city_b = ap.m.CITIES[:2]

    def row(city, day, pm25, wind):
        timestamp = base + timedelta(days=day)
        return {
            "city": city,
            "valid_dt": timestamp,
            "valid_local": timestamp.strftime("%Y-%m-%dT%H:%M:%S"),
            "pm2_5": pm25,
            "wind_speed_ms": wind,
        }

    return [
        row(city_b, 0, 30.0, 3.0),
        row(city_a, 1, 20.0, 2.0),
        row(city_a, 0, 10.0, 1.0),
        row(city_b, 1, 40.0, None),
    ]


def test_design_in_time_order_aligns_complete_rows_and_clusters():
    rows = make_q1_rows()

    complete, X, y, cl, G, n_reg = (
        ap.design_in_time_order(rows, "Q1")
    )

    assert len(complete) == 3
    assert X.shape == (3, 3)
    assert len(y) == len(cl) == 3
    assert n_reg == 1
    assert G == 2

    assert [r["city"] for r in complete] == [
        "Samarkand",
        "Tashkent",
        "Tashkent",
    ]
    assert y == pytest.approx([30.0, 10.0, 20.0])
    assert X[:, 0] == pytest.approx([3.0, 1.0, 2.0])
    assert cl.tolist() == [0, 0, 1]


def test_design_in_time_order_rejects_misaligned_design(monkeypatch):
    original = ap.inf.build_design

    def corrupted_build_design(rows, question):
        X, y, cl, groups, metadata = original(rows, question)
        return X[::-1], y, cl, groups, metadata

    monkeypatch.setattr(
        ap.inf,
        "build_design",
        corrupted_build_design,
    )

    with pytest.raises(ValueError, match="design matrix row/order mismatch"):
        ap.design_in_time_order(make_q1_rows(), "Q1")


def test_main_rejects_non_finite_json_before_creating_output(
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(
        ap.evaluate,
        "check_guard",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        ap.evaluate,
        "load_all_rows",
        lambda db: ([], None),
    )
    monkeypatch.setattr(ap.inf, "sample", lambda rows: [])

    monkeypatch.setattr(
        ap,
        "question_report",
        lambda rows, question: ({"invalid": float("nan")}, None),
    )

    with pytest.raises(ValueError):
        ap.main([
            "--repo", str(tmp_path),
            "--db", "synthetic.db",
        ])

    output_dir = (
        tmp_path / "results" / "post_test" / "assumptions"
    )
    assert not output_dir.exists()


def test_main_does_not_publish_partial_outputs_on_staging_failure(
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(
        ap.evaluate,
        "check_guard",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        ap.evaluate,
        "load_all_rows",
        lambda db: ([], None),
    )
    monkeypatch.setattr(ap.inf, "sample", lambda rows: [])

    monkeypatch.setattr(
        ap,
        "question_report",
        lambda rows, question: (
            {"synthetic": 1},
            (None, None, {}),
        ),
    )

    def failing_figures(extra, stage):
        (stage / ap.FIGURES[0]).write_text(
            "synthetic partial figure",
            encoding="utf-8",
        )
        raise RuntimeError("synthetic figure-generation failure")

    monkeypatch.setattr(ap, "make_figures", failing_figures)

    with pytest.raises(
        RuntimeError,
        match="synthetic figure-generation failure",
    ):
        ap.main([
            "--repo", str(tmp_path),
            "--db", "synthetic.db",
        ])

    output_dir = (
        tmp_path / "results" / "post_test" / "assumptions"
    )
    assert not output_dir.exists()

def test_main_runs_guard_before_loading_assessed_rows(
    monkeypatch,
    tmp_path,
):
    events = []

    def failing_guard(*args, **kwargs):
        events.append("guard")
        raise RuntimeError("synthetic guard rejection")

    def forbidden_load(db):
        events.append("load")
        pytest.fail("Assessed rows loaded before guard approval")

    monkeypatch.setattr(
        ap.evaluate,
        "check_guard",
        failing_guard,
    )
    monkeypatch.setattr(
        ap.evaluate,
        "load_all_rows",
        forbidden_load,
    )

    with pytest.raises(
        RuntimeError,
        match="synthetic guard rejection",
    ):
        ap.main([
            "--repo", str(tmp_path),
            "--db", "synthetic.db",
        ])

    assert events == ["guard"]

def test_question_report_rejects_rank_deficient_design_before_ols(
    monkeypatch,
):
    X = np.array([
        [1.0, 2.0],
        [2.0, 4.0],
        [3.0, 6.0],
    ])
    y = np.array([1.0, 2.0, 3.0])
    cl = np.array([0, 1, 2])

    monkeypatch.setattr(
        ap,
        "design_in_time_order",
        lambda rows, question: (
            [{}, {}, {}],
            X,
            y,
            cl,
            3,
            1,
        ),
    )

    def forbidden_ols(*args, **kwargs):
        pytest.fail("OLS must not run for a rank-deficient design")

    monkeypatch.setattr(ap, "ols", forbidden_ols)

    with pytest.raises(ValueError, match="rank-deficient design matrix"):
        ap.question_report([], "Q1")
