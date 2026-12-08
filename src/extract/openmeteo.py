"""Extraction for source 1 (API): Open-Meteo Historical Weather, daily values.

One request per selected city covers the whole frozen interval; the endpoint
returns all days at once, so there is no pagination. The response bytes are
saved untouched before anything is parsed. The API does not know GeoNames
ids, so the id and the coordinates we asked for are recorded in the manifest
next to the file. The grid cell the API actually used (latitude, longitude,
elevation) is copied from the response into the manifest as well.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, timedelta

import pandas as pd

from src import config
from src.extract.http import ExtractionError, get_with_retry
from src.extract.snapshot import Snapshot, sha256_bytes, utc_now

log = logging.getLogger(__name__)
SOURCE = "openmeteo"


def request_params(lat: float, lon: float) -> dict:
    return {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "start_date": config.START_DATE,
        "end_date": config.END_DATE,
        "daily": ",".join(config.DAILY_VARIABLES),
        "timezone": config.TIMEZONE,
    }


def validate_payload(payload: dict, start: str, end: str, variables: list[str]) -> dict:
    """Check the structure of one response; return facts about it or raise ValueError."""
    if payload.get("error"):
        raise ValueError(f"API error: {payload.get('reason')}")
    daily, units = payload.get("daily"), payload.get("daily_units")
    if not isinstance(daily, dict) or not isinstance(units, dict):
        raise ValueError("response has no 'daily' or 'daily_units' object")
    missing = [v for v in ["time", *variables] if v not in daily]
    if missing:
        raise ValueError(f"variables missing from response: {missing}")
    n = len(daily["time"])
    lengths = {v: len(daily[v]) for v in variables if len(daily[v]) != n}
    if lengths:
        raise ValueError(f"arrays differ in length from time ({n}): {lengths}")
    days = [date.fromisoformat(t) for t in daily["time"]]
    expected = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if not days or days[0].isoformat() != start or days[-1].isoformat() != end or n != expected:
        raise ValueError(f"returned {n} days {days[0] if days else None}..{days[-1] if days else None},"
                         f" expected {expected} days {start}..{end}")
    gaps = [d for d, nxt in zip(days, days[1:]) if nxt - d != timedelta(days=1)]
    if gaps:
        raise ValueError(f"dates are not consecutive after {gaps[:3]}")
    nulls = {v: sum(x is None for x in daily[v]) for v in variables}
    return {
        "grid_latitude": payload.get("latitude"),
        "grid_longitude": payload.get("longitude"),
        "grid_elevation_m": payload.get("elevation"),
        "timezone": payload.get("timezone"),
        "utc_offset_seconds": payload.get("utc_offset_seconds"),
        "first_date": days[0].isoformat(),
        "last_date": days[-1].isoformat(),
        "days_returned": n,
        "units": {v: units.get(v) for v in variables},
        "null_counts": nulls,
    }


def extract(snapshot: Snapshot, session, cities: pd.DataFrame) -> list[dict]:
    """Request every selected city not yet in the snapshot. Raise if any city fails."""
    done = {f["requested"]["geonameid"] for f in snapshot.accepted_files(SOURCE)}
    failures = []
    todo = [c for c in cities.to_dict("records") if int(c["geonameid"]) not in done]
    log.info("Open-Meteo: %d cities to request (%d already in snapshot)", len(todo), len(done))
    for i, city in enumerate(todo):
        gid = int(city["geonameid"])
        params = request_params(float(city["latitude"]), float(city["longitude"]))
        requested = {"geonameid": gid, "asciiname": city["asciiname"],
                     "latitude": float(city["latitude"]), "longitude": float(city["longitude"])}
        retrieved_at = utc_now()
        try:
            response, attempts = get_with_retry(session, config.OPENMETEO_URL, params)
        except ExtractionError as exc:
            log.error("city %s (%d) failed: %s", city["asciiname"], gid, exc)
            failures.append(gid)
            snapshot.manifest["errors"].append({"geonameid": gid, "error": str(exc), "at": retrieved_at})
            snapshot.save()
            continue
        data = response.content
        path = snapshot.write_raw(f"openmeteo/city_{gid}.json", data)   # raw bytes first
        entry = {
            "source": SOURCE, "url": config.OPENMETEO_URL, "params": params,
            "requested": requested, "retrieved_at_utc": retrieved_at,
            "http_status": response.status_code, "attempts": attempts,
            "raw_path": path.relative_to(snapshot.folder).as_posix(),
            "bytes": len(data), "sha256": sha256_bytes(data),
        }
        try:
            facts = validate_payload(json.loads(data), config.START_DATE, config.END_DATE,
                                     config.DAILY_VARIABLES)
        except (ValueError, json.JSONDecodeError) as exc:
            entry.update(status="invalid", error=str(exc), record_count=0)
            snapshot.add_file(entry)
            log.error("city %s (%d) returned an invalid response: %s", city["asciiname"], gid, exc)
            failures.append(gid)
            continue
        entry.update(status="ok", record_count=facts["days_returned"], returned=facts)
        snapshot.add_file(entry)
        log.info("city %2d/%d %-20s %d days, grid %.4f,%.4f, null radiation days %d",
                 len(done) + i + 1, len(cities), city["asciiname"], facts["days_returned"],
                 facts["grid_latitude"], facts["grid_longitude"],
                 facts["null_counts"]["shortwave_radiation_sum"])
        if i < len(todo) - 1:
            time.sleep(config.REQUEST_PAUSE_SECONDS)    # politeness between requests
    if failures:
        raise ExtractionError(f"{len(failures)} cities failed: {failures}. "
                              f"Run again with --resume {snapshot.snapshot_id}")
    return snapshot.accepted_files(SOURCE)
