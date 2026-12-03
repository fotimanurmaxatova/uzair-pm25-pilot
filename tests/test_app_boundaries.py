"""CP4 architecture boundaries (decisions 0013 and 0014) and the dashboard source attribution required by
decision 0006 section 4.  Static checks over the repository source; no network."""
import ast
from pathlib import Path

from tests.test_app_advisory import client

ROOT = Path(__file__).resolve().parents[1]
CORE = ("analysis", "monitoring", "src")


def _py(*dirs):
    out = []
    for d in dirs:
        out += [p for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts]
    return sorted(out)


def test_core_packages_never_import_the_app():
    files = _py(*CORE)
    assert len(files) > 20                                   # the scan really found the CP1-CP3 code
    offenders = []
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            if any(n == "app" or n.startswith("app.") for n in names):
                offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert offenders == [], offenders


def test_app_and_tools_do_not_change_frozen_code_by_name():
    # The app may import frozen modules read-only; it must not define modules inside the frozen packages.
    for d in CORE:
        assert not any(p.name.startswith(("app_", "cp4_")) for p in _py(d))


def test_derive_rows_is_called_only_by_the_documented_callers():
    """Decision 0014: besides analysis.data (definition and guarded build) and analysis.evaluate, the only caller of
    the unguarded row derivation is app/forecast.py.  Selection, freeze and inference must never call it."""
    users = {str(p.relative_to(ROOT)).replace("\\", "/") for p in _py("analysis", "monitoring", "src", "app", "tools")
             if "derive_rows" in p.read_text(encoding="utf-8")}
    assert users == {"analysis/data.py", "analysis/evaluate.py", "app/forecast.py"}


def test_forecast_module_has_no_database_access_of_its_own():
    """app/forecast.py reads through a connection passed in by its caller; it neither opens a database nor names the
    assessed snapshot."""
    src = (ROOT / "app" / "forecast.py").read_text(encoding="utf-8")
    assert "sqlite3" not in src and "assessed_snapshot" not in src


def test_production_code_derives_forecast_rows_from_the_live_partition_only():
    """Decision 0014: the only production call of fetch_raw uses is_pilot=1 (data/live.db).  Partition 0 is used
    only by tests that reproduce the 88 committed CP3 predictions."""
    calls = [(p.name, line.strip()) for p in _py("app") for line in p.read_text(encoding="utf-8").splitlines()
             if "fetch_raw(" in line and "def fetch_raw" not in line]
    assert calls and all("is_pilot=1" in line for _, line in calls), calls


def test_dashboard_footer_carries_the_attribution_required_by_decision_0006():
    html = client(Path(__import__("tempfile").mkdtemp()))[0].get("/").text
    for must in ("CAMS Global atmospheric composition forecasts (DOI: 10.24381/04a0b097)",
                 "accessed through the Open-Meteo Air Quality API",
                 "https://open-meteo.com/", "https://open-meteo.com/en/docs", "https://open-meteo.com/en/docs/air-quality-api",
                 "https://ads.atmosphere.copernicus.eu/datasets/cams-global-atmospheric-composition-forecasts",
                 "https://creativecommons.org/licenses/by/4.0/", "not one fixed weather model",
                 "does not imply endorsement"):
        assert must in html, must
