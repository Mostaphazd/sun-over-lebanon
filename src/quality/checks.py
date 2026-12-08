"""Data tests that run on every pipeline run, against the freshly built warehouse.

Severity:
  stop  -> the run fails and the previous warehouse is kept untouched;
  warn  -> the run continues and the warning is logged and stored.
Row-level problems never stop the run: they go to the quarantine table (rules.py).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import pandas as pd

from src import config

log = logging.getLogger(__name__)


@dataclass
class CheckResult:
    name: str
    severity: str      # "stop" or "warn"
    passed: bool
    detail: str


class DataQualityError(RuntimeError):
    pass


def _one(con, sql: str):
    return con.execute(sql).fetchone()[0]


def run_checks(con, expected_days: int, quarantine_share: float, grid_pairs: pd.DataFrame) -> list[CheckResult]:
    r: list[CheckResult] = []

    # 1. City selection: exactly 20 distinct cities, none of them a city section (PPLX).
    n, distinct, pplx, rasb = con.execute("""
        SELECT count(*), count(DISTINCT city_key),
               count(*) FILTER (WHERE feature_code IN ('PPLX')),
               count(*) FILTER (WHERE lower(asciiname) LIKE 'ra%s bayrut')
        FROM dim_city""").fetchone()
    r.append(CheckResult("city_selection_20_distinct_no_pplx", "stop",
                         n == config.N_CITIES and distinct == n and pplx == 0 and rasb == 0,
                         f"{n} cities, {distinct} distinct ids, {pplx} PPLX, {rasb} named Ra's Bayrut"))

    # 2. Every selected city still satisfies the selection rule.
    box = config.LEBANON_BBOX
    bad = _one(con, f"""SELECT count(*) FROM dim_city WHERE NOT (
        population > 0 AND latitude BETWEEN {box['lat_min']} AND {box['lat_max']}
        AND longitude BETWEEN {box['lon_min']} AND {box['lon_max']})""")
    r.append(CheckResult("city_rule_population_and_coordinates", "stop", bad == 0,
                         f"{bad} selected cities break the population/coordinate rule"))

    # 3. Unique key of the fact table: one row per city per day.
    dupes = _one(con, """SELECT count(*) FROM (SELECT city_key, date_key FROM fact_solar_day
                         GROUP BY ALL HAVING count(*) > 1)""")
    r.append(CheckResult("fact_unique_city_date", "stop", dupes == 0, f"{dupes} duplicated keys"))

    # 4. Required fields are not null.
    nulls = _one(con, """SELECT count(*) FROM fact_solar_day WHERE city_key IS NULL OR date_key IS NULL
                         OR radiation_mj_m2 IS NULL OR est_output_kwh IS NULL""")
    r.append(CheckResult("fact_required_not_null", "stop", nulls == 0, f"{nulls} rows with nulls"))

    # 5. Relationships: every fact row points to an existing city and date.
    orphans = _one(con, """SELECT count(*) FROM fact_solar_day f
        LEFT JOIN dim_city c USING (city_key) LEFT JOIN dim_date d USING (date_key)
        WHERE c.city_key IS NULL OR d.date_key IS NULL""")
    r.append(CheckResult("fact_foreign_keys", "stop", orphans == 0, f"{orphans} orphan rows"))

    # 6. Value ranges that are physically possible.
    out = _one(con, f"""SELECT count(*) FROM fact_solar_day WHERE radiation_mj_m2 < 0
        OR radiation_mj_m2 > {config.MAX_DAILY_RADIATION_MJ} OR est_output_kwh < 0
        OR precip_mm < 0 OR sunshine_s > daylight_s + {config.SUNSHINE_TOLERANCE_S}""")
    r.append(CheckResult("fact_value_ranges", "stop", out == 0, f"{out} rows out of range"))

    # 7. Date dimension covers the frozen interval with no gap.
    d_n, d_min, d_max = con.execute("SELECT count(*), min(date), max(date) FROM dim_date").fetchone()
    ok = d_n == expected_days and str(d_min) == config.START_DATE and str(d_max) == config.END_DATE
    r.append(CheckResult("dim_date_covers_interval", "stop", ok, f"{d_n} days {d_min}..{d_max}"))

    # 8. Coverage: rows per city = days in interval minus that city's quarantined days.
    cov = con.execute("""SELECT c.asciiname, count(f.date_key) AS n,
                                (SELECT count(*) FROM quarantine q WHERE q.geonameid = c.city_key) AS q
                         FROM dim_city c LEFT JOIN fact_solar_day f USING (city_key) GROUP BY ALL""").fetchall()
    short = [(name, n, q) for name, n, q in cov if n + q != expected_days]
    r.append(CheckResult("coverage_every_city_every_day", "stop", not short,
                         "all cities complete" if not short else f"incomplete: {short}"))

    # 9. Quarantine share stays small.
    r.append(CheckResult("quarantine_share_below_1pct", "warn",
                         quarantine_share <= config.QUARANTINE_WARN_SHARE,
                         f"{quarantine_share:.3%} of weather rows quarantined"))

    # 10. Grid resolution: distinct cities with identical radiation series (instructor comment 3).
    same = grid_pairs[grid_pairs["share_equal"] >= 0.99] if len(grid_pairs) else grid_pairs
    pairs = [f"{a}/{b}" for a, b in zip(same["city_a"], same["city_b"])]
    r.append(CheckResult("grid_identical_series", "warn", len(same) == 0,
                         "no pair of cities shares a radiation series" if not pairs else
                         f"{len(pairs)} pairs share >= 99% of daily values: " + ", ".join(pairs[:6])
                         + (" ..." if len(pairs) > 6 else "")))
    for c in r:
        (log.info if c.passed else log.warning)("check %-40s %-4s %s  %s", c.name, c.severity,
                                                 "PASS" if c.passed else "FAIL", c.detail)
    return r


def enforce(results: list[CheckResult]) -> None:
    failed = [c for c in results if c.severity == "stop" and not c.passed]
    if failed:
        raise DataQualityError("stopping checks failed: " + "; ".join(f"{c.name} ({c.detail})" for c in failed))
