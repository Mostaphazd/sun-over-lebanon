"""The business rule: estimated daily output of a rooftop system (instructor comment 1).

Units, step by step:
  irradiation [kWh/m2/day]   = radiation [MJ/m2/day] / 3.6          (1 kWh = 3.6 MJ)
  peak-sun hours [h/day]      = irradiation [kWh/m2/day] / 1 kW/m2  (reference irradiance)
  output [kWh/day]            = peak-sun hours [h] x 5 kWp x 0.75

The radiation is measured on a horizontal (flat) surface. A panel tilted
towards the south usually collects more over a year, so the figures are
expected to be conservative; this is a simplifying expectation, not a promise
for every day or every roof. The output is an estimate from a simple model,
not a measured production.
"""
from __future__ import annotations

from src import config


def irradiation_kwh_m2(radiation_mj_m2):
    return radiation_mj_m2 / config.MJ_PER_KWH


def peak_sun_hours(irradiation):
    return irradiation / config.REFERENCE_IRRADIANCE_KW_M2


def daily_output_kwh(radiation_mj_m2, capacity_kwp: float = config.CAPACITY_KWP,
                     performance_ratio: float = config.PERFORMANCE_RATIO):
    """Works on a number or on a pandas Series; a missing value stays missing."""
    return peak_sun_hours(irradiation_kwh_m2(radiation_mj_m2)) * capacity_kwp * performance_ratio
