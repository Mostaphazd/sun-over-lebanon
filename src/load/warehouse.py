"""Load the star schema into DuckDB, all or nothing.

Grain of the fact table: one selected city on one day.
  fact_solar_day (city_key, date_key) -> dim_city (city_key), dim_date (date_key)
city_key is the GeoNames id and date_key is the date as yyyymmdd, so the keys
are the same on every run. The household demand is NOT stored anywhere.

Loading is a full reload into a new file next to the warehouse. The data tests
run on that new file; only if they pass is it moved over the old warehouse in
one step (os.replace). A failed run therefore leaves the previous warehouse
untouched, and two runs on the same snapshot give identical tables.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
from pathlib import Path

import duckdb
import pandas as pd

log = logging.getLogger(__name__)

DDL = """
CREATE SCHEMA staging;
CREATE SCHEMA audit;

CREATE TABLE dim_city (
    city_key          INTEGER PRIMARY KEY,      -- GeoNames id
    name              VARCHAR,
    asciiname         VARCHAR NOT NULL,
    feature_code      VARCHAR NOT NULL,
    admin1_code       VARCHAR,
    population        BIGINT  NOT NULL,         -- as recorded in the GeoNames snapshot
    population_rank   INTEGER NOT NULL UNIQUE,  -- 1 = largest
    latitude          DOUBLE  NOT NULL,
    longitude         DOUBLE  NOT NULL,
    geonames_modified DATE,
    grid_latitude     DOUBLE,                   -- weather grid cell used by Open-Meteo
    grid_longitude    DOUBLE,
    grid_elevation_m  DOUBLE
);

CREATE TABLE dim_date (
    date_key          INTEGER PRIMARY KEY,      -- yyyymmdd
    date              DATE NOT NULL UNIQUE,
    year              SMALLINT NOT NULL,
    quarter           TINYINT NOT NULL,
    month             TINYINT NOT NULL,
    month_name        VARCHAR NOT NULL,
    day               TINYINT NOT NULL,
    day_of_year       SMALLINT NOT NULL,
    season            VARCHAR NOT NULL,         -- DJF winter, MAM spring, JJA summer, SON autumn
    is_complete_year  BOOLEAN NOT NULL,         -- the whole year lies inside the interval
    is_complete_month BOOLEAN NOT NULL
);

CREATE TABLE fact_solar_day (
    city_key           INTEGER NOT NULL REFERENCES dim_city (city_key),
    date_key           INTEGER NOT NULL REFERENCES dim_date (date_key),
    radiation_mj_m2    DOUBLE  NOT NULL,        -- horizontal surface, daily sum
    irradiation_kwh_m2 DOUBLE  NOT NULL,
    peak_sun_hours     DOUBLE  NOT NULL,
    est_output_kwh     DOUBLE  NOT NULL,        -- 5 kWp x 0.75, estimated
    sunshine_s         DOUBLE,
    daylight_s         DOUBLE,
    tmax_c             DOUBLE,
    precip_mm          DOUBLE,
    PRIMARY KEY (city_key, date_key)
);

CREATE TABLE model_assumptions (
    name  VARCHAR PRIMARY KEY,
    value VARCHAR NOT NULL,
    unit  VARCHAR,
    kind  VARCHAR NOT NULL,                     -- fixed model input, scenario default, lineage
    note  VARCHAR
);

CREATE TABLE quarantine (
    run_id          VARCHAR NOT NULL,
    source          VARCHAR NOT NULL,
    record_key      VARCHAR NOT NULL,
    geonameid       INTEGER,
    date            DATE,
    reasons         VARCHAR NOT NULL,
    original_values VARCHAR,
    raw_path        VARCHAR
);

CREATE TABLE audit.dq_results (name VARCHAR, severity VARCHAR, passed BOOLEAN, detail VARCHAR);
"""

ANALYTICAL_TABLES = {   # table -> key used to order rows before hashing
    "dim_city": "city_key",
    "dim_date": "date_key",
    "fact_solar_day": "city_key, date_key",
    "model_assumptions": "name",
}


def building_path(final: Path) -> Path:
    return final.with_name(final.stem + ".building" + final.suffix)


def create(path: Path) -> duckdb.DuckDBPyConnection:
    for p in (path, path.with_name(path.name + ".wal")):
        if p.exists():
            p.unlink()      # a leftover from a failed run
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute(DDL)
    return con


def insert(con, table: str, df: pd.DataFrame) -> None:
    """Insert a DataFrame by column name (the DDL fixes the types)."""
    cols = ", ".join(df.columns)
    con.register("_df", df)
    con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM _df")
    con.unregister("_df")


def write_frame(con, table: str, df: pd.DataFrame) -> None:
    """Staging and audit tables: created from the DataFrame as it is."""
    con.register("_df", df)
    con.execute(f"CREATE TABLE {table} AS SELECT * FROM _df")
    con.unregister("_df")


def publish(con, tmp: Path, final: Path, attempts: int = 5) -> None:
    """Close the new database and move it over the old one in a single step."""
    con.execute("CHECKPOINT")
    con.close()
    for i in range(attempts):
        try:
            os.replace(tmp, final)
            return
        except PermissionError:   # Windows: the dashboard may hold the old file for a moment
            if i == attempts - 1:
                raise PermissionError(f"cannot replace {final}: close the dashboard and run again")
            time.sleep(1)


def fingerprint(path: Path) -> dict:
    """Row count and SHA-256 of the full sorted content of each analytical table."""
    con = duckdb.connect(str(path), read_only=True)
    try:
        result = {}
        for table, order in ANALYTICAL_TABLES.items():
            df = con.execute(f"SELECT * FROM {table} ORDER BY {order}").df()
            digest = hashlib.sha256(df.to_csv(index=False, float_format="%.10g").encode()).hexdigest()
            result[table] = {"rows": len(df), "sha256": digest}
        return result
    finally:
        con.close()
