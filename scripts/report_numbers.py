"""Turn docs/results/ into LaTeX macros and tables for the report and the slides.

Every number in the report comes from here, so it always matches the last run.
Run:  python scripts/report_numbers.py     -> docs/report/generated/*.tex
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402

RES = config.RESULTS_DIR
OUT = Path(__import__("os").getenv("SOL_REPORT_GEN", ROOT / "docs" / "report" / "generated"))


def tex(s) -> str:
    return (str(s).replace("\\", r"\textbackslash{}").replace("&", r"\&").replace("%", r"\%")
            .replace("_", r"\_").replace("#", r"\#").replace("'", "'"))


def n(x, d=0) -> str:
    return f"{x:,.{d}f}".replace(",", "{,}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    prof = json.loads((RES / "profile_summary.json").read_text(encoding="utf-8"))
    head = json.loads((RES / "findings.json").read_text(encoding="utf-8"))
    idem = json.loads((RES / "idempotency.json").read_text(encoding="utf-8")) if (RES / "idempotency.json").exists() else None
    recon = pd.read_csv(RES / "reconciliation.csv")
    checks = pd.read_csv(RES / "dq_checks.csv")
    ranking = pd.read_csv(RES / "city_ranking.csv")
    months = pd.read_csv(RES / "monthly_profile.csv")
    scen = pd.read_csv(RES / "shortfall_scenarios.csv")
    per_city = pd.read_csv(RES / "shortfall_city_scenarios.csv")
    grid = pd.read_csv(RES / "grid_pairs.csv")
    close = pd.read_csv(RES / "selected_city_close_pairs.csv")
    yearly = pd.read_csv(RES / "yearly_mean.csv")
    season = pd.read_csv(RES / "shortfall_season.csv")
    g, w = prof["geonames"], prof["openmeteo"]
    con = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    cities = con.execute("""SELECT population_rank, asciiname, feature_code, population, geonames_modified,
                                   latitude, longitude, grid_latitude, grid_longitude FROM dim_city
                            ORDER BY population_rank""").df()
    nq = con.execute("SELECT count(*) FROM quarantine").fetchone()[0]
    qreasons = con.execute("SELECT reasons, count(*) n FROM quarantine GROUP BY 1 ORDER BY 2 DESC").df()
    con.close()
    om_files = [f for f in prof["extraction"] if f["source"] == "openmeteo"]
    geo_file = [f for f in prof["extraction"] if f["source"] == "geonames"][0]
    m = {
        "snapshotId": prof["snapshot_id"],
        "geoRecords": n(g["rows_in_file"]), "geoStaged": n(g["rows_staged"]),
        "geoP": n(g["feature_class_P"]), "geoPpop": n(g["feature_class_P_with_population"]),
        "geoPnoPPLX": n(g["feature_class_P_excluding_PPLX"]),
        "geoPnoPPLXpop": n(g["feature_class_P_excluding_PPLX_with_population"]),
        "geoPPLXpop": tex(", ".join(g["PPLX_with_population"])) or "none",
        "geoZeroPop": n(g["population_zero_to_missing"]), "geoDupIds": n(g["duplicate_ids_removed"]),
        "geoBytes": n(geo_file["bytes"]), "geoSha": geo_file["sha256"][:16],
        "geoRetrieved": geo_file["retrieved_at_utc"][:16].replace("T", " "),
        "omFiles": n(len(om_files)), "omRetrieved": om_files[0]["retrieved_at_utc"][:16].replace("T", " "),
        "omMaxAttempts": n(max(f["attempts"] for f in om_files)),
        "omBytes": n(sum(f["bytes"] for f in om_files)),
        "wRows": n(w["rows_in_responses"]), "wStaged": n(w["rows_staged"]), "wDup": n(w["duplicate_city_days_removed"]),
        "wFirst": w["first_date"], "wLast": w["last_date"],
        "wMissingRad": n(w["missing_by_measure"]["radiation_mj_m2"]),
        "nQuar": n(nq), "nFact": n(prof["join"]["rows_after_join"]),
        "joinBefore": n(prof["join"]["rows_before_join"]), "joinAfter": n(prof["join"]["rows_after_join"]),
        "joinUnmatched": n(prof["join"]["unmatched_rows"]),
        "nChecks": n(len(checks)), "nStop": n((checks["severity"] == "stop").sum()),
        "nChecksPassed": n(checks["passed"].sum()),
        "rankPeriod": tex(head["ranking_period"]),
        "topCity": tex(head["highest_city"]["city"]), "topKwh": f"{head['highest_city']['mean_kwh']:.2f}",
        "lowCity": tex(head["lowest_city"]["city"]), "lowKwh": f"{head['lowest_city']['mean_kwh']:.2f}",
        "citySpread": f"{head['city_spread_kwh']:.2f}", "citySpreadPct": f"{head['city_spread_pct_of_lowest']:.1f}",
        "bestMonth": head["best_month"]["month"], "bestMonthKwh": f"{head['best_month']['mean_kwh']:.1f}",
        "worstMonth": head["worst_month"]["month"], "worstMonthKwh": f"{head['worst_month']['mean_kwh']:.1f}",
        "seasonSpread": f"{head['seasonal_spread_kwh']:.1f}", "seasonRatio": f"{head['seasonal_vs_geographic_ratio']:.0f}",
        "fewCity": tex(head["default_demand_fewest"]["city"]), "fewDays": f"{head['default_demand_fewest']['days_per_year']:.0f}",
        "mostCity": tex(head["default_demand_most"]["city"]), "mostDays": f"{head['default_demand_most']['days_per_year']:.0f}",
        "gridIdentical": n(len(head.get("grid_identical_pairs", []))),
        "gridSameCell": n(head.get("grid_same_cell_pairs", 0)),
        "gridPairs": n(len(grid)),
    }
    words = {10: "Ten", 15: "Fifteen", 20: "Twenty"}     # LaTeX macro names cannot hold digits
    for r in scen.to_dict("records"):
        w_ = words[int(r["demand_kwh"])]
        m[f"scen{w_}"] = f"{r['mean_days_per_year_all_cities']:.0f}"
        m[f"scen{w_}Min"] = f"{r['fewest_city_days']:.0f}"
        m[f"scen{w_}Max"] = f"{r['most_city_days']:.0f}"
    if "partial_period" in head:
        p = head["partial_period"]
        m["partialPct"] = f"{p['shortfall_pct_at_15']:.1f}"
        m["partialSameMonthsPct"] = f"{p['complete_years_same_months_pct_at_15']:.1f}"
        m["fullPct"] = f"{p['complete_years_all_months_pct_at_15']:.1f}"
    bj = head.get("beirut_jounieh")
    if bj:
        m["bjShare"] = f"{100 * bj['share_equal']:.1f}"
        m["bjDiff"] = f"{bj['mean_abs_diff_mj']:.2f}"
        m["bjSameCell"] = "the same grid cell" if bj["same_grid_cell"] else "different grid cells"
    full_years = yearly[yearly["is_complete_year"]]
    m["bestYear"] = str(int(full_years.loc[full_years["mean_output_kwh"].idxmax(), "year"]))
    m["bestYearKwh"] = f"{full_years['mean_output_kwh'].max():.2f}"
    m["worstYear"] = str(int(full_years.loc[full_years["mean_output_kwh"].idxmin(), "year"]))
    m["worstYearKwh"] = f"{full_years['mean_output_kwh'].min():.2f}"
    s = season.set_index("season")["shortfall_pct"]
    m["winterPct"], m["summerPct"] = f"{s.get('DJF winter', float('nan')):.0f}", f"{s.get('JJA summer', float('nan')):.0f}"
    m["autumnPct"], m["springPct"] = f"{s.get('SON autumn', float('nan')):.0f}", f"{s.get('MAM spring', float('nan')):.0f}"
    dby = {int(k): v for k, v in head["days_by_year_at_15"].items()}
    m["dbyMaxYear"], m["dbyMax"] = str(max(dby, key=dby.get)), f"{max(dby.values()):.0f}"
    m["dbyMinYear"], m["dbyMin"] = str(min(dby, key=dby.get)), f"{min(dby.values()):.0f}"
    m["cityYearMin"], m["cityYearMax"] = map(str, head["city_year_range_at_15"])
    if idem:
        m["idemSame"] = "identical" if idem["identical"] else "DIFFERENT"
        m["idemFactSha"] = idem["run_1"]["tables"]["fact_solar_day"]["sha256"][:16]
        m["idemCitySha"] = idem["run_1"]["tables"]["dim_city"]["sha256"][:16]
        m["idemDateSha"] = idem["run_1"]["tables"]["dim_date"]["sha256"][:16]
        m["idemSum"] = n(idem["run_1"]["aggregates"]["sum_output_kwh"], 1)
    (OUT / "numbers.tex").write_text("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in m.items()),
                                     encoding="utf-8")

    # ---- tables
    rows = []
    for r in cities.to_dict("records"):
        rows.append(f"{r['population_rank']} & {tex(r['asciiname'])} & {r['feature_code']} & {n(r['population'])} & "
                    f"{str(r['geonames_modified'])[:7]} \\\\")
    (OUT / "cities_a.tex").write_text("\n".join(rows[:10]), encoding="utf-8")
    (OUT / "cities_b.tex").write_text("\n".join(rows[10:]), encoding="utf-8")
    (OUT / "cities.tex").write_text("\n".join(rows), encoding="utf-8")

    rows = []
    for src, grp in recon.groupby("source", sort=False):
        rows.append(f"\\multicolumn{{2}}{{@{{}}l}}{{\\textbf{{{tex(src)}}}}}\\\\")
        for r in grp.to_dict("records"):
            step = tex(r["step"]).replace("  P: ", r"\quad P: ")
            rows.append(f"{step} & {n(r['rows'])} \\\\")
    (OUT / "reconciliation.tex").write_text("\n".join(rows), encoding="utf-8")

    rows = []
    for r in checks.to_dict("records"):
        mark = (r"\textcolor{deepteal}{pass}" if r["passed"] else
                r"\textcolor{sun!80!black}{\textbf{warning}}" if r["severity"] == "warn" else r"\textbf{fail}")
        rows.append(f"\\texttt{{{tex(r['name'])}}} & {r['severity']} & {mark} & {tex(str(r['detail'])[:95])} \\\\")
    (OUT / "checks.tex").write_text("\n".join(rows), encoding="utf-8")

    top = grid.head(6)
    rows = [f"{tex(r['city_a'])} / {tex(r['city_b'])} & {n(r['overlap_days'])} & {100 * r['share_equal']:.1f} & "
            f"{r['mean_abs_diff_mj']:.3f} & {r['correlation']:.4f} & {'yes' if r['same_grid_cell'] else 'no'} \\\\"
            for r in top.to_dict("records")]
    (OUT / "grid.tex").write_text("\n".join(rows), encoding="utf-8")

    rk = ranking.copy()
    rows = [f"{i + 1} & {tex(r['city'])} & {r['mean_output_kwh']:.2f} & {r['gap_to_top_pct']:.1f} \\\\"
            for i, r in enumerate(rk.to_dict("records"))]
    (OUT / "ranking.tex").write_text("\n".join(rows), encoding="utf-8")

    rows = [f"{r['month_name']} & {r['mean_output_kwh']:.1f} \\\\" for r in months.to_dict("records")]
    (OUT / "months.tex").write_text("\n".join(rows), encoding="utf-8")

    rows = [f"{int(r['demand_kwh'])} & {r['mean_days_per_year_all_cities']:.0f} & {r['fewest_city_days']:.0f} & "
            f"{r['most_city_days']:.0f} \\\\" for r in scen.to_dict("records")]
    (OUT / "scenarios.tex").write_text("\n".join(rows), encoding="utf-8")

    rows = [f"{tex(r['reasons'])} & {n(r['n'])} \\\\" for r in qreasons.to_dict("records")] or [r"\multicolumn{2}{l}{none: 0 rows quarantined} \\"]
    (OUT / "quarantine.tex").write_text("\n".join(rows), encoding="utf-8")

    text = ", ".join(f"{tex(r['city_a'])} and {tex(r['city_b'])} ({r['distance_km']:.1f}\\,km)"
                     for r in close.to_dict("records")) or "none"
    (OUT / "close.tex").write_text(text, encoding="utf-8")
    print(f"wrote {len(m)} macros and 9 tables to {OUT}")


if __name__ == "__main__":
    main()
