"""All settings of the pipeline in one place.

Change values here, not inside the modules. The analysis interval is frozen
so that the reported results can be reproduced from the saved raw snapshot.
"""
from __future__ import annotations

import os
from pathlib import Path

try:  # python-dotenv is optional: without it, plain environment variables still work
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

ROOT = Path(__file__).resolve().parents[1]
if load_dotenv is not None:
    load_dotenv(ROOT / ".env")

# ---------------------------------------------------------------- folders
DATA_DIR = Path(os.getenv("SOL_DATA_DIR", ROOT / "data"))   # tests point this elsewhere
RAW_DIR = DATA_DIR / "raw"                      # immutable snapshots, one folder each
WAREHOUSE_DIR = DATA_DIR / "warehouse"
WAREHOUSE_PATH = WAREHOUSE_DIR / "solar.duckdb"  # the star schema
OPS_DIR = DATA_DIR / "ops"
RUN_LOG_PATH = OPS_DIR / "run_log.csv"           # one row per pipeline run, append-only
LOG_DIR = Path(os.getenv("SOL_LOG_DIR", ROOT / "logs"))
RESULTS_DIR = Path(os.getenv("SOL_RESULTS_DIR", ROOT / "docs" / "results"))  # exported evidence

# ---------------------------------------------------------------- frozen analysis interval
# Open-Meteo publishes new days with a delay of about five days. On the day the
# final snapshot was taken (2026-12-08) the last complete month far enough
# behind that delay was November 2026, so the interval is frozen here.
START_DATE = "2020-01-01"
END_DATE = os.getenv("SOL_END_DATE", "2026-11-30")
if END_DATE == "rolling":   # used by the scheduled run: stay a week behind the source lag
    from datetime import date, timedelta
    END_DATE = (date.today() - timedelta(days=7)).isoformat()
TIMEZONE = "Asia/Beirut"   # daily values are aggregated in Lebanese local days

# ---------------------------------------------------------------- source 1: Open-Meteo
OPENMETEO_URL = "https://archive-api.open-meteo.com/v1/archive"
OPENMETEO_DOCS = "https://open-meteo.com/en/docs/historical-weather-api"
DAILY_VARIABLES = [
    "shortwave_radiation_sum",   # MJ/m2 per day, on a horizontal surface
    "sunshine_duration",         # seconds
    "daylight_duration",         # seconds
    "temperature_2m_max",        # degrees C
    "precipitation_sum",         # mm
]
# Units the code expects; staging stops the run if the API reports others.
EXPECTED_UNITS = {
    "shortwave_radiation_sum": "MJ/m2",
    "sunshine_duration": "s",
    "daylight_duration": "s",
    "temperature_2m_max": "C",
    "precipitation_sum": "mm",
}
# Politeness: the free API allows 600 weighted calls per minute. One city over
# the whole interval weighs about (2526 days / 14) * (5 variables / 10) = 90
# calls, so 12 seconds between cities keeps us near 450 per minute.
REQUEST_PAUSE_SECONDS = float(os.getenv("OPENMETEO_PAUSE_SECONDS", "12"))

# ---------------------------------------------------------------- source 2: GeoNames
GEONAMES_URL = "https://download.geonames.org/export/dump/LB.zip"
GEONAMES_README = "https://download.geonames.org/export/dump/readme.txt"
COUNTRY_CODE = "LB"

# ---------------------------------------------------------------- HTTP behaviour
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "").strip()
USER_AGENT = (
    "sun-over-lebanon/1.0 (DSC 613 course project, Lebanese American University"
    + (f"; {CONTACT_EMAIL})" if CONTACT_EMAIL else ")")
)
CONNECT_TIMEOUT_S = 10
READ_TIMEOUT_S = 120
MAX_ATTEMPTS = 5            # bounded retries
DEFAULT_429_WAIT_S = 60     # used when a 429 has no Retry-After header
MAX_BACKOFF_S = 120

# ---------------------------------------------------------------- city selection rule
N_CITIES = 20
EXCLUDED_FEATURE_CODES = ("PPLX",)   # "section of populated place", e.g. Ra's Bayrut
# Valid coordinates must fall inside a box around Lebanon.
LEBANON_BBOX = {"lat_min": 33.0, "lat_max": 34.8, "lon_min": 35.0, "lon_max": 36.7}

# ---------------------------------------------------------------- solar model (fixed assumptions)
CAPACITY_KWP = 5.0                 # installed peak power of the rooftop system
PERFORMANCE_RATIO = 0.75           # losses: inverter, wiring, soiling, temperature, ...
REFERENCE_IRRADIANCE_KW_M2 = 1.0   # standard test condition irradiance
MJ_PER_KWH = 3.6

# ---------------------------------------------------------------- scenario parameters (not data)
DEFAULT_DEMAND_KWH = 15.0          # the dashboard starts here; the user can change it
DEMAND_SCENARIOS_KWH = (10.0, 15.0, 20.0)

# ---------------------------------------------------------------- data-quality bounds
# Impossible values are quarantined; unusual but possible values only raise a warning.
SECONDS_PER_DAY = 86_400
MAX_DAILY_RADIATION_MJ = 45.0      # above the top-of-atmosphere maximum at Lebanon's latitude
TEMPERATURE_RANGE_C = (-40.0, 60.0)
SUNSHINE_TOLERANCE_S = 60          # sunshine may exceed daylight by rounding only
UNUSUAL_LOW_RADIATION_MJ = 2.0     # very dark day: possible, flagged as a warning
QUARANTINE_WARN_SHARE = 0.01       # warn if more than 1 % of weather rows are set aside
