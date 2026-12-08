"""Weather-grid resolution check (instructor comment 3).

The API returns the value of a model grid cell, not of a city. Two nearby
cities can therefore receive the same series. For every pair of selected
cities this compares the radiation values exactly as the API returned them
(0.01 MJ/m2 precision, no rounding by us) on the days both have a value.
"""
from __future__ import annotations

import itertools

import pandas as pd


def pair_table(valid: pd.DataFrame, cities: pd.DataFrame) -> pd.DataFrame:
    """valid: city-days (geonameid, date, radiation_mj_m2, tmax_c);
    cities: geonameid, asciiname, requested and grid coordinates."""
    rad = valid.pivot(index="date", columns="geonameid", values="radiation_mj_m2")
    tmax = valid.pivot(index="date", columns="geonameid", values="tmax_c")
    info = cities.set_index("geonameid")
    rows = []
    for a, b in itertools.combinations(sorted(rad.columns), 2):
        both = rad[[a, b]].dropna()
        if both.empty:
            continue
        diff = (both[a] - both[b]).abs()
        t = tmax[[a, b]].dropna()
        ia, ib = info.loc[a], info.loc[b]
        rows.append({
            "city_a": ia["asciiname"], "city_b": ib["asciiname"],
            "overlap_days": len(both),
            "share_equal": float((diff == 0).mean()),
            "mean_abs_diff_mj": float(diff.mean()),
            "max_abs_diff_mj": float(diff.max()),
            "correlation": float(both[a].corr(both[b])),
            "same_grid_cell": bool(ia["grid_latitude"] == ib["grid_latitude"]
                                   and ia["grid_longitude"] == ib["grid_longitude"]),
            "grid_a": f"{ia['grid_latitude']:.4f},{ia['grid_longitude']:.4f}",
            "grid_b": f"{ib['grid_latitude']:.4f},{ib['grid_longitude']:.4f}",
            "share_equal_tmax": float((t[a] == t[b]).mean()) if len(t) else float("nan"),
        })
    cols = ["city_a", "city_b", "overlap_days", "share_equal", "mean_abs_diff_mj", "max_abs_diff_mj",
            "correlation", "same_grid_cell", "grid_a", "grid_b", "share_equal_tmax"]
    return (pd.DataFrame(rows, columns=cols)
            .sort_values(["share_equal", "correlation"], ascending=False).reset_index(drop=True))
