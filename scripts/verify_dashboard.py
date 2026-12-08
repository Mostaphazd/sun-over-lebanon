"""Check the dashboard's numbers against independent SQL on the warehouse.

The dashboard computes shortfall days in pandas (src.analysis.scenario); this
script counts them again with plain SQL, for several demands and selections.
Run:  python scripts/verify_dashboard.py      (exit code 0 = all match)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import views  # noqa: E402
from src import config  # noqa: E402

CASES = [  # (description, number of largest cities, first year, last year, demand)
    ("all cities, all years", 20, 2020, 2026, 15.0),
    ("all cities, all years", 20, 2020, 2026, 20.0),
    ("all cities, all years", 20, 2020, 2026, 10.0),
    ("5 largest, 2021-2023", 5, 2021, 2023, 15.0),
    ("one city, partial year 2026", 1, 2026, 2026, 12.5),
]


def sql_numbers(con, keys, y0, y1, demand):
    marks = ",".join("?" * len(keys))
    return con.execute(f"""
        SELECT count(*) AS valid_days,
               count(*) FILTER (WHERE est_output_kwh < ?) AS shortfall_days,
               avg(est_output_kwh) AS mean_output
        FROM fact_solar_day f JOIN dim_date d USING (date_key)
        WHERE city_key IN ({marks}) AND d.year BETWEEN ? AND ?""", [demand, *keys, y0, y1]).fetchone()


def main() -> int:
    cities = views.cities()
    complete = views.complete_years()
    con = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    report, ok = [], True
    for desc, n, y0, y1, demand in CASES:
        keys = cities["city_key"].head(n).tolist()
        k = views.kpis(views.city_days(keys, y0, y1), demand, views.calendar_days(y0, y1), n, complete)
        valid, short, mean = sql_numbers(con, keys, y0, y1, demand)
        match = (k["valid_days"] == valid and k["shortfall_days"] == short
                 and abs(k["mean_output"] - mean) < 1e-9)
        ok &= match
        report.append({"case": desc, "demand": demand, "dashboard_shortfall_days": k["shortfall_days"],
                       "sql_shortfall_days": short, "dashboard_valid_days": k["valid_days"],
                       "sql_valid_days": valid, "dashboard_mean": round(k["mean_output"], 6),
                       "sql_mean": round(mean, 6), "match": match})
    con.close()
    out = config.RESULTS_DIR / "dashboard_verification.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for r in report:
        print(f"{'OK ' if r['match'] else 'BAD'} {r['case']:<30} demand {r['demand']:>5}: "
              f"{r['dashboard_shortfall_days']} vs {r['sql_shortfall_days']} shortfall days")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
