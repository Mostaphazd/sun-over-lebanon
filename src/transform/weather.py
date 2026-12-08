"""Staging for source 1: the Open-Meteo responses saved in the snapshot.

Each raw JSON file belongs to one selected city. The GeoNames id is taken
from the manifest (what we asked for), never from the response, because the
API does not know GeoNames ids.
"""
from __future__ import annotations

import json
import logging

import pandas as pd

from src import config
from src.extract.snapshot import Snapshot

log = logging.getLogger(__name__)

# API variable name -> staging column name
RENAME = {
    "time": "date",
    "shortwave_radiation_sum": "radiation_mj_m2",
    "sunshine_duration": "sunshine_s",
    "daylight_duration": "daylight_s",
    "temperature_2m_max": "tmax_c",
    "precipitation_sum": "precip_mm",
}
MEASURES = ["radiation_mj_m2", "sunshine_s", "daylight_s", "tmax_c", "precip_mm"]


class UnitError(ValueError):
    pass


def normalize_unit(unit: str | None) -> str:
    """'MJ/m²' -> 'MJ/m2', '°C' -> 'C', so the comparison ignores typography."""
    return (unit or "").replace("²", "2").replace("°", "").strip()


def check_units(units: dict, source_file: str) -> None:
    wrong = {v: units.get(v) for v, expected in config.EXPECTED_UNITS.items()
             if normalize_unit(units.get(v)) != expected}
    if wrong:
        raise UnitError(f"{source_file}: unexpected units {wrong}; expected {config.EXPECTED_UNITS}")


def stage(snap: Snapshot) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Return (staged city-day rows, one row of request/grid facts per city, counts)."""
    frames, cities = [], []
    for entry in snap.accepted_files("openmeteo"):
        payload = json.loads(snap.path_of(entry).read_bytes())
        check_units(payload["daily_units"], entry["raw_path"])
        df = pd.DataFrame(payload["daily"])[list(RENAME)].rename(columns=RENAME)
        df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d").dt.date
        for col in MEASURES:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")   # null -> NaN
        req = entry["requested"]
        df.insert(0, "geonameid", int(req["geonameid"]))
        df["raw_path"] = entry["raw_path"]
        frames.append(df)
        cities.append({
            "geonameid": int(req["geonameid"]), "asciiname": req["asciiname"],
            "requested_latitude": req["latitude"], "requested_longitude": req["longitude"],
            "grid_latitude": payload.get("latitude"), "grid_longitude": payload.get("longitude"),
            "grid_elevation_m": payload.get("elevation"), "api_timezone": payload.get("timezone"),
            "utc_offset_seconds": payload.get("utc_offset_seconds"),
            "days_returned": len(df), "raw_path": entry["raw_path"],
        })
        if payload.get("timezone") != config.TIMEZONE:
            log.warning("%s: API timezone %s, expected %s", entry["raw_path"],
                        payload.get("timezone"), config.TIMEZONE)
    if not frames:
        raise ValueError("snapshot has no accepted Open-Meteo files")
    raw_rows = pd.concat(frames, ignore_index=True)
    duplicated = raw_rows.duplicated(["geonameid", "date"], keep="first")   # first file wins
    staged = raw_rows[~duplicated].sort_values(["geonameid", "date"]).reset_index(drop=True)
    counts = {"rows_in_responses": len(raw_rows), "duplicate_city_days_removed": int(duplicated.sum()),
              "rows_staged": len(staged), "cities": len(cities)}
    return staged, pd.DataFrame(cities), counts
