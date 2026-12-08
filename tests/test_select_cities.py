"""The city-selection rule (instructor comment 2)."""
import pandas as pd
import pytest

from src.transform import geonames
from src.transform.select_cities import select_cities
from tests.fakes import fake_places, place


def staged(rows):
    df, _ = geonames.stage(pd.DataFrame(rows, columns=geonames.COLUMNS))
    return df


def test_pplx_section_is_excluded_even_with_a_large_population():
    selected, audit = select_cities(staged(fake_places()))
    assert len(selected) == 20 and selected["geonameid"].is_unique
    assert "PPLX" not in set(selected["feature_code"])
    assert 2 not in set(selected["geonameid"])             # "Capital Section", 1.5 million, PPLX
    reason = audit.set_index("geonameid").loc[2, "exclusion_reason"]
    assert reason.startswith("feature code PPLX")


def test_population_and_coordinates_rules_and_ranking():
    selected, audit = select_cities(staged(fake_places()))
    reasons = audit.set_index("geonameid")["exclusion_reason"]
    assert reasons[4] == "no population recorded"            # population 0 = not recorded
    assert reasons[5] == "invalid coordinates"               # 900k but outside Lebanon
    assert 3 not in reasons.index                            # a mountain is not class P
    assert selected["selection_rank"].tolist() == list(range(1, 21))
    assert selected["population"].is_monotonic_decreasing


def test_ties_are_broken_by_smaller_geonameid_and_order_is_deterministic():
    rows = fake_places()
    a, _ = select_cities(staged(rows))
    b, _ = select_cities(staged(list(reversed(rows))))     # same data, file order reversed
    assert a["geonameid"].tolist() == b["geonameid"].tolist()
    tied = a[a["population"] == 100_000]["geonameid"].tolist()
    assert tied == sorted(tied) == [100, 101]


def test_fails_loudly_when_fewer_than_20_places_are_eligible():
    rows = [place(i, f"T{i}", "PPL", 1000 + i, 33.5, 35.5) for i in range(1, 10)]
    with pytest.raises(ValueError, match="only 9 eligible"):
        select_cities(staged(rows))
