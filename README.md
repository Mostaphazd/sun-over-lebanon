# Sun over Lebanon

**Where rooftop solar pays off, and when it falls short.** DSC 613 Data Engineering course project, Lebanese American University. Mustafa Zein Eldin (202208247), working alone.

> **Question.** In Lebanon's 20 most populated cities, how many kWh per day would a standard 5 kWp rooftop solar system have produced since January 2020, and on how many days per year would it have fallen short of a household's daily need?

The pipeline pulls daily solar radiation from the Open-Meteo archive API and Lebanese places from the GeoNames dump. It keeps both untouched in an immutable raw snapshot, then stages, tests and joins them. It loads a DuckDB star schema and answers the question in a Dash dashboard, where the household need is a slider.

![Dashboard](docs/img/dashboard_15.png)

**Report:** [docs/report/Sun over Lebanon - Report.pdf](docs/report/Sun%20over%20Lebanon%20-%20Report.pdf)
**Presentation:** [docs/slides/Sun over Lebanon - Presentation.pptx](docs/slides/Sun%20over%20Lebanon%20-%20Presentation.pptx)

## Answer (real data, snapshot `20261208T162138Z`)

Over the six complete years 2020–2025, a 5 kWp flat-surface system would have produced an estimated **19.38 kWh/day (Batroun) to 21.79 kWh/day (Baalbek)**. With a household need of 15 kWh/day it falls short on **118 days per year on average** (104 in Baalbek, 130 in Batroun). The season matters about 8 times more than the city: June averages 30.5 kWh/day and December 10.2. Tyre/Qana and Sidon/Ghazieh share a weather grid cell, so their values are identical. All figures, with their periods and coverage, are in `docs/results/` and the report.

| Need (kWh/day, scenario) | Shortfall days per year, all cities | Best city | Worst city |
|---|---|---|---|
| 10 | 36 | 22 | 44 |
| 15 | 118 | 104 | 130 |
| 20 | 176 | 158 | 185 |


## Run it from a fresh clone

Tested with Python 3.13 (Linux) and the package versions pinned in `requirements.txt`. Any Python from 3.10 should work.

```bash
git clone <your repository URL> sun-over-lebanon
cd sun-over-lebanon
python -m venv .venv
.venv\Scripts\activate            # Windows (PowerShell: .\.venv\Scripts\Activate.ps1)
# source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
copy .env.example .env            # then put your e-mail in CONTACT_EMAIL (cp on macOS/Linux)
```

| Step | Command | Network | Time |
|---|---|---|---|
| Whole pipeline: new extraction + build | `python run_pipeline.py` | yes | about 5 min (12 s pause between cities) |
| Only pull the sources into a new snapshot | `python run_pipeline.py --extract-only` | yes | about 5 min |
| Finish an interrupted extraction | `python run_pipeline.py --resume <snapshot_id>` | yes | |
| Rebuild from the newest saved snapshot | `python run_pipeline.py --replay latest` | no | under 10 s |
| Rebuild from one named snapshot | `python run_pipeline.py --replay 20261208T160000Z` | no | under 10 s |
| Unit tests | `python -m pytest -q` | no | about 15 s |
| Dashboard | `python dashboard/app.py`, then open http://127.0.0.1:8050 | no | |
| Check dashboard numbers against SQL | `python scripts/verify_dashboard.py` | no | |
| Prove that a replay changes nothing | `python scripts/verify_idempotency.py` | no | under 20 s |

`data/` is not in Git (it is in `.gitignore`), so a fresh clone first needs one extraction (`python run_pipeline.py`) or a copy of a saved snapshot folder in `data/raw/`.

### What a run produces

| Path | Content |
|---|---|
| `data/raw/<snapshot_id>/` | `geonames/LB.zip`, `openmeteo/city_<geonameid>.json` exactly as downloaded, and `manifest.json` (URL, parameters, time, size, SHA-256 and record count of every file). Written once, never modified. |
| `data/warehouse/solar.duckdb` | Star schema `fact_solar_day`, `dim_city`, `dim_date`, plus `model_assumptions`, `quarantine`, `staging.*` and `audit.*` tables |
| `data/ops/run_log.csv` | Run-log table: one row per run (id, mode, snapshot, start, end, status, rows extracted / loaded / quarantined, warnings, error) |
| `logs/pipeline.log` | Full log; every line carries the run id |
| `docs/results/` | Evidence and findings as CSV/JSON: profiling, city-selection audit, reconciliation, data checks, quarantine, grid check, answers |

