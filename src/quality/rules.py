"""Row-level rules for weather city-days: quarantine or warn.

Impossible or unusable rows go to the quarantine table with every reason they
failed, joined in one text field, so a row failing two rules is counted once.
Unusual but physically possible values (a very dark winter day) are kept and
only counted as warnings.
"""
from __future__ import annotations

import json

import pandas as pd

from src import config

# (reason, test returning True where the row FAILS). NaN comparisons are False,
# so a missing optional value never fails a range rule by accident.
QUARANTINE_RULES = [
    ("radiation missing", lambda d: d["radiation_mj_m2"].isna()),
    ("radiation negative", lambda d: d["radiation_mj_m2"] < 0),
    (f"radiation above {config.MAX_DAILY_RADIATION_MJ} MJ/m2",
     lambda d: d["radiation_mj_m2"] > config.MAX_DAILY_RADIATION_MJ),
    ("precipitation negative", lambda d: d["precip_mm"] < 0),
    ("daylight outside 0-86400 s",
     lambda d: (d["daylight_s"] < 0) | (d["daylight_s"] > config.SECONDS_PER_DAY)),
    ("sunshine negative", lambda d: d["sunshine_s"] < 0),
    ("sunshine longer than daylight",
     lambda d: d["sunshine_s"] > d["daylight_s"] + config.SUNSHINE_TOLERANCE_S),
    ("temperature outside -40..60 C",
     lambda d: (d["tmax_c"] < config.TEMPERATURE_RANGE_C[0]) | (d["tmax_c"] > config.TEMPERATURE_RANGE_C[1])),
]
WARNING_RULES = [
    (f"very low radiation (< {config.UNUSUAL_LOW_RADIATION_MJ} MJ/m2)",
     lambda d: d["radiation_mj_m2"] < config.UNUSUAL_LOW_RADIATION_MJ),
    ("optional measure missing",
     lambda d: d[["sunshine_s", "daylight_s", "tmax_c", "precip_mm"]].isna().any(axis=1)),
]
QUARANTINE_COLUMNS = ["run_id", "source", "record_key", "geonameid", "date", "reasons",
                      "original_values", "raw_path"]


def split(staged: pd.DataFrame, run_id: str) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Return (valid rows, quarantine rows, warning counts)."""
    reasons = pd.Series([[] for _ in range(len(staged))], index=staged.index)
    for reason, fails in QUARANTINE_RULES:
        mask = fails(staged).fillna(False).astype(bool)
        for i in staged.index[mask]:
            reasons[i].append(reason)
    bad = reasons.str.len() > 0
    q = staged[bad].copy()
    quarantine = pd.DataFrame({
        "run_id": run_id,
        "source": "openmeteo",
        "record_key": q["geonameid"].astype(str) + "|" + q["date"].astype(str),
        "geonameid": q["geonameid"],
        "date": q["date"],
        "reasons": reasons[bad].str.join("; "),
        "original_values": q[["radiation_mj_m2", "sunshine_s", "daylight_s", "tmax_c", "precip_mm"]]
            .apply(lambda r: json.dumps({k: (None if pd.isna(v) else v) for k, v in r.items()}), axis=1),
        "raw_path": q["raw_path"],
    }, columns=QUARANTINE_COLUMNS)
    valid = staged[~bad].reset_index(drop=True)
    warnings = {reason: int(fails(valid).fillna(False).sum()) for reason, fails in WARNING_RULES}
    return valid, quarantine.reset_index(drop=True), warnings
