"""Answers to the research question, computed from the warehouse and exported.

Everything here reads fact_solar_day and the dimensions, and uses the same
scenario.summarize function as the dashboard. Run it alone with:
    python -m src.analysis.findings
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import duckdb
import pandas as pd

from src import config
from src.analysis.scenario import summarize

log = logging.getLogger(__name__)

FACT_SQL = """
SELECT c.city_key, c.asciiname AS city, c.population_rank, d.date, d.year, d.month, d.month_name,
       d.season, d.is_complete_year, f.radiation_mj_m2, f.est_output_kwh
FROM fact_solar_day f JOIN dim_city c USING (city_key) JOIN dim_date d USING (date_key)
"""


def load(db: Path) -> pd.DataFrame:
    con = duckdb.connect(str(db), read_only=True)
    try:
        return con.execute(FACT_SQL).df()
    finally:
        con.close()


def compute(df: pd.DataFrame, grid_pairs: pd.DataFrame | None = None) -> tuple[dict, dict]:
    """Return (tables, headline numbers)."""
    full = df[df["is_complete_year"]]                 # common period: complete years only
    years = sorted(full["year"].unique())
    partial = df[~df["is_complete_year"]]
    tables, head = {}, {}

    # 1. City ranking over the complete years (every city has the same days).
    rank = (full.groupby(["city", "population_rank"], as_index=False)
            .agg(mean_output_kwh=("est_output_kwh", "mean"), valid_days=("est_output_kwh", "count"))
            .sort_values("mean_output_kwh", ascending=False).reset_index(drop=True))
    top = rank["mean_output_kwh"].max()
    rank["gap_to_top_kwh"] = top - rank["mean_output_kwh"]
    rank["gap_to_top_pct"] = 100 * rank["gap_to_top_kwh"] / top
    tables["city_ranking"] = rank
    hi, lo = rank.iloc[0], rank.iloc[-1]
    head["ranking_period"] = f"{years[0]}-{years[-1]} ({len(years)} complete years)"
    head["highest_city"] = {"city": hi["city"], "mean_kwh": round(hi["mean_output_kwh"], 2)}
    head["lowest_city"] = {"city": lo["city"], "mean_kwh": round(lo["mean_output_kwh"], 2)}
    head["city_spread_kwh"] = round(top - lo["mean_output_kwh"], 2)
    head["city_spread_pct_of_lowest"] = round(100 * (top - lo["mean_output_kwh"]) / lo["mean_output_kwh"], 1)
    head["valid_days_per_city"] = sorted(rank["valid_days"].unique().tolist())

    # 2. Seasonal profile: mean daily output per calendar month (all cities, complete years).
    month = (full.groupby(["month", "month_name"], as_index=False)
             .agg(mean_output_kwh=("est_output_kwh", "mean")).sort_values("month"))
    tables["monthly_profile"] = month
    tables["city_month_profile"] = (full.groupby(["city", "month"], as_index=False)
                                    .agg(mean_output_kwh=("est_output_kwh", "mean")))
    best, worst = month.loc[month["mean_output_kwh"].idxmax()], month.loc[month["mean_output_kwh"].idxmin()]
    head["best_month"] = {"month": best["month_name"], "mean_kwh": round(best["mean_output_kwh"], 2)}
    head["worst_month"] = {"month": worst["month_name"], "mean_kwh": round(worst["mean_output_kwh"], 2)}
    head["seasonal_spread_kwh"] = round(best["mean_output_kwh"] - worst["mean_output_kwh"], 2)
    head["seasonal_vs_geographic_ratio"] = round(head["seasonal_spread_kwh"] / head["city_spread_kwh"], 1)

    # 3. Year to year (all cities).
    tables["yearly_mean"] = (df.groupby(["year", "is_complete_year"], as_index=False)
                             .agg(mean_output_kwh=("est_output_kwh", "mean"),
                                  city_days=("est_output_kwh", "count")))

    # 4. Shortfall days per complete year, for each demand scenario.
    per_year = pd.concat([summarize(full, d, by=["city", "year"]) for d in config.DEMAND_SCENARIOS_KWH])
    tables["shortfall_city_year"] = per_year
    per_city = (per_year.groupby(["demand_kwh", "city"], as_index=False)
                .agg(mean_shortfall_days_per_year=("shortfall_days", "mean"),
                     min_days=("shortfall_days", "min"), max_days=("shortfall_days", "max"),
                     mean_shortfall_pct=("shortfall_pct", "mean")))
    tables["shortfall_city_scenarios"] = per_city
    scen = (per_city.groupby("demand_kwh", as_index=False)
            .agg(mean_days_per_year_all_cities=("mean_shortfall_days_per_year", "mean"),
                 fewest_city_days=("mean_shortfall_days_per_year", "min"),
                 most_city_days=("mean_shortfall_days_per_year", "max")))
    tables["shortfall_scenarios"] = scen
    head["scenarios"] = [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in r.items()}
                         for r in scen.to_dict("records")]
    d15 = per_city[per_city["demand_kwh"] == config.DEFAULT_DEMAND_KWH].sort_values("mean_shortfall_days_per_year")
    head["default_demand_fewest"] = {"city": d15.iloc[0]["city"],
                                     "days_per_year": round(d15.iloc[0]["mean_shortfall_days_per_year"], 1)}
    head["default_demand_most"] = {"city": d15.iloc[-1]["city"],
                                   "days_per_year": round(d15.iloc[-1]["mean_shortfall_days_per_year"], 1)}

    y15 = per_year[per_year["demand_kwh"] == config.DEFAULT_DEMAND_KWH]
    by_year = y15.groupby("year", as_index=False)["shortfall_days"].mean()
    tables["shortfall_by_year_15"] = by_year
    head["days_by_year_at_15"] = {int(y): round(d, 1) for y, d in zip(by_year["year"], by_year["shortfall_days"])}
    head["city_year_range_at_15"] = [int(y15["shortfall_days"].min()), int(y15["shortfall_days"].max())]

    # 5. Shortfall by season at the default demand (complete years).
    tables["shortfall_season"] = summarize(full, config.DEFAULT_DEMAND_KWH, by=["season"])

    # 6. The partial year is reported as a percentage, never as a yearly count.
    if len(partial):
        p = pd.concat([summarize(partial, d) for d in config.DEMAND_SCENARIOS_KWH])
        p["period"] = f"{partial['date'].min()} to {partial['date'].max()} (partial year)"
        tables["shortfall_partial_period"] = p
        full15 = summarize(full, config.DEFAULT_DEMAND_KWH)
        same_months = full[full["month"].isin(partial["month"].unique())]
        head["partial_period"] = {
            "period": p["period"].iloc[0],
            "shortfall_pct_at_15": round(float(p.loc[p["demand_kwh"] == 15.0, "shortfall_pct"].iloc[0]), 1),
            "complete_years_same_months_pct_at_15": round(float(
                summarize(same_months, config.DEFAULT_DEMAND_KWH)["shortfall_pct"].iloc[0]), 1),
            "complete_years_all_months_pct_at_15": round(float(full15["shortfall_pct"].iloc[0]), 1),
        }

    # 7. Grid resolution (from the pipeline's pair table).
    if grid_pairs is not None and len(grid_pairs):
        tables["grid_pairs_top"] = grid_pairs.head(15)
        ident = grid_pairs[grid_pairs["share_equal"] >= 0.99]
        head["grid_identical_pairs"] = [f"{a} / {b}" for a, b in zip(ident["city_a"], ident["city_b"])]
        head["grid_same_cell_pairs"] = int(grid_pairs["same_grid_cell"].sum())
        bj = grid_pairs[((grid_pairs["city_a"] == "Beirut") & (grid_pairs["city_b"] == "Jounieh"))
                        | ((grid_pairs["city_a"] == "Jounieh") & (grid_pairs["city_b"] == "Beirut"))]
        if len(bj):
            r = bj.iloc[0]
            head["beirut_jounieh"] = {"share_equal": round(r["share_equal"], 4),
                                      "mean_abs_diff_mj": round(r["mean_abs_diff_mj"], 3),
                                      "same_grid_cell": bool(r["same_grid_cell"]),
                                      "overlap_days": int(r["overlap_days"])}
    return tables, head


def export_all(db: Path = config.WAREHOUSE_PATH, out: Path = config.RESULTS_DIR) -> dict:
    df = load(db)
    con = duckdb.connect(str(db), read_only=True)
    try:
        grid_pairs = con.execute("SELECT * FROM audit.grid_pairs").df()
    finally:
        con.close()
    tables, head = compute(df, grid_pairs)
    out.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(out / f"{name}.csv", index=False, float_format="%.4f")
    (out / "findings.json").write_text(json.dumps(head, indent=2, default=str), encoding="utf-8")
    log.info("findings exported: %s", ", ".join(tables))
    return head


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(export_all(), indent=2, default=str))
