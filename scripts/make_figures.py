"""Static figure for the slides: seasonal profile of estimated output.

Mean daily output per calendar month over the complete years, averaged over the
20 cities (line), with the range between the lowest and highest city (band),
and the three demand scenarios (dashed). Reads the warehouse; writes
docs/img/seasonal_profile.png.   Needs matplotlib (not in requirements.txt).
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402

con = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
df = con.execute("""
    SELECT d.month, d.month_name, c.asciiname, avg(f.est_output_kwh) AS kwh
    FROM fact_solar_day f JOIN dim_city c USING (city_key) JOIN dim_date d USING (date_key)
    WHERE d.is_complete_year GROUP BY ALL ORDER BY d.month""").df()
con.close()
g = df.groupby(["month", "month_name"])["kwh"].agg(["mean", "min", "max"]).reset_index()

BLUE, TEXT2, RED = "#257de0", "#666666", "#ec4647"
fig, ax = plt.subplots(figsize=(7.2, 3.6), dpi=220)
ax.fill_between(g["month"], g["min"], g["max"], color=BLUE, alpha=0.18, linewidth=0,
                label="range across the 20 cities")
ax.plot(g["month"], g["mean"], color=BLUE, linewidth=2.2, marker="o", markersize=4, label="average of the cities")
for d in config.DEMAND_SCENARIOS_KWH:
    ax.axhline(d, color=RED, linewidth=1.1, linestyle=(0, (4, 3)), alpha=0.55 + 0.15 * (d == 15))
    ax.text(12.45, d, f"{d:g} kWh", va="center", fontsize=8, color=TEXT2)
ax.set_xticks(g["month"], g["month_name"])
ax.set_xlim(0.6, 12.4)
ax.set_ylim(0, 35)
ax.set_ylabel("kWh per day", color=TEXT2)
ax.grid(axis="y", color="#e9e9e9")
for side in ("top", "right"):
    ax.spines[side].set_visible(False)
for side in ("left", "bottom"):
    ax.spines[side].set_color("#cccccc")
ax.tick_params(colors=TEXT2, labelsize=9)
ax.legend(frameon=False, fontsize=8, loc="upper left")
ax.set_title("Estimated output by month, 2020-2025 (5 kWp, flat surface, ratio 0.75)",
             fontsize=10, loc="left", color="#191919")
fig.tight_layout()
out = config.ROOT / "docs" / "img" / "seasonal_profile.png"
fig.savefig(out)
print("wrote", out)
