"""Data access and figures for the dashboard, kept apart from Dash so they can be tested.

Every function reads the warehouse read-only and closes the connection, so a
pipeline run can replace the warehouse file while the dashboard is open.
Demand-dependent numbers come from src.analysis.scenario, the same code the
report uses.
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd
import plotly.graph_objects as go

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402
from src.analysis.scenario import summarize  # noqa: E402

# Colours (reference palette, light mode): one sequential blue ramp, gray text.
BLUE = "#257de0"
BLUE_LIGHT = "#cce3fd"
SEQ = ["#f4f8fd", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
TEXT, TEXT_2, GRID, DEMAND = "#191919", "#666666", "#e9e9e9", "#ec4647"
FONT = dict(family="Inter, Segoe UI, Arial, sans-serif", size=13, color=TEXT)


def query(sql: str, params: list | None = None, db: Path | None = None) -> pd.DataFrame:
    con = duckdb.connect(str(db or config.WAREHOUSE_PATH), read_only=True)
    try:
        return con.execute(sql, params or []).df()
    finally:
        con.close()


def cities(db=None) -> pd.DataFrame:
    return query("SELECT city_key, asciiname, population, population_rank FROM dim_city "
                 "ORDER BY population_rank", db=db)


def year_bounds(db=None) -> tuple[int, int]:
    r = query("SELECT min(year) lo, max(year) hi FROM dim_date", db=db).iloc[0]
    return int(r["lo"]), int(r["hi"])


def complete_years(db=None) -> set[int]:
    return set(query("SELECT DISTINCT year FROM dim_date WHERE is_complete_year", db=db)["year"])


def city_days(city_keys: list[int], y0: int, y1: int, db=None) -> pd.DataFrame:
    """Fact rows for the selection, with city and date attributes."""
    if not city_keys:
        return pd.DataFrame(columns=["city", "date", "year", "month", "month_name",
                                     "is_complete_year", "est_output_kwh"])
    marks = ",".join("?" * len(city_keys))
    return query(f"""
        SELECT c.asciiname AS city, c.population_rank, d.date, d.year, d.month, d.month_name,
               d.is_complete_year, f.est_output_kwh
        FROM fact_solar_day f JOIN dim_city c USING (city_key) JOIN dim_date d USING (date_key)
        WHERE f.city_key IN ({marks}) AND d.year BETWEEN ? AND ?
        ORDER BY c.population_rank, d.date""", [*city_keys, y0, y1], db=db)


def calendar_days(y0: int, y1: int, db=None) -> int:
    return int(query("SELECT count(*) n FROM dim_date WHERE year BETWEEN ? AND ?", [y0, y1], db=db)["n"][0])


def grid_notes(names: list[str], db=None) -> list[str]:
    pairs = query("SELECT city_a, city_b, share_equal, same_grid_cell FROM audit.grid_pairs "
                  "WHERE share_equal >= 0.99", db=db)
    keep = pairs[pairs["city_a"].isin(names) & pairs["city_b"].isin(names)]
    return [f"{a} and {b}" for a, b in zip(keep["city_a"], keep["city_b"])]


# ------------------------------------------------------------------ numbers
def kpis(df: pd.DataFrame, demand: float, n_calendar_days: int, n_cities: int,
         complete: set[int]) -> dict:
    """Headline numbers for the selection; partial years never count as a full year."""
    total = summarize(df, demand).iloc[0] if len(df) else None
    full = df[df["year"].isin(complete)]
    per_year = summarize(full, demand, by=["city", "year"]) if len(full) else pd.DataFrame()
    expected = n_calendar_days * n_cities
    return {
        "mean_output": None if total is None else float(total["mean_output_kwh"]),
        "shortfall_pct": None if total is None else float(total["shortfall_pct"]),
        "shortfall_days": None if total is None else int(total["shortfall_days"]),
        "valid_days": 0 if total is None else int(total["valid_days"]),
        "coverage_pct": None if not expected else 100.0 * (0 if total is None else total["valid_days"]) / expected,
        "days_per_complete_year": None if per_year.empty else float(per_year["shortfall_days"].mean()),
        "complete_years": sorted(set(full["year"])) if len(full) else [],
        "partial_years": sorted(set(df["year"]) - complete) if len(df) else [],
    }


# ------------------------------------------------------------------ figures
def _base(fig: go.Figure, height: int, title: str) -> go.Figure:
    fig.update_layout(template="none", height=height, font=FONT, paper_bgcolor="white",
                      plot_bgcolor="white", margin=dict(l=10, r=20, t=48, b=10),
                      title=dict(text=title, x=0, xanchor="left", font=dict(size=15)),
                      hoverlabel=dict(bgcolor="white", font=FONT), showlegend=False)
    fig.update_xaxes(gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=TEXT_2),
                     automargin=True, title_font=dict(color=TEXT_2, size=12))
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=TEXT_2),
                     automargin=True, title_font=dict(color=TEXT_2, size=12))
    return fig


def empty(title: str, message: str) -> go.Figure:
    fig = _base(go.Figure(), 320, title)
    fig.add_annotation(text=message, showarrow=False, font=dict(color=TEXT_2, size=14))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


def ranking_figure(df: pd.DataFrame, demand: float) -> go.Figure:
    title = "Mean estimated output per day, by city (kWh/day)"
    if df.empty:
        return empty(title, "Select at least one city")
    r = df.groupby("city", as_index=False)["est_output_kwh"].mean().sort_values("est_output_kwh")
    fig = go.Figure(go.Bar(x=r["est_output_kwh"], y=r["city"], orientation="h", marker_color=BLUE,
                           marker_line_width=0, texttemplate="%{x:.2f}", textposition="outside",
                           textfont=dict(color=TEXT_2, size=11),
                           hovertemplate="%{y}: %{x:.2f} kWh/day<extra></extra>"))
    fig.add_vline(x=demand, line=dict(color=DEMAND, dash="dash", width=2))
    fig.add_annotation(x=demand, y=1.0, yref="paper", text=f"demand {demand:g}", showarrow=False,
                       yanchor="bottom", font=dict(color=TEXT_2, size=11))
    # bars start at zero so lengths stay proportional to the values
    fig.update_xaxes(range=[0, max(r["est_output_kwh"].max(), demand) * 1.12], title="kWh/day")
    return _base(fig, max(320, 26 * len(r) + 90), title)


def monthly_figure(df: pd.DataFrame, demand: float) -> go.Figure:
    title = "Monthly mean of daily output, average of the selected cities (kWh/day)"
    if df.empty:
        return empty(title, "Select at least one city")
    m = df.assign(month_start=pd.to_datetime(df["date"]).dt.to_period("M").dt.to_timestamp())
    per_city = m.groupby(["month_start", "city"], as_index=False)["est_output_kwh"].mean()
    band = per_city.groupby("month_start")["est_output_kwh"].agg(["min", "max", "mean"]).reset_index()
    fig = go.Figure()
    if per_city["city"].nunique() > 1:
        fig.add_trace(go.Scatter(x=band["month_start"], y=band["max"], line=dict(width=0),
                                 hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=band["month_start"], y=band["min"], line=dict(width=0), fill="tonexty",
                                 fillcolor="rgba(37,125,224,0.15)", hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=band["month_start"], y=band["mean"], mode="lines",
                             line=dict(color=BLUE, width=2),
                             customdata=band[["min", "max"]],
                             hovertemplate="%{x|%b %Y}: %{y:.2f} kWh/day"
                                           "<br>city range %{customdata[0]:.2f} to %{customdata[1]:.2f}"
                                           "<extra></extra>"))
    fig.add_hline(y=demand, line=dict(color=DEMAND, dash="dash", width=2),
                  annotation_text=f"demand {demand:g} kWh/day", annotation_position="top left",
                  annotation_font=dict(color=TEXT_2, size=11))
    fig.update_yaxes(title="kWh/day", rangemode="tozero")
    fig.update_xaxes(hoverformat="%b %Y")
    return _base(fig, 340, title)


def shortfall_month_figure(df: pd.DataFrame, demand: float) -> go.Figure:
    title = f"Share of days below {demand:g} kWh/day, by city and calendar month (%)"
    if df.empty:
        return empty(title, "Select at least one city")
    s = summarize(df, demand, by=["population_rank", "city", "month"])
    order = s.sort_values("population_rank")["city"].unique().tolist()
    z = s.pivot(index="city", columns="month", values="shortfall_pct").reindex(order[::-1])
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    fig = go.Figure(go.Heatmap(z=z.values, x=[months[m - 1] for m in z.columns], y=z.index,
                               zmin=0, zmax=100, colorscale=[[i / (len(SEQ) - 1), c] for i, c in enumerate(SEQ)],
                               xgap=2, ygap=2, colorbar=dict(title="%", thickness=12),
                               hovertemplate="%{y}, %{x}: %{z:.1f}% of days below demand<extra></extra>"))
    return _base(fig, max(320, 24 * len(order) + 110), title)


def shortfall_year_figure(df: pd.DataFrame, demand: float, complete: set[int]) -> go.Figure:
    title = f"Days below {demand:g} kWh/day per year, by city (partial years shown as %)"
    if df.empty:
        return empty(title, "Select at least one city")
    s = summarize(df, demand, by=["population_rank", "city", "year"])
    order = s.sort_values("population_rank")["city"].unique().tolist()
    s["label"] = [f"{d}" if y in complete else f"{p:.0f}%" for d, p, y in
                  zip(s["shortfall_days"], s["shortfall_pct"], s["year"])]
    years = sorted(s["year"].unique())
    cols = [str(y) if y in complete else f"{y}*" for y in years]
    z = s.pivot(index="city", columns="year", values="shortfall_pct").reindex(order[::-1])[years]
    text = s.pivot(index="city", columns="year", values="label").reindex(order[::-1])[years]
    fig = go.Figure(go.Heatmap(z=z.values, x=cols, y=z.index, text=text.values, texttemplate="%{text}",
                               textfont=dict(size=11), zmin=0, zmax=100,
                               colorscale=[[i / (len(SEQ) - 1), c] for i, c in enumerate(SEQ)],
                               xgap=2, ygap=2, colorbar=dict(title="%", thickness=12),
                               hovertemplate="%{y}, %{x}: %{text} (%{z:.1f}% of days)<extra></extra>"))
    fig = _base(fig, max(320, 24 * len(order) + 110), title)
    fig.update_xaxes(type="category")       # "2026*" must not be read as a number
    return fig
