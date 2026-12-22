---
name: grower-dashboard
description: Reusable Streamlit + Plotly dashboard subskill that prepares grower-level field, crop, weather, Sentinel NDVI, peak NDVI, and Soil Health Score tables from runtime files and displays them interactively.
version: 1.0.0
author: My Farm Advisor
tags: [eda, dashboard, streamlit, plotly, sentinel, ndvi, weather, soil]
---

# Grower Dashboard Guide

## When to use

Use this workflow when you need an interactive, re-runnable dashboard for one grower and all of its fields. It works for any grower slug discovered from the runtime tree. It is not a static report generator; it prepares runtime tables and launches a Streamlit + Plotly app.

## Inputs

Read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/`:

- Field boundaries and acreage: `boundary/field_boundaries.geojson` (or per-field `fields/<field_id>/boundary/field_boundary.geojson`).
- CDL per-year tables: `derived/tables/<prefix>_<year>_cdl.csv` with `field_id`, `crop_name`, `pct`/`pixel_count`. Dominant crop = crop with the largest share per field-year.
- NASA POWER daily weather: `derived/tables/<prefix>_weather_<start>_<end>.csv` (fallback per-field `fields/<field_id>/weather/daily_weather.csv`) with `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`.
- Soil summary: per-field `fields/<field_id>/soil/ssurgo_summary.csv` (fallback `derived/tables/<prefix>_ssurgo_summary.csv`) with `avg_om_pct`, `total_aws_inches`, `avg_cec`, `dominant_soil`.
- Sentinel-2 scenes: per-field `fields/<field_id>/satellite/sentinel/manifest.json` plus the referenced `ndvi_tif` rasters.

## Prepare data

Run from the repository root with an environment containing pandas, geopandas, rasterio, scipy, streamlit, and plotly:

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
~/my-farm-advisor-runtime/data-pipeline/.venv/bin/python \
  my-farm-advisor/eda/grower-dashboard/run_grower_dashboard.py prepare \
  --grower illinois-grower
```

Optional flags: `--data-root <path>`, `--years 2021 2022 2023 2024 2025`, `--out <path>`. By default years are discovered from CDL tables (fallback 2021-2025) and outputs go to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/dashboard/<grower>/
├── fields.csv
├── field_boundaries.geojson
├── field_year_crop.csv
├── field_year_weather.csv
├── sentinel_scene_ndvi.csv
├── peak_ndvi.csv
├── soil_health_score.csv
└── manifest.json
```

`prepare` is re-runnable from runtime files only; it never reads hand-made tables. Missing soil or Sentinel inputs produce empty tables with headers and a `missing_inputs` list in `manifest.json`.

## Metric definitions

### Sentinel scene NDVI

- For every scene in each field's Sentinel manifest, read the clipped NDVI raster and mask to the field boundary. Exclude masked, out-of-range, and nodata pixels.
- `mean_ndvi`: field mean of valid pixels; `p95_ndvi`: 95th percentile; `valid_pixel_pct`: valid field pixels / total field pixels × 100.
- `usable = true` when `valid_pixel_pct >= 70`, otherwise `false`. All scenes stay in `sentinel_scene_ndvi.csv`.
- NDVI rasters already incorporate the Sentinel-2 `BOA_ADD_OFFSET` processing-baseline fix (subtract 1000 DN from red/NIR for baseline ≥ 04.00; 2021 baseline 03.00 unchanged).

### Peak NDVI

- Only `usable = true` scenes between June 15 and September 15 (month-day) are eligible.
- Peak NDVI for a field-year = highest `mean_ndvi` among eligible scenes.
- `peak_flag`: `late season` if peak date is after Aug 31; `check with grower` if peak NDVI < 0.5; both combined as `late season; check with grower`; `no reliable peak` when no scene qualifies (peak fields blank).

### Growing-season weather

- Season = April 1–October 31.
- Daily GDD = `max(0, ((min(T2M_MAX, 30) + max(T2M_MIN, 10)) / 2) - 10)` with temperatures in °C.
- Field-year rainfall = sum of `PRECTOTCORR` (mm); GDD = sum of daily GDD.

### Soil Health Score

- Take `avg_om_pct`, `total_aws_inches`, and `avg_cec` from `ssurgo_summary.csv`.
- Min-max scale each metric to 0–100 across the grower's fields (lowest field = 0, highest = 100; a constant metric is scored 50).
- `soil_health_score` = equal-weight average of the three scaled metrics, rounded to 1 decimal.
- `rank` = descending rank by score (method `min`). The score is relative to this grower's fields only.

## Launch the dashboard

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
~/my-farm-advisor-runtime/data-pipeline/.venv/bin/streamlit run \
  my-farm-advisor/eda/grower-dashboard/src/dashboard.py \
  --server.headless true --server.port 8501 \
  -- --grower illinois-grower
```

Open `http://localhost:8501`. The app reads `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/dashboard/<grower>/`; if prepared files are missing it shows the prepare command.

## Dashboard sections

1. **KPI row**: field count, total acres, average peak NDVI, average growing-season rainfall, average Soil Health Score.
2. **Field map**: field boundaries colored by Soil Health Score on a token-free `carto-positron` basemap with field labels; uncolored by soil when soil data is missing.
3. **NDVI over time**: scene field-mean NDVI traces per field-year colored by crop, with a field dropdown.
4. **Soil Health Score vs 5-year average peak NDVI**: labeled scatter with dynamic Spearman rho, p, and n.
5. **Growing-season weather**: average rainfall and GDD by year (Apr–Oct).
6. **Soil health score**: score table with method explanation and farm-relative caveat.
7. **Insights**: all values and correlations computed dynamically from prepared tables each run, plus static Sentinel baseline/2024 cloud-gap data notes.

Sections with missing soil or NDVI data show a "no data" message instead of failing.

## Validation

After preparing and launching, confirm every section renders (for example with `streamlit.testing.v1.AppTest` and an HTTP check on the running port), verify outputs stay under runtime and outside Git, and run `./scripts/validate.sh` from the repository root.
