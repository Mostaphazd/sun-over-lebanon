"""Quarantine rules, the many-to-one join and the response validation."""
from datetime import date

import pandas as pd
import pytest

from src import config
from src.extract.openmeteo import validate_payload
from src.extract.http import retry_after_seconds
from src.pipeline import JoinError, join_to_cities
from src.quality import rules
from tests.fakes import weather_payload


def city_days(values: list[dict]) -> pd.DataFrame:
    base = {"geonameid": 1, "radiation_mj_m2": 20.0, "sunshine_s": 30000.0, "daylight_s": 40000.0,
            "tmax_c": 25.0, "precip_mm": 0.0, "raw_path": "openmeteo/city_1.json"}
    return pd.DataFrame([{**base, "date": date(2020, 1, i + 1), **v} for i, v in enumerate(values)])


def test_quarantine_keeps_one_row_with_all_reasons():
    df = city_days([{}, {"radiation_mj_m2": None}, {"radiation_mj_m2": -1.0, "precip_mm": -2.0},
                    {"sunshine_s": 50000.0}, {"tmax_c": None}, {"radiation_mj_m2": 1.0}])
    valid, quarantine, warnings = rules.split(df, run_id="test")
    assert len(valid) + len(quarantine) == len(df)           # nothing lost, nothing counted twice
    assert len(quarantine) == 3
    reasons = quarantine.set_index("date")["reasons"]
    assert reasons[date(2020, 1, 2)] == "radiation missing"
    assert reasons[date(2020, 1, 3)] == "radiation negative; precipitation negative"
    assert reasons[date(2020, 1, 4)] == "sunshine longer than daylight"
    # unusual but possible values stay in, with a warning
    assert warnings["optional measure missing"] == 1
    assert any(v == 1 for k, v in warnings.items() if k.startswith("very low radiation"))


def test_join_is_many_to_one_and_fails_on_unmatched_rows():
    dim = pd.DataFrame({"city_key": [1, 2]})
    joined, counts = join_to_cities(city_days([{}, {}, {}]), dim)
    assert counts == {"rows_before_join": 3, "rows_after_join": 3, "unmatched_rows": 0}
    with pytest.raises(JoinError):
        join_to_cities(city_days([{"geonameid": 99}]), dim)
    with pytest.raises(Exception):                            # a duplicated city would multiply rows
        join_to_cities(city_days([{}]), pd.DataFrame({"city_key": [1, 1]}))


def test_response_validation_catches_bad_structure():
    good = weather_payload(33.9, 35.5, "2020-01-01", "2020-01-10", config.DAILY_VARIABLES)
    assert validate_payload(good, "2020-01-01", "2020-01-10", config.DAILY_VARIABLES)["days_returned"] == 10
    short = weather_payload(33.9, 35.5, "2020-01-01", "2020-01-08", config.DAILY_VARIABLES)
    with pytest.raises(ValueError, match="expected 10 days"):
        validate_payload(short, "2020-01-01", "2020-01-10", config.DAILY_VARIABLES)
    broken = weather_payload(33.9, 35.5, "2020-01-01", "2020-01-10", config.DAILY_VARIABLES)
    broken["daily"]["precipitation_sum"].pop()
    with pytest.raises(ValueError, match="differ in length"):
        validate_payload(broken, "2020-01-01", "2020-01-10", config.DAILY_VARIABLES)
    assert retry_after_seconds("30") == 30.0 and retry_after_seconds(None) is None
