"""Build the warehouse from one complete raw snapshot (no network needed).

Steps: verify raw files -> stage both sources -> select cities -> quarantine
bad city-days -> join to cities (many-to-one, checked) -> build the star
schema in a new file -> run the data tests -> publish -> export evidence.
"""
from __future__ import annotations

import json
import logging
from datetime import date

import pandas as pd

from src import config
from src.analysis import findings
from src.analysis.grid_check import pair_table
from src.extract.snapshot import Snapshot
from src.load import warehouse
from src.quality import checks, rules
from src.transform import geonames as stg_geonames
from src.transform import profile, solar
from src.transform import weather as stg_weather
from src.transform.select_cities import close_pairs, select_cities, shared_names

log = logging.getLogger(__name__)
SEASONS = {12: "DJF winter", 1: "DJF winter", 2: "DJF winter", 3: "MAM spring", 4: "MAM spring",
           5: "MAM spring", 6: "JJA summer", 7: "JJA summer", 8: "JJA summer",
           9: "SON autumn", 10: "SON autumn", 11: "SON autumn"}


class JoinError(RuntimeError):
    pass


# ------------------------------------------------------------------ dimensions
def build_dim_date(start: str | None = None, end: str | None = None) -> pd.DataFrame:
    start, end = start or config.START_DATE, end or config.END_DATE
    days = pd.date_range(start, end, freq="D")
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    df = pd.DataFrame({"date": days.date})
    df["date_key"] = days.strftime("%Y%m%d").astype(int)
    df["year"], df["quarter"], df["month"] = days.year, days.quarter, days.month
    df["month_name"], df["day"], df["day_of_year"] = days.strftime("%b"), days.day, days.dayofyear
    df["season"] = df["month"].map(SEASONS)
    df["is_complete_year"] = [(pd.Timestamp(y, 1, 1) >= first) and (pd.Timestamp(y, 12, 31) <= last)
                              for y in days.year]
    month_start = days.to_period("M").start_time
    month_end = days.to_period("M").end_time.normalize()
    df["is_complete_month"] = (month_start >= first) & (month_end <= last)
    return df


def build_dim_city(selected: pd.DataFrame, grid: pd.DataFrame) -> pd.DataFrame:
    dim = selected.merge(grid[["geonameid", "grid_latitude", "grid_longitude", "grid_elevation_m"]],
                         on="geonameid", how="left", validate="one_to_one")
    return pd.DataFrame({
        "city_key": dim["geonameid"].astype(int), "name": dim["name"], "asciiname": dim["asciiname"],
        "feature_code": dim["feature_code"], "admin1_code": dim["admin1_code"],
        "population": dim["population"].astype("int64"), "population_rank": dim["selection_rank"].astype(int),
        "latitude": dim["latitude"], "longitude": dim["longitude"],
        "geonames_modified": dim["modification_date"],
        "grid_latitude": dim["grid_latitude"], "grid_longitude": dim["grid_longitude"],
        "grid_elevation_m": dim["grid_elevation_m"],
    })


