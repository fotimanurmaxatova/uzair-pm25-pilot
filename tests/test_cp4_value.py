"""CP4 value measures V1-V4 (decision 0013 section 7): the measurement tool itself is tested, mocked HTTP only."""
import json

from tools import measure_value as mv


def test_v2_every_seeded_invalid_input_is_caught_and_every_boundary_control_is_accepted():
    r = mv.measure_v2()
    assert r["seeded_total"] >= 20 and r["seeded_caught"] == r["seeded_total"]
    assert r["controls_accepted"] == r["controls_total"] == 5
    assert r["assessed_quarantined_records"] == 0 and r["assessed_valid_rows"] == 1311


def test_v1_processing_time_is_measured_per_city_and_is_small():
    r = mv.measure_v1(runs=2)
    assert r["n"] == 16 and r["median"] >= 0 and r["p95"] < 5 and r["mode"] == "mocked"


def test_v3_reports_thirty_manual_baseline_steps_and_zero_manual_analysis_steps():
    r = mv.measure_v3()
    assert r["baseline_manual_steps"] == 30 and r["dashboard_manual_analysis_steps"] == 0


def test_v4_values_equal_committed_outputs_and_rule_b_is_unchanged():
    r = mv.measure_v4()
    assert r["rule_b_promising"] is False and r["pairs"] == 88
    assert abs(r["baseline_persistence_rmse"] - 8.8687) < 1e-3


def test_main_writes_json_and_checksum(tmp_path):
    out = tmp_path / "v.json"
    mv.main(["--runs", "1", "--out", str(out)])
    assert set(json.loads(out.read_text(encoding="utf-8"))) >= {"V1", "V2", "V3", "V4", "baseline"}
    assert len(out.with_suffix(".sha256").read_text().strip()) == 64
