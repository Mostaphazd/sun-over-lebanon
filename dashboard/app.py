"""Sun over Lebanon - Dash dashboard.

Run from the project folder:   python dashboard/app.py   then open http://127.0.0.1:8050

Controls: cities, a range of years, and the household demand (a scenario
parameter, default 15 kWh/day). One callback recomputes every chart and number
from the warehouse when any control changes; the demand never touches the
stored data.
"""
from __future__ import annotations

import sys
from pathlib import Path

from dash import Dash, Input, Output, dcc, html

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import views  # noqa: E402
from src import config  # noqa: E402

if not config.WAREHOUSE_PATH.exists():
    sys.exit(f"No warehouse at {config.WAREHOUSE_PATH}. Run: python run_pipeline.py --replay latest")
CITIES = views.cities()
Y0, Y1 = views.year_bounds()
COMPLETE = views.complete_years()

LABEL = {"fontSize": "13px", "color": views.TEXT_2, "marginBottom": "6px", "display": "block"}
CARD = {"background": "#fff", "border": "1px solid #e4e4e4", "borderRadius": "8px", "padding": "12px 16px"}


def tile(id_: str, label: str) -> html.Div:
    return html.Div([html.Span(label, style={**LABEL, "marginBottom": "2px"}),
                     html.Div(id=id_, style={"fontSize": "24px", "fontWeight": 600}),
                     html.Div(id=id_ + "-note", style={"fontSize": "12px", "color": views.TEXT_2})],
                    style={**CARD, "flex": "1", "minWidth": "180px"})


app = Dash(__name__, title="Sun over Lebanon")
app.layout = html.Div(style={"fontFamily": "Inter, Segoe UI, Arial, sans-serif", "background": "#f7f7f7",
                             "color": views.TEXT, "padding": "20px 28px", "maxWidth": "1280px",
                             "margin": "0 auto"}, children=[
    html.H2("Sun over Lebanon", style={"margin": "0"}),
    html.P("Estimated daily output of a 5 kWp rooftop system in Lebanon's 20 most populated cities "
           "(as recorded in GeoNames), and how often it falls below a household's daily need.",
           style={"color": views.TEXT_2, "marginTop": "4px"}),

    # ---- controls, in one row above the charts
    html.Div(style={**CARD, "display": "flex", "gap": "28px", "flexWrap": "wrap", "alignItems": "flex-end"},
             children=[
        html.Div([html.Label("Cities", style=LABEL),
                  dcc.Dropdown(id="cities", multi=True, value=CITIES["city_key"].tolist(),
                               options=[{"label": n, "value": k} for k, n in
                                        zip(CITIES["city_key"], CITIES["asciiname"])],
                               placeholder="Select cities")],
                 style={"flex": "3", "minWidth": "320px"}),
        html.Div([html.Label("Years", style=LABEL),
                  dcc.RangeSlider(id="years", min=Y0, max=Y1, step=1, value=[Y0, max(COMPLETE)],  # complete years by default
                                  marks={y: (f"{y % 100:02d}" if y in COMPLETE else f"{y % 100:02d}*") for y in range(Y0, Y1 + 1)})],
                 style={"flex": "2", "minWidth": "300px"}),
        html.Div([html.Label("Household need (kWh/day)", style=LABEL),
                  dcc.Slider(id="demand", min=5, max=40, step=0.5, value=config.DEFAULT_DEMAND_KWH,
                             marks={v: str(v) for v in (5, 10, 15, 20, 25, 30, 35, 40)},
                             tooltip={"placement": "bottom", "always_visible": True})],
                 style={"flex": "2", "minWidth": "300px"}),
    ]),

    # ---- headline numbers
    html.Div(style={"display": "flex", "gap": "12px", "flexWrap": "wrap", "margin": "12px 0"}, children=[
        tile("k-mean", "Mean estimated output"),
        tile("k-pct", "Days below the need"),
        tile("k-year", "Days below the need per complete year"),
        tile("k-cov", "Data coverage"),
    ]),

    html.Div(style={"display": "grid", "gridTemplateColumns": "1fr 1fr", "gap": "12px"}, children=[
        html.Div(dcc.Graph(id="g-rank", config={"displaylogo": False}), style=CARD),
        html.Div(dcc.Graph(id="g-year", config={"displaylogo": False}), style=CARD),
        html.Div(dcc.Graph(id="g-month", config={"displaylogo": False}), style={**CARD, "gridColumn": "1 / 3"}),
        html.Div(dcc.Graph(id="g-heat", config={"displaylogo": False}), style={**CARD, "gridColumn": "1 / 3"}),
    ]),

    # ---- assumptions, coverage and grid notes
    html.Div(style={**CARD, "marginTop": "12px", "fontSize": "13px", "lineHeight": "1.55"}, children=[
        html.B("How the numbers are made"),
        html.P(["Estimated output (kWh/day) = radiation (MJ/m², flat surface) ÷ 3.6 → kWh/m² = peak-sun hours "
                "× 5 kWp × 0.75 performance ratio. This is a simple model, not measured production. ",
                "Radiation is for a horizontal surface; a well-oriented tilted panel usually collects more, "
                "so the figures are expected to be conservative (not guaranteed for every day). ",
                "Not modelled: tilt and orientation, shading, equipment, temperature losses beyond the fixed "
                "ratio, inverter clipping, hourly demand, batteries. No cost or payback is estimated."],
               style={"margin": "4px 0"}),
        html.P("The household need is a scenario you choose, not measured consumption. A day counts as "
               "below the need when output < need; a day exactly at the need is enough.",
               style={"margin": "4px 0"}),
        html.P(id="coverage-note", style={"margin": "4px 0"}),
        html.P(id="grid-note", style={"margin": "4px 0"}),
        html.P(["Data: weather by ", html.A("Open-Meteo", href=config.OPENMETEO_DOCS),
                " (CC BY 4.0), places by ", html.A("GeoNames", href="https://www.geonames.org/"),
                " (CC BY 4.0). Cities ranked by the population recorded in the GeoNames snapshot, "
                "excluding sections of cities (PPLX); some figures are old."],
               style={"margin": "4px 0", "color": views.TEXT_2}),
    ]),
])


