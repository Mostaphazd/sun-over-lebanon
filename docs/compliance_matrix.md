# Compliance matrix

Status key: **Done** = implemented and verified on the real snapshot `20261208T162138Z`. **Configured** = written but not observed running. **You** = an action only the student can take.

## Project sheet (individual scope)

| Requirement | Implementation | Evidence | Status |
|---|---|---|---|
| 2 sources, 2 types, one an API | Open-Meteo API (`src/extract/openmeteo.py`), GeoNames file (`src/extract/geonames.py`) | `data/raw/<snapshot>/manifest.json` | Done |
| Extract with code; raw untouched; manifest | Immutable snapshot folders, files written with `"xb"`, SHA-256 checked before every build | manifest; test `test_raw_snapshot_is_never_modified` | Done |
| Keys in `.env`, never committed | No key needed; contact e-mail in `.env`; `.env` in `.gitignore` | `.env.example`, `.gitignore` | Done |
| Errors, rate limits, politeness | Bounded retries, backoff, `Retry-After`, 12 s pause, honest User-Agent | `src/extract/http.py`; manifest `attempts` (all 1) | Done |
| Re-running replaces, never duplicates | Full rebuild into a new file and atomic publish; deterministic keys | `docs/results/idempotency.json` (identical SHA-256) | Done |
| One staging table per source | `staging.stg_geonames`, `staging.stg_openmeteo` | warehouse | Done |
| ≥1 join with row-count checks | many-to-one join on the GeoNames id, counted before and after | `reconciliation.csv`: 50,520 → 50,520, 0 unmatched | Done |
| ≥1 documented business rule | Solar output formula; city-selection rule | `src/transform/solar.py`, `select_cities.py`, report §1, §5 | Done |
| ≥5 data tests on every run | 11 checks (9 stop, 2 warn) | `docs/results/dq_checks.csv` | Done |
| Quarantine table with reasons | `quarantine` table: one row per city-day, all reasons | 0 rows on real data (reported honestly) | Done |
| Star schema, 1 fact + ≥2 dimensions, stated grain | `fact_solar_day`, `dim_city`, `dim_date`; grain one city-day | `docs/img/star_schema.png`, report §6 | Done |
| Idempotent load | atomic publish, content fingerprints | `scripts/verify_idempotency.py` output | Done |
| Dash: 2 charts + 1 filter | 4 charts, 4 KPIs, 3 controls (cities, years, need) | `docs/img/dashboard_15.png`, `_20.png` | Done |
| ≥3 unit tests (pytest) | 14 tests | `python -m pytest -q` → 14 passed | Done |
| One command, logging, re-runnable | `run_pipeline.py`; `logs/pipeline.log`; `data/ops/run_log.csv` | run log rows | Done |
| README that works from a fresh clone | README with exact commands | fresh-clone test (Linux, see below) | Done (re-check on Windows: You) |
| Report 6–8 pages, required structure | `docs/report/report.pdf` (7 pages, 10 sections) | PDF | Done |
| Slides PDF | `docs/slides/slides.pdf` (12 slides) + `speaker_script.md` | PDF | Done |
| Bonus extension (one) | Scheduling: `.github/workflows/daily.yml`, persistent run log on `run-log` branch | branch logic tested locally | Configured (needs GitHub push; not yet observed running) |
| Repository tagged v1.0 | commands in `submission_checklist.md` | | You |
| AI disclosure | report §10 | | Done (review it: You) |

## Instructor's five comments

| Comment | How it is addressed | Evidence | Status |
|---|---|---|---|
| 1. State assumptions: flat surface (conservative), PR 0.75, 5 kWp | Formula with units in report §1, dashboard notes, `model_assumptions` table; "estimate, not measurement"; omissions and no payback claim | report §1, dashboard bottom panel | Done |
| 2. Selection rule (class P, not PPLX), 20 distinct cities, coverage | Rule in `select_cities.py`; stop-check every run; unit test with a 1.5 M PPLX fixture; audit of every class-P place; real counts 42 / 3,723 match the instructor's | `city_selection_audit.csv`, `dq_checks.csv`, report §2, §5.1 | Done |
| 3. Grid resolution (Beirut / Jounieh) | All 190 pairs compared exactly; Tyre/Qana and Sidon/Ghazieh identical, same returned cell; Beirut/Jounieh different cells (0.4 % identical days) | `grid_pairs.csv`, report §7, slide 7, dashboard note | Done |
| 4. Demand is a parameter; output in the fact table | Only output stored; `src/analysis/scenario.py` computes shortfall at query time for dashboard and report; test checks no demand column | `test_demand_is_not_stored_in_the_warehouse`, `dashboard_verification.json` | Done |
| 5. Optional incremental (watermark + overlap) | Not implemented (optional for individuals); design stated in report §8; frozen interval accounts for the 5-day lag | report §8 | Done (documented) |
