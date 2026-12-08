"""Demand-dependent measures, computed at query time (instructor comment 4).

The household need is a parameter chosen by the user, not data, so nothing
in this module is stored in the fact table. The dashboard and the exported
report tables both call these functions, so they always agree.

For a chosen demand D (kWh/day) and an estimated output P (kWh/day):
  shortfall day   P < D            (a day exactly at D is NOT a shortfall)
  deficit         max(D - P, 0)
  surplus         max(P - D, 0)
  shortfall %     shortfall days / valid observed days x 100
A missing output is neither a shortfall nor a sufficient day: it is left out.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def daily_balance(output_kwh: pd.Series, demand_kwh: float) -> pd.DataFrame:
    """One row per day: valid?, shortfall?, deficit, surplus."""
    out = pd.to_numeric(output_kwh, errors="coerce").astype("float64")
    valid = out.notna()
    shortfall = (out < demand_kwh).astype("boolean").mask(~valid)   # missing stays missing
    return pd.DataFrame({
        "valid": valid,
        "shortfall": shortfall,
        "deficit_kwh": (demand_kwh - out).clip(lower=0),   # NaN stays NaN
        "surplus_kwh": (out - demand_kwh).clip(lower=0),
    }, index=out.index)


def summarize(df: pd.DataFrame, demand_kwh: float, by: list[str] | None = None,
              output_col: str = "est_output_kwh") -> pd.DataFrame:
    """Shortfall measures for the whole table, or per group (city, year, month ...)."""
    work = daily_balance(df[output_col], demand_kwh)
    work["output"] = df[output_col]
    work["shortfall_days"] = work["shortfall"].fillna(False).astype(int)
    keys = by or []
    for k in keys:
        work[k] = df[k]
    groups = work.groupby(keys, observed=True, sort=True) if keys else work.assign(_all=1).groupby("_all")
    res = groups.agg(valid_days=("valid", "sum"),
                     shortfall_days=("shortfall_days", "sum"),
                     mean_output_kwh=("output", "mean"),
                     total_deficit_kwh=("deficit_kwh", "sum"),
                     total_surplus_kwh=("surplus_kwh", "sum")).reset_index()
    res = res.drop(columns="_all", errors="ignore")
    res["valid_days"] = res["valid_days"].astype(int)
    res["shortfall_pct"] = 100.0 * res["shortfall_days"] / res["valid_days"].replace(0, np.nan)
    res["demand_kwh"] = float(demand_kwh)
    return res
