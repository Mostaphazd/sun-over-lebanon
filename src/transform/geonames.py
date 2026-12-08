"""Staging for source 2: the GeoNames dump for Lebanon (LB.zip).

The file is UTF-8, tab-separated, has no header row and no quoting. Column
names come from the GeoNames readme. Every value is read as text first, then
cast explicitly, so nothing is guessed by pandas.
"""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import pandas as pd

COLUMNS = [
    "geonameid", "name", "asciiname", "alternatenames", "latitude", "longitude",
    "feature_class", "feature_code", "country_code", "cc2", "admin1_code",
    "admin2_code", "admin3_code", "admin4_code", "population", "elevation",
    "dem", "timezone", "modification_date",
]
TEXT_COLUMNS = ["name", "asciiname", "alternatenames", "feature_class", "feature_code",
                "country_code", "cc2", "admin1_code", "admin2_code", "admin3_code",
                "admin4_code", "timezone"]


def read_raw(zip_path: Path) -> pd.DataFrame:
    """Read LB.txt from the zip exactly as text (no casting, no cleaning)."""
    with zipfile.ZipFile(zip_path) as archive:
        with archive.open("LB.txt") as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8", newline="")
            return pd.read_csv(text, sep="\t", header=None, names=COLUMNS, dtype=str,
                               keep_default_na=False, quoting=csv.QUOTE_NONE)


def stage(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Cast types, turn placeholders into missing values, drop duplicate ids.

    Placeholders: empty strings -> missing; population 0 -> missing (GeoNames
    writes 0 when no population is recorded); dem -9999 -> missing (no data).
    Returns the staging table and counts for the reconciliation.
    """
    df = raw.copy()
    for col in TEXT_COLUMNS:
        df[col] = df[col].str.strip().replace("", pd.NA)
    df["geonameid"] = pd.to_numeric(df["geonameid"], errors="coerce").astype("Int64")
    df["latitude"] = pd.to_numeric(df["latitude"].replace("", pd.NA), errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"].replace("", pd.NA), errors="coerce")
    for col in ("population", "elevation", "dem"):
        df[col] = pd.to_numeric(df[col].replace("", pd.NA), errors="coerce").astype("Int64")
    population_zero = int((df["population"] == 0).sum())
    df["population"] = df["population"].mask(df["population"] == 0)   # 0 = not recorded
    df["dem"] = df["dem"].mask(df["dem"] == -9999)
    df["modification_date"] = pd.to_datetime(df["modification_date"], format="%Y-%m-%d",
                                              errors="coerce").dt.date

    bad_id = df["geonameid"].isna()
    duplicated = df["geonameid"].duplicated(keep="first") & ~bad_id   # keep first in file order
    counts = {
        "rows_in_file": len(raw),
        "rows_without_valid_id": int(bad_id.sum()),
        "duplicate_ids_removed": int(duplicated.sum()),
        "population_zero_to_missing": population_zero,
    }
    staged = df[~bad_id & ~duplicated].reset_index(drop=True)
    counts["rows_staged"] = len(staged)
    return staged, counts