# ------------------------------------------------------------------ fact
def join_to_cities(valid: pd.DataFrame, dim_city: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Many city-days to one city. Raise if a row is unmatched or rows multiply."""
    before = len(valid)
    joined = valid.merge(dim_city[["city_key"]], left_on="geonameid", right_on="city_key",
                         how="left", validate="many_to_one", indicator=True)
    unmatched = int((joined["_merge"] == "left_only").sum())
    counts = {"rows_before_join": before, "rows_after_join": len(joined), "unmatched_rows": unmatched}
    if unmatched or len(joined) != before:
        raise JoinError(f"join cardinality broken: {counts}")
    return joined.drop(columns="_merge"), counts


def build_fact(joined: pd.DataFrame) -> pd.DataFrame:
    irr = solar.irradiation_kwh_m2(joined["radiation_mj_m2"])
    return pd.DataFrame({
        "city_key": joined["city_key"].astype(int),
        "date_key": pd.to_datetime(joined["date"]).dt.strftime("%Y%m%d").astype(int),
        "radiation_mj_m2": joined["radiation_mj_m2"],
        "irradiation_kwh_m2": irr,
        "peak_sun_hours": solar.peak_sun_hours(irr),
        "est_output_kwh": solar.daily_output_kwh(joined["radiation_mj_m2"]),
        "sunshine_s": joined["sunshine_s"], "daylight_s": joined["daylight_s"],
        "tmax_c": joined["tmax_c"], "precip_mm": joined["precip_mm"],
    })


def assumptions(snap: Snapshot, geo_sha: str) -> pd.DataFrame:
    rows = [
        ("capacity_kwp", config.CAPACITY_KWP, "kWp", "fixed model input", "installed peak power"),
        ("performance_ratio", config.PERFORMANCE_RATIO, "-", "fixed model input", "system losses"),
        ("reference_irradiance", config.REFERENCE_IRRADIANCE_KW_M2, "kW/m2", "fixed model input",
         "standard test condition"),
        ("mj_per_kwh", config.MJ_PER_KWH, "MJ/kWh", "unit constant", "1 kWh = 3.6 MJ"),
        ("irradiance_surface", "horizontal", None, "fixed model input",
         "flat surface; a tilted panel is expected to collect more, so estimates are conservative"),
        ("default_demand", config.DEFAULT_DEMAND_KWH, "kWh/day", "scenario default (not data)",
         "the dashboard user can change it; never stored in the fact table"),
        ("analysis_start", config.START_DATE, "date", "lineage", None),
        ("analysis_end", config.END_DATE, "date", "lineage", "frozen; source lag about 5 days"),
        ("timezone", config.TIMEZONE, None, "lineage", "daily values in Lebanese local days"),
        ("snapshot_id", snap.snapshot_id, None, "lineage", "raw snapshot the warehouse was built from"),
        ("geonames_sha256", geo_sha, None, "lineage", config.GEONAMES_URL),
        ("weather_source", config.OPENMETEO_URL, None, "lineage", "Open-Meteo, CC BY 4.0"),
    ]
    return pd.DataFrame(rows, columns=["name", "value", "unit", "kind", "note"]).astype({"value": str})


# ------------------------------------------------------------------ build
def build(snap: Snapshot, run_id: str) -> dict:
    problems = snap.verify_hashes()
    if problems:
        raise RuntimeError("raw snapshot changed since extraction: " + "; ".join(problems))
    log.info("building from snapshot %s", snap.snapshot_id)

    # Source 2: GeoNames
    geo_entry = snap.accepted_files("geonames")[0]
    geo_raw = stg_geonames.read_raw(snap.path_of(geo_entry))
    stg_geo, geo_counts = stg_geonames.stage(geo_raw)
    selected, audit = select_cities(stg_geo)
    if [int(x) for x in selected["geonameid"]] != snap.manifest["selected_geonameids"]:
        raise RuntimeError("city selection differs from the one used at extraction")

    # Source 1: Open-Meteo
    stg_w, grid, w_counts = stg_weather.stage(snap)
    valid, quarantine, row_warnings = rules.split(stg_w, run_id)

    # Join and star schema
    dim_city = build_dim_city(selected, grid)
    joined, join_counts = join_to_cities(valid, dim_city)
    fact = build_fact(joined)
    dim_date = build_dim_date()
    grid_pairs = pair_table(valid, grid)

    tmp = warehouse.building_path(config.WAREHOUSE_PATH)
    con = warehouse.create(tmp)
    try:
        warehouse.insert(con, "dim_city", dim_city)
        warehouse.insert(con, "dim_date", dim_date)
        warehouse.insert(con, "fact_solar_day", fact)
        warehouse.insert(con, "model_assumptions", assumptions(snap, geo_entry["sha256"]))
        if len(quarantine):
            warehouse.insert(con, "quarantine", quarantine)
        warehouse.write_frame(con, "staging.stg_geonames", stg_geo)
        warehouse.write_frame(con, "staging.stg_openmeteo", stg_w)
        warehouse.write_frame(con, "audit.city_selection", audit)
        warehouse.write_frame(con, "audit.grid_pairs", grid_pairs)

        expected_days = len(dim_date)
        share = len(quarantine) / max(len(stg_w), 1)
        results = checks.run_checks(con, expected_days, share, grid_pairs)
        results.insert(0, checks.CheckResult(
            "join_many_to_one_no_loss", "stop",
            join_counts["unmatched_rows"] == 0 and join_counts["rows_after_join"] == join_counts["rows_before_join"],
            f"{join_counts['rows_before_join']} rows before, {join_counts['rows_after_join']} after, "
            f"{join_counts['unmatched_rows']} unmatched"))
        warehouse.write_frame(con, "audit.dq_checks", pd.DataFrame([c.__dict__ for c in results]))
        checks.enforce(results)   # raises before publish if a stopping check failed
        recon = reconciliation(geo_counts, audit, w_counts, len(quarantine), join_counts, len(fact))
        warehouse.write_frame(con, "audit.reconciliation", recon)
    except Exception:
        con.close()
        raise
    warehouse.publish(con, tmp, config.WAREHOUSE_PATH)
    log.info("warehouse published: %d fact rows, %d cities, %d days, %d quarantined",
             len(fact), len(dim_city), len(dim_date), len(quarantine))

    export(snap, stg_geo, stg_w, geo_counts, w_counts, audit, selected, recon, results, quarantine,
           grid_pairs, row_warnings, join_counts)
    findings.export_all(config.WAREHOUSE_PATH, config.RESULTS_DIR)
    warn_failed = [c.name for c in results if c.severity == "warn" and not c.passed]
    return {"weather_rows_extracted": w_counts["rows_in_responses"], "fact_rows_loaded": len(fact),
            "rows_quarantined": len(quarantine),
            "warnings": "; ".join(warn_failed + [f"{k}: {v}" for k, v in row_warnings.items() if v])}


def reconciliation(geo_counts, audit, w_counts, n_quarantined, join_counts, n_fact) -> pd.DataFrame:
    """Source-specific counts. The two sources have different grains, so they are
    reported separately and never added together."""
    reasons = audit["exclusion_reason"].fillna("selected").value_counts()
    rows = [
        ("geonames (grain: place)", "records in LB.txt", geo_counts["rows_in_file"]),
        ("geonames (grain: place)", "rows without a valid id (dropped)", geo_counts["rows_without_valid_id"]),
        ("geonames (grain: place)", "duplicate ids (dropped, first kept)", geo_counts["duplicate_ids_removed"]),
        ("geonames (grain: place)", "rows staged", geo_counts["rows_staged"]),
        ("geonames (grain: place)", "not feature class P (out of scope)",
         geo_counts["rows_staged"] - len(audit)),
        ("geonames (grain: place)", "feature class P", len(audit)),
    ]
    rows += [("geonames (grain: place)", f"  P: {reason}", int(n)) for reason, n in reasons.items()]
    rows += [
        ("openmeteo (grain: city-day)", "city-days in responses", w_counts["rows_in_responses"]),
        ("openmeteo (grain: city-day)", "duplicate city-days (dropped, first kept)",
         w_counts["duplicate_city_days_removed"]),
        ("openmeteo (grain: city-day)", "city-days staged", w_counts["rows_staged"]),
        ("openmeteo (grain: city-day)", "quarantined (invalid, with reasons)", n_quarantined),
        ("openmeteo (grain: city-day)", "rows before join", join_counts["rows_before_join"]),
        ("openmeteo (grain: city-day)", "rows after join", join_counts["rows_after_join"]),
        ("openmeteo (grain: city-day)", "unmatched in join", join_counts["unmatched_rows"]),
        ("openmeteo (grain: city-day)", "loaded into fact_solar_day", n_fact),
    ]
    return pd.DataFrame(rows, columns=["source", "step", "rows"])


def export(snap, stg_geo, stg_w, geo_counts, w_counts, audit, selected, recon, results, quarantine,
           grid_pairs, row_warnings, join_counts) -> None:
    out = config.RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    pd.concat([profile.column_profile(stg_geo.drop(columns=["alternatenames"]), "geonames"),
               profile.column_profile(stg_w.drop(columns=["raw_path"]), "openmeteo")]
              ).to_csv(out / "profile_columns.csv", index=False)
    summary = {"snapshot_id": snap.snapshot_id, "geonames": {**geo_counts, **profile.geonames_summary(stg_geo)},
               "openmeteo": {**w_counts, **profile.weather_summary(stg_w)},
               "row_warnings": row_warnings, "join": join_counts,
               "extraction": [{k: f.get(k) for k in ("source", "raw_path", "retrieved_at_utc", "attempts",
                                                     "bytes", "sha256", "record_count")}
                              for f in snap.manifest["files"] if f["status"] == "ok"]}
    (out / "profile_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    audit.to_csv(out / "city_selection_audit.csv", index=False)
    audit[audit["selection_rank"].notna() | (audit["feature_code"] == "PPLX") & audit["population"].notna()
          ].to_csv(out / "city_selection_with_population.csv", index=False)
    close_pairs(selected).to_csv(out / "selected_city_close_pairs.csv", index=False)
    shared_names(selected, stg_geo).to_csv(out / "selected_city_shared_names.csv", index=False)
    recon.to_csv(out / "reconciliation.csv", index=False)
    pd.DataFrame([c.__dict__ for c in results]).to_csv(out / "dq_checks.csv", index=False)
    quarantine.to_csv(out / "quarantine.csv", index=False)
    grid_pairs.to_csv(out / "grid_pairs.csv", index=False)
    log.info("evidence exported to %s", out)
