"""Profiling: what each source looks like before we trust it."""
from __future__ import annotations

import pandas as pd


def column_profile(df: pd.DataFrame, source: str) -> pd.DataFrame:
    rows = []
    for col in df.columns:
        s = df[col]
        numeric = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        non_null = s.dropna()
        rows.append({
            "source": source, "column": col, "dtype": str(s.dtype), "rows": len(s),
            "missing": int(s.isna().sum()), "missing_pct": round(100 * s.isna().mean(), 2),
            "distinct": int(s.nunique(dropna=True)),
            "min": non_null.min() if (numeric or col == "date") and len(non_null) else None,
            "max": non_null.max() if (numeric or col == "date") and len(non_null) else None,
        })
    return pd.DataFrame(rows)


def geonames_summary(staged: pd.DataFrame) -> dict:
    p = staged[staged["feature_class"].fillna("") == "P"]
    with_pop = p[p["population"].notna()]
    pplx = p["feature_code"].fillna("") == "PPLX"
    return {
        "rows_staged": len(staged),
        "feature_class_P": len(p),
        "feature_class_P_with_population": len(with_pop),
        "feature_class_P_excluding_PPLX": int((~pplx).sum()),
        "feature_class_P_excluding_PPLX_with_population": int((~pplx & p["population"].notna()).sum()),
        "PPLX_with_population": with_pop.loc[with_pop["feature_code"] == "PPLX", "asciiname"].tolist(),
        "P_feature_codes": p["feature_code"].value_counts().to_dict(),
        "population_modification_years": pd.Series(
            [d.year for d in with_pop["modification_date"].dropna()]).value_counts().sort_index().to_dict(),
    }


def weather_summary(staged: pd.DataFrame) -> dict:
    return {
        "rows_staged": len(staged),
        "cities": int(staged["geonameid"].nunique()),
        "first_date": str(staged["date"].min()),
        "last_date": str(staged["date"].max()),
        "duplicate_city_days": int(staged.duplicated(["geonameid", "date"]).sum()),
        "missing_by_measure": staged.drop(columns=["geonameid", "date", "raw_path"]).isna().sum().to_dict(),
    }
