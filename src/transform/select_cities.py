"""The city-selection rule (instructor comment 2).

A place is eligible when all of these hold:
  1. country code LB;
  2. feature class P (populated place);
  3. feature code is not PPLX ("section of populated place", e.g. Ra's Bayrut);
  4. a positive population is recorded;
  5. latitude and longitude are present and inside a box around Lebanon.
Eligible places are sorted by population (largest first), ties broken by the
smaller GeoNames id, and the first 20 are kept. Nothing else is excluded.
"""
from __future__ import annotations

import math

import pandas as pd

from src import config

AUDIT_COLUMNS = ["selection_rank", "selected", "geonameid", "name", "asciiname",
                 "feature_class", "feature_code", "population", "latitude", "longitude",
                 "admin1_code", "modification_date", "exclusion_reason"]


def exclusion_reason(row: pd.Series) -> str | None:
    """First rule a place fails, or None when it is eligible."""
    box = config.LEBANON_BBOX
    country, fclass, fcode = (None if pd.isna(row[c]) else row[c]
                              for c in ("country_code", "feature_class", "feature_code"))
    if country != config.COUNTRY_CODE:
        return "not LB"
    if fclass != "P":
        return "not feature class P"
    if fcode in config.EXCLUDED_FEATURE_CODES:
        return f"feature code {fcode} (section of a city)"
    if pd.isna(row["population"]) or row["population"] <= 0:
        return "no population recorded"
    lat, lon = row["latitude"], row["longitude"]
    if pd.isna(lat) or pd.isna(lon) or not (box["lat_min"] <= lat <= box["lat_max"]
                                            and box["lon_min"] <= lon <= box["lon_max"]):
        return "invalid coordinates"
    return None


def select_cities(staged: pd.DataFrame, n: int = config.N_CITIES) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (selected cities, audit of every feature-class-P place)."""
    places = staged[staged["feature_class"].fillna("") == "P"].copy()
    places["exclusion_reason"] = places.apply(exclusion_reason, axis=1)
    eligible = places[places["exclusion_reason"].isna()].sort_values(
        ["population", "geonameid"], ascending=[False, True], kind="mergesort")
    eligible["selection_rank"] = range(1, len(eligible) + 1)
    places = places.merge(eligible[["geonameid", "selection_rank"]], on="geonameid", how="left")
    places["selected"] = places["selection_rank"].le(n).fillna(False).astype(bool)
    places.loc[places["exclusion_reason"].isna() & ~places["selected"], "exclusion_reason"] = (
        f"eligible, ranked below {n}")
    audit = places.sort_values(["selection_rank", "population", "geonameid"],
                               ascending=[True, False, True], na_position="last")[AUDIT_COLUMNS]
    selected = audit[audit["selected"]].reset_index(drop=True)
    if len(selected) < n:
        raise ValueError(f"only {len(selected)} eligible places; the rule needs {n}")
    return selected, audit.reset_index(drop=True)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def close_pairs(selected: pd.DataFrame, max_km: float = 5.0) -> pd.DataFrame:
    """Selected places closer than max_km: possible parts of one settlement, to review."""
    rows = []
    recs = selected.to_dict("records")
    for i, a in enumerate(recs):
        for b in recs[i + 1:]:
            km = haversine_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
            if km < max_km:
                rows.append({"city_a": a["asciiname"], "city_b": b["asciiname"],
                             "code_a": a["feature_code"], "code_b": b["feature_code"],
                             "distance_km": round(km, 2)})
    return pd.DataFrame(rows, columns=["city_a", "city_b", "code_a", "code_b", "distance_km"])


def shared_names(selected: pd.DataFrame, staged: pd.DataFrame) -> pd.DataFrame:
    """Selected places that share a name or an alternate name: possible duplicates."""
    alts = staged.set_index("geonameid")["alternatenames"]
    names = {}
    for r in selected.to_dict("records"):
        extra = alts.get(r["geonameid"])
        extra = [] if pd.isna(extra) else str(extra).split(",")
        names[r["asciiname"]] = {x.strip().lower() for x in [r["name"], r["asciiname"], *extra] if x and x.strip()}
    rows = []
    keys = list(names)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            common = sorted(names[a] & names[b])
            if common:
                rows.append({"city_a": a, "city_b": b, "shared_names": "; ".join(common[:10])})
    return pd.DataFrame(rows, columns=["city_a", "city_b", "shared_names"])