## Reproducibility

- The analysis interval is frozen in `src/config.py`: **2020-01-01 to 2026-11-30**, Lebanese local days (`Asia/Beirut`). New days reach the archive about five days late, so November 2026 was the last complete month on the snapshot date.
- Every build reads one complete snapshot and checks its SHA-256 hashes first. A changed raw file stops the run.
- The warehouse is rebuilt in a new file and published only when every stopping data test passes, so a failed run leaves the previous warehouse untouched.
- `scripts/verify_idempotency.py` rebuilds twice from the same snapshot and compares row counts, key uniqueness, a SHA-256 of the full sorted content of every analytical table, and the headline aggregates.

To reproduce the reported numbers, use the snapshot named in `docs/results/profile_summary.json` with `--replay <snapshot_id>`.

## Configuration

| Setting | Where | Default |
|---|---|---|
| Contact e-mail sent in the User-Agent | `.env`: `CONTACT_EMAIL` | empty |
| Pause between Open-Meteo requests | `.env`: `OPENMETEO_PAUSE_SECONDS` | 12 |
| Analysis interval, timezone, variables | `src/config.py` | 2020-01-01 to 2026-11-30, Asia/Beirut |
| Solar model: 5 kWp, performance ratio 0.75 | `src/config.py` | fixed model inputs |
| Default household need | `src/config.py` | 15 kWh/day (a scenario, changeable in the dashboard) |
| Rolling end date (scheduled run only) | environment: `SOL_END_DATE=rolling` | off |

No API key is needed. Nothing secret is committed; `.env` is ignored by Git.

## Project layout

```
run_pipeline.py             one command: extract, stage, test, load, export
src/config.py               every setting
src/extract/                http.py (retries), snapshot.py (immutable raw layer), geonames.py, openmeteo.py, run.py
src/transform/              geonames.py and weather.py (staging), select_cities.py, solar.py, profile.py
src/quality/                rules.py (row rules -> quarantine), checks.py (data tests on every run)
src/load/warehouse.py       star schema DDL, all-or-nothing publish, content fingerprints
src/analysis/               scenario.py (demand-dependent measures), grid_check.py, findings.py
src/pipeline.py             the build, step by step
dashboard/app.py, views.py  the Dash application
tests/                      pytest unit and end-to-end tests (synthetic fixtures only)
scripts/                    verify_idempotency.py, verify_dashboard.py, screenshot_dashboard.py
.github/workflows/daily.yml scheduled daily run with a persistent run log
docs/                       report (PDF), presentation (PowerPoint), diagrams, results
```

## Scheduled run (bonus)

`.github/workflows/daily.yml` runs the tests and the whole pipeline every day at 03:17 UTC, and can also be started by hand from the Actions tab. GitHub runners are discarded after each job, so the run log is kept on a separate `run-log` branch: each run restores it, appends its row and pushes it back. The scheduled run uses a rolling end date (a week before today). Set a repository variable `CONTACT_EMAIL` (Settings → Secrets and variables → Actions → Variables) for the User-Agent.

The project uses **full extraction** on every run, which the individual scope allows. Incremental extraction with a watermark and overlap window was optional and is not implemented (see the report).

## Troubleshooting

| Problem | Fix |
|---|---|
| `Python was not found` on Windows | Install Python 3.12 (`winget install -e --id Python.Python.3.12`), then open a new terminal |
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope Process Bypass`, then activate again |
| HTTP 429 from Open-Meteo | The extractor waits and retries; if it still fails, run `--resume <snapshot_id>` later |
| `No complete snapshot` | Run `python run_pipeline.py` (or `--extract-only`) once with network access |
| `cannot replace ... close the dashboard` | Stop the dashboard (Ctrl+C), run the pipeline, start the dashboard again |
| `No warehouse at ...` when starting Dash | Build it first: `python run_pipeline.py --replay latest` |

## Sources and attribution

- Weather data by [Open-Meteo.com](https://open-meteo.com/) (Historical Weather API), licensed CC BY 4.0, free for non-commercial use under 10,000 API calls per day.
- Place data from [GeoNames](https://www.geonames.org/) (`LB.zip`, column definitions in the [readme](https://download.geonames.org/export/dump/readme.txt)), licensed CC BY 4.0.
- The data in this repository's results were changed (staged, filtered, aggregated) by the pipeline.

The figures are **estimates from a simple model** (flat-surface radiation, 5 kWp, performance ratio 0.75), not measured production, and say nothing about costs or payback.
