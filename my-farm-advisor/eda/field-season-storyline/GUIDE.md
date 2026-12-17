---
name: field-season-storyline
description: Reusable EDA workflow for one aligned field-year dashboard from Sentinel NDVI, daily weather, and CDL.
version: 1.0.0
author: My Farm Advisor
tags: [eda, field-season, ndvi, weather, gdd, cdl]
---

# Field-Season Storyline Guide

## Main question

**What happened during this field-year, and how do satellite vegetation and daily weather line up on one shared growing-season axis?**

The first build answers this for one field-year at a time. It produces one four-panel PNG and supports rerunning every year of the same field.

## When to use

Use for a concise field-season storyline with Sentinel-2 scene NDVI, daily precipitation, temperature/extremes, and cumulative GDD. Do not use it for multi-field rankings, spatial NDVI maps, Landsat fusion, or causal diagnosis.

## Inputs

Resolve paths only under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`:

- Field discovery: `growers/<grower>/farms/<farm>/fields/<field>/`.
- CDL table: `growers/<grower>/farms/<farm>/derived/tables/<prefix>_cdl_2021_2025_full_composition.csv`.
  - Columns include `field_id`, `year`, `crop_code`, `crop_name`, `pixel_count`, `pct`, `crop_source`.
  - Select the dominant crop for the requested field-year by highest `pct` (then `pixel_count`).
  - Never use `ndvi_year_crop_join.csv` or archived CDL tables.
- Sentinel NDVI: `fields/<field>/satellite/sentinel/manifest.json`, then the referenced `satellite/sentinel/<year>/..._ndvi.tif` scenes.
  - Scene value = mean of valid, non-masked pixels.
  - Only Sentinel scene NDVI, not Landsat or derived composite rasters.
- Weather: `fields/<field>/weather/daily_weather.csv`.
  - Use `date`, `PRECTOTCORR` (mm/day), `T2M`, `T2M_MAX`, `T2M_MIN` (°C).

## Run

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
python my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
  --data-root ~/my-farm-advisor-runtime \
  --field il-f2 \
  --year 2023 \
  --out-dir /tmp/field-season-storyline
```

Batch:

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
python my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
  --data-root ~/my-farm-advisor-runtime \
  --field il-f2 \
  --years 2021 2022 2023 2024 2025 \
  --out-dir my-farm-advisor/eda/field-season-storyline/examples/field-season-storyline/output
```

Outputs are named `<field>_<year>_storyline.png`. Default runtime output directory is `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-storyline/<field>/`. Checked-in demo images belong only under `examples/**/output/`.

## Shared date axis and basic checks

- Default growing season: **April 1–October 31** (214 days).
- Weather is daily; NDVI stays on actual Sentinel scene dates and is placed on the same date axis. No daily NDVI interpolation or imputation.
- Out-of-season Sentinel scenes are excluded from the plot and reported as warnings.
- Checks:
  - weather missing/duplicate dates and missing required values;
  - Sentinel scene count, gaps, unreadable/empty rasters;
  - sparse NDVI warning when fewer than 5 in-season scenes or maximum scene gap exceeds 30 days;
  - missing CDL field-year is an error; no fixed crop is required.
- Per-year warnings are printed as `WARN <field> <year>: ...`; a failed year prints `FAIL ...` and returns a nonzero exit status.

## Daily metrics and GDD

- Daily precipitation `PRECTOTCORR` in mm.
- Daily `T2M`, `T2M_MAX`, `T2M_MIN` in °C.
- Growing degree days:

```text
GDD_day = max(0, (min(T2M_MAX, 30) + max(T2M_MIN, 10)) / 2 - 10)
```

- Units: **°C·day**.
- Base temperature: **10°C**; upper temperature cap: **30°C**; lower floor on minimum: **10°C**.
- Cumulative GDD starts at 0 on April 1 and resets each year.

## Event detection

Initial thresholds (editable constants in `src/storyline.py`):

| Event | Rule |
|---|---|
| Heavy rain | `PRECTOTCORR >= 25 mm` |
| Hot day | `T2M_MAX >= 30°C` |
| Cool period | At least 3 consecutive days with `T2M_MIN <= 10°C` |
| NDVI dip | Consecutive scenes with `ΔNDVI <= -0.10` |
| NDVI rapid increase | Consecutive scenes with `ΔNDVI >= +0.15` |

NDVI change captions always include elapsed days because scene cadence is sparse. Event flags describe patterns in the data, not causes.

## Dashboard and captions

One vertically stacked PNG with four panels in this order:

1. NDVI — Sentinel scene means.
2. Precipitation — daily bars with heavy-rain highlight.
3. Temperature/extremes — daily min–max band, mean line, hot/cool flags.
4. Cumulative GDD — cumulative °C·day line.

Each panel has a short deterministic caption generated from the same computed metrics and events, including the year's resolved crop, units, dates, and any sparse-NDVI warning. Captions are not hand-authored per year.

## First-build limits

Deferred: multi-field comparisons, spatial NDVI maps, Landsat fusion, HTML/Markdown reports, interactive dashboards, and agronomic diagnosis or management recommendations.

## Validation

Run the prototype and batch, inspect every PNG, check per-year warnings, and run `./scripts/validate.sh` from the repository root.
