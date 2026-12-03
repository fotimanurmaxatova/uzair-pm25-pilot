"""CP4 application settings and fixed wording (decision 0013).  No secrets, no API key."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LABEL_LIVE = "Live demo — not assessed"
LABEL_ASSESSED = "Assessed CP3 snapshot (read-only)"
STALE_HOURS = 2
THRESHOLD_PRIMARY = 35            # ug/m3, research threshold (decision 0010 item 20)
THRESHOLDS_SENSITIVITY = (25, 50)
EXPERIMENTAL_LABEL = ("Experimental. Retrospective two-day holdout of 88 forecasts; "
                      "not evidence of operational skill.")
DEFAULT_BASIS = ("Default value: latest observed (modelled) PM2.5, i.e. the persistence baseline. Rule B did not "
                 "establish the weather model as promising and Rule A found no support for a low-wind indicator.")

ATTRIBUTION = ("Weather data by Open-Meteo.com (CC BY 4.0); air quality from CAMS Global via the Open-Meteo Air "
               "Quality API. Values are modelled grid-cell estimates, not station readings.")
DISCLAIMER = "General information, not medical advice. The research threshold is not a safety limit."


@dataclass
class Settings:
    snapshot: Path = ROOT / "snapshots" / "assessed_snapshot.db"
    live_db: Path = ROOT / "data" / "live.db"
    results_dir: Path = ROOT / "results"
    freeze_dir: Path = ROOT / "results" / "freeze"
    now_fn: callable = field(default=lambda: datetime.now(timezone.utc))
    fetch: callable = None      # HTTP function for collect-now (tests inject mocks); None = real Open-Meteo calls
    sleep: callable = None      # retry back-off sleep (tests inject a no-op); None = time.sleep
