"""Synthetic test fixtures. They exist only to test code paths and never
enter the reported results (the real data lives in data/raw/)."""
from __future__ import annotations

import io
import json
import math
import zipfile
from datetime import date, timedelta

from src.transform.geonames import COLUMNS


def place(gid, name, code, pop, lat, lon, fclass="P", country="LB", modified="2024-01-01"):
    row = dict.fromkeys(COLUMNS, "")
    row.update(geonameid=str(gid), name=name, asciiname=name, latitude=str(lat),
               longitude=str(lon), feature_class=fclass, feature_code=code,
               country_code=country, population=str(pop), dem="-9999",
               timezone="Asia/Beirut", modification_date=modified)
    return row


def fake_places(n_cities: int = 24) -> list[dict]:
    rows = [
        place(1, "Capital", "PPLC", 2_000_000, 33.89, 35.50),
        place(2, "Capital Section", "PPLX", 1_500_000, 33.90, 35.48),   # must be excluded
        place(3, "Mountain", "MT", 0, 33.8, 35.9, fclass="T"),
        place(4, "No Population Village", "PPL", 0, 34.0, 35.7),
        place(5, "Outside Box", "PPL", 900_000, 10.0, 10.0),            # invalid coordinates
    ]
    for i in range(n_cities):
        rows.append(place(100 + i, f"Town {i:02d}", "PPL", 100_000 - 1000 * (i // 2),  # ties in pairs
                          33.1 + 0.06 * i, 35.2 + 0.05 * i))
    return rows


def lb_zip(rows: list[dict]) -> bytes:
    text = "\n".join("\t".join(r[c] for c in COLUMNS) for r in rows) + "\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("LB.txt", text)
    return buf.getvalue()


def weather_payload(lat, lon, start, end, variables, seed=0, null_last=0, units=None):
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    days = [(d0 + timedelta(i)).isoformat() for i in range((d1 - d0).days + 1)]
    doy = [date.fromisoformat(d).timetuple().tm_yday for d in days]
    rad = [round(18 + 9 * math.sin(2 * math.pi * (x - 80) / 365) + (seed % 3), 2) for x in doy]
    daylight = [round(43_200 + 8_000 * math.sin(2 * math.pi * (x - 80) / 365), 2) for x in doy]
    values = {
        "shortwave_radiation_sum": rad,
        "sunshine_duration": [round(0.8 * d, 2) for d in daylight],
        "daylight_duration": daylight,
        "temperature_2m_max": [round(15 + 12 * math.sin(2 * math.pi * (x - 110) / 365), 1) for x in doy],
        "precipitation_sum": [0.0 if x % 5 else 3.2 for x in doy],
    }
    if null_last:
        for v in values.values():
            v[-null_last:] = [None] * null_last
    default_units = {"shortwave_radiation_sum": "MJ/m²", "sunshine_duration": "s",
                     "daylight_duration": "s", "temperature_2m_max": "°C", "precipitation_sum": "mm"}
    return {
        "latitude": round(lat * 10) / 10, "longitude": round(lon * 10) / 10, "elevation": 50.0,
        "generationtime_ms": 1.0, "utc_offset_seconds": 7200, "timezone": "Asia/Beirut",
        "timezone_abbreviation": "GMT+2",
        "daily_units": {"time": "iso8601", **(units or default_units)},
        "daily": {"time": days, **{v: values[v] for v in variables}},
    }


class FakeResponse:
    def __init__(self, content: bytes, status: int = 200, headers=None):
        self.content, self.status_code, self.headers = content, status, headers or {}
        self.text = content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)


def fake_get_factory(rows=None, fail_once=None, null_last=0):
    """Return a function that replaces requests.Session.get for both sources."""
    zip_bytes = lb_zip(rows or fake_places())
    calls = {"n": 0, "failed": set()}

    def fake_get(self, url, params=None, timeout=None):
        calls["n"] += 1
        if url.endswith("LB.zip"):
            return FakeResponse(zip_bytes)
        lat, lon = float(params["latitude"]), float(params["longitude"])
        key = (lat, lon)
        if fail_once and key not in calls["failed"]:
            calls["failed"].add(key)
            return FakeResponse(b'{"error":true,"reason":"Minutely limit"}', 429, {"Retry-After": "0"})
        payload = weather_payload(lat, lon, params["start_date"], params["end_date"],
                                  params["daily"].split(","), seed=int(lat * 100), null_last=null_last)
        return FakeResponse(json.dumps(payload).encode())

    fake_get.calls = calls
    return fake_get
