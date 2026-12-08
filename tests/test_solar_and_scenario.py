"""The business rule and the demand-dependent measures."""
import math

import pandas as pd
import pytest

from src.analysis.scenario import daily_balance, summarize
from src.transform import solar


def test_unit_conversion_and_output():
    # 3.6 MJ/m2 = 1 kWh/m2 = 1 peak-sun hour -> 1 h x 5 kWp x 0.75 = 3.75 kWh
    assert solar.irradiation_kwh_m2(3.6) == pytest.approx(1.0)
    assert solar.peak_sun_hours(1.0) == pytest.approx(1.0)
    assert solar.daily_output_kwh(3.6) == pytest.approx(3.75)
    # a typical summer day: 28.8 MJ/m2 = 8 kWh/m2 -> 30 kWh
    assert solar.daily_output_kwh(28.8) == pytest.approx(30.0)
    # zero sun gives zero output; a missing value stays missing
    assert solar.daily_output_kwh(0.0) == 0.0
    out = solar.daily_output_kwh(pd.Series([7.2, None]))
    assert out.iloc[0] == pytest.approx(7.5) and math.isnan(out.iloc[1])


def test_shortfall_below_at_above_and_missing():
    bal = daily_balance(pd.Series([14.9, 15.0, 15.1, None]), demand_kwh=15.0)
    assert bal["shortfall"].tolist()[:3] == [True, False, False]      # exactly at demand is enough
    assert pd.isna(bal["shortfall"].iloc[3])                          # missing is neither
    assert bal["deficit_kwh"].round(6).tolist()[:3] == [0.1, 0.0, 0.0]
    assert bal["surplus_kwh"].round(6).tolist()[:3] == [0.0, 0.0, 0.1]
    assert bal["valid"].tolist() == [True, True, True, False]


def test_summary_counts_only_valid_days_and_follows_demand():
    df = pd.DataFrame({"city": ["A"] * 4 + ["B"] * 2,
                       "est_output_kwh": [10.0, 20.0, None, 16.0, 12.0, 30.0]})
    s15 = summarize(df, 15.0, by=["city"]).set_index("city")
    assert s15.loc["A", "valid_days"] == 3 and s15.loc["A", "shortfall_days"] == 1
    assert s15.loc["A", "shortfall_pct"] == pytest.approx(100 / 3)
    # changing the demand changes the answer without touching the data
    s25 = summarize(df, 25.0, by=["city"]).set_index("city")
    assert s25.loc["A", "shortfall_days"] == 3 and s25.loc["B", "shortfall_days"] == 1
    assert df["est_output_kwh"].isna().sum() == 1     # input unchanged
    total = summarize(df, 15.0)
    assert total.loc[0, "valid_days"] == 5 and total.loc[0, "shortfall_days"] == 2
