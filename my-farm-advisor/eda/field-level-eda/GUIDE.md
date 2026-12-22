---
name: field-level-eda
description: Static field-level EDA subskill for comparing field boundaries, CDL/cropland patterns, and growing-season weather within fields over time and across fields and growers.
version: 1.0.0
author: My Farm Advisor
tags: [eda, boundaries, cdl, weather, field-level]
---

# Field-Level EDA Guide

## Main question

**How do Nebraska fields, in a region where center-pivot irrigation is common, differ from Illinois and Iowa fields in field shape, crop pattern, and growing-season weather?**

The subskill discovers growers, farms, and fields from the runtime tree instead of hardcoding grower names. The pairwise focus grower defaults to `NE` and can be changed with `--focus-state`. The runtime data has no irrigation attribute, so the Nebraska contrast is a regional **center-pivot-irrigation-region context**, not a measured irrigated-vs-rainfed comparison.

## When to use

Use this workflow when a request needs a small, reproducible, static comparison of field geometry, CDL crop sequences, and growing-season weather across multiple growers or farms. It is not a report generator and does not analyze soil, terrain, satellite indices, or dashboards.

## Inputs

Read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/`:

- Farm boundaries: `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` (`EPSG:4326`, polygon features).
- CDL per-year tables: `growers/<grower>/farms/<farm>/derived/tables/<prefix>_<year>_cdl.csv` with `field_id`, `year`, `crop_code`, `crop_name`, `pixel_count`, `pct`, `crop_source`.
- Farm daily weather: `growers/<grower>/farms/<farm>/derived/tables/<prefix>_weather_2021_2025.csv` with daily `T2M`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`, `ALLSKY_SFC_SW_DWN`, `RH2M`, `WS10M`.
- Optional state layer for labels and the map overview: `shared/geoadmin/l1_states/states_usa.geojson`.

## Run

From the repository root, using a Python environment with pandas, geopandas, shapely, pyproj, scipy, matplotlib, and contextily:

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
python my-farm-advisor/eda/field-level-eda/run_field_level_eda.py \
  --data-root ~/my-farm-advisor-runtime \
  --years 2021 2022 2023 2024 2025
```

Defaults write runtime outputs to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-level-eda/<min_year>_<max_year>/
```

Use `--out <path>` to override; `--no-basemap` draws plain maps; `--basemap-timeout <seconds>` controls tile attempts. Do not write generated outputs into this repository.

## Metric definitions

### Boundaries

- Validate features and report source CRS; repair invalid geometries only if needed.
- Compute area, perimeter, convexity (`area / convex_hull_area`), aspect ratio, and compactness `4πA / P²` on an equal-area projected copy (`EPSG:5070` for CONUS; local UTM fallback otherwise, recorded in the manifest).
- Plot maps in Web Mercator (`EPSG:3857`) for display only on Esri World Imagery, falling back to CartoDB Positron and then a plain map. Attribution is drawn on the map and the actual source or fallback is recorded in `manifest.json`.

### CDL / cropland

- For each field-year: dominant crop (largest CDL pixel-share crop), dominant-crop share/purity, crop richness, Shannon diversity, and corn/soybean/other pixel shares.
- For each field across years: dominant-crop sequence, corn/soybean/other dominant years, dominant-crop switches, distinct dominant crops, mean purity, and mean Shannon diversity.
- Portfolio crop mix pools exact CDL pixel counts per grower-year into Corn, Soybeans, and Other.

### Growing-season weather

- Season = April 1–October 31 (214 expected days per year); flag missing days, duplicates, `-999`, or empty cells.
- Daily GDD = `max(0, ((min(T2M_MAX, 30) + max(T2M_MIN, 10)) / 2) - 10)`.
- Field-year summaries: seasonal GDD sum, precipitation sum, mean temperature, days with `T2M_MAX >= 30`, dry days with `PRECTOTCORR < 1 mm`.
- Detect identical daily weather series by hashing each field's daily date/weather payload within a grower. Shared NASA POWER grid series are collapsed in weather plots and weather statistics use one row per unique weather-series-year to avoid pseudo-replication.

## Outputs

### Figures (`figures/`)

| File | Type | Story / comparison |
|---|---|---|
| `boundary_v1_field_shape_by_grower.png` | Two-panel box + jittered points | Acreage distribution (left) and compactness (right) by grower; across growers and fields within grower. |
| `boundary_v2_area_vs_compactness.png` | Scatter + Spearman annotation | Do larger fields cluster as more compact, pivot-like shapes? Across fields/growers. |
| `boundary_m1_grower_boundary_maps.png` | Three local maps + Midwest overview inset + basemap + north arrow + km scale bar | Real-field shape and layout context on satellite imagery; hidden coordinate ticks with km scale bars; plot CRS `EPSG:3857`, metrics in equal-area CRS; field IDs placed to avoid overlap. |
| `cdl_v1_field_year_crop_sequence.png` | Field × year tile chart | Within-field crop rotation and CDL purity over 2021–2025; grouped across fields and growers. |
| `cdl_v2_crop_mix_by_grower_year.png` | 100% stacked bars | Grower-year portfolio crop mix by CDL pixel share; across fields within grower and across growers. |
| `weather_v1_seasonal_trajectories.png` | Seasonal cumulative-line small multiples | Within-series time trajectories by year; identical shared field series collapsed; across growers. |
| `weather_v2_seasonal_weather_distributions.png` | Box + series-year points | Unique-series-year GDD and precipitation distributions; annotated with series/field counts. |

### Tables (`tables/`)

- `field_geometry.csv` — field-level equal-area metrics and centroids.
- `boundary_a1_comparison.csv` — grower summaries, Kruskal-Wallis, focus pairwise Mann-Whitney tests, Cliff's delta, and area-vs-compactness Spearman correlation.
- `field_year_crop.csv` — field-year dominant crop, purity, diversity, and corn/soy/other shares.
- `cdl_a1_comparison.csv` — rotation/purity grower comparisons, focus pairwise tests, and geometry-vs-CDL correlations.
- `field_year_weather.csv` — field-year growing-season weather metrics plus `weather_series_id` and completeness flags.
- `weather_a1_comparison.csv` — unique-series climate summaries, series-year comparisons, precipitation-vs-GDD correlation, and descriptive within-series 5-year trends.

### Manifest (`manifest.json`)

Records input paths, parameters, grower mapping, row counts, geometry/CDL/weather checks, shared-series mapping, actual basemap sources or fallback reasons, package versions, output inventory, and caveats.

## Interpretation guardrails

- Small samples (`n=10` fields per grower; 4 unique weather series here): tests are exploratory, not confirmatory.
- Weather fields sharing a grid cell are not independent samples; use series-level results.
- Circular/compact geometry is a signal only, not proof of irrigation.
- Static boundaries have no within-field time dimension; time comparisons apply to CDL and weather.
- Report generation is a separate one-time artifact assembled later from these static outputs.

## Validation

After running, verify all figures and tables exist, inspect PNGs for legibility/overlap/units and basemap attribution, confirm `manifest.json` matches observed basemap/fallback behavior, check generated files remain outside Git, and run `./scripts/validate.sh` from the repository root.