@app.callback(
    Output("g-rank", "figure"), Output("g-year", "figure"), Output("g-month", "figure"),
    Output("g-heat", "figure"),
    Output("k-mean", "children"), Output("k-mean-note", "children"),
    Output("k-pct", "children"), Output("k-pct-note", "children"),
    Output("k-year", "children"), Output("k-year-note", "children"),
    Output("k-cov", "children"), Output("k-cov-note", "children"),
    Output("coverage-note", "children"), Output("grid-note", "children"),
    Input("cities", "value"), Input("years", "value"), Input("demand", "value"),
)
def update(city_keys, years, demand):
    city_keys = city_keys or []
    y0, y1 = years
    demand = float(demand if demand is not None else config.DEFAULT_DEMAND_KWH)
    df = views.city_days(city_keys, y0, y1)
    names = CITIES.loc[CITIES["city_key"].isin(city_keys), "asciiname"].tolist()
    k = views.kpis(df, demand, views.calendar_days(y0, y1), len(city_keys), COMPLETE)
    period = f"{y0}–{y1}" if y0 != y1 else str(y0)
    none = "—"
    cov_note = (f"Selected period {period}: {k['valid_days']:,} valid city-days. "
                + (f"Partial year(s) {', '.join(map(str, k['partial_years']))} (marked *) end on "
                   f"{config.END_DATE}; they are shown as percentages and left out of the per-year count."
                   if k["partial_years"] else "All selected years are complete."))
    grid = views.grid_notes(names)
    grid_note = ("Weather values come from a model grid, so nearby cities can share a cell. "
                 + (f"{len(grid)} pair(s) in this selection have identical radiation on at least 99% of days: "
                    + "; ".join(grid[:5]) + (" and more" if len(grid) > 5 else "") + ". Treat their "
                    "differences in the ranking as not meaningful."
                    if grid else "No two selected cities have identical radiation series."))
    return (
        views.ranking_figure(df, demand),
        views.shortfall_year_figure(df, demand, COMPLETE),
        views.monthly_figure(df, demand),
        views.shortfall_month_figure(df, demand),
        none if k["mean_output"] is None else f"{k['mean_output']:.2f} kWh/day",
        f"{len(city_keys)} cities, {period}",
        none if k["shortfall_pct"] is None else f"{k['shortfall_pct']:.1f} %",
        "" if k["shortfall_days"] is None else f"{k['shortfall_days']:,} of {k['valid_days']:,} city-days "
                                               f"below {demand:g} kWh",
        none if k["days_per_complete_year"] is None else f"{k['days_per_complete_year']:.0f} days",
        ("mean per city over " + ", ".join(map(str, k["complete_years"]))) if k["complete_years"]
        else "no complete year selected",
        none if k["coverage_pct"] is None else f"{k['coverage_pct']:.1f} %",
        "valid days / (cities × calendar days)",
        cov_note, grid_note,
    )


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=8050)
