# Grower Dashboard Info — Illinois Grower

## Project overview

This project is the Final Project row-crop intelligence dashboard for `illinois-grower` (`il-f1`–`il-f10`, `illinois-farm`). The reusable subskill lives in `my-farm-advisor/eda/grower-dashboard/`, prepares runtime tables from canonical pipeline files, and renders an interactive Streamlit + Plotly dashboard. It does not hard-code Illinois findings in the app; every KPI, correlation, and insight is computed from the prepared tables at run time so the skill works for any grower slug.

## Datasets

- **Field boundaries and acreage** — `growers/illinois-grower/farms/illinois-farm/boundary/field_boundaries.geojson`: 10 fields totaling 2,768.5 acres.
- **CDL crop per field-year** — `derived/tables/illinois_<year>_cdl.csv` (2021–2025): dominant crop by CDL pixel share per field-year.
- **NASA POWER weather** — `derived/tables/illinois_weather_2021_2025.csv`: growing season April 1–October 31; seasonal precipitation (sum of `PRECTOTCORR`, mm) and GDD (base 10°C, cap 30°C, floor 10°C).
- **Sentinel-2 NDVI** — per-field Sentinel manifests and clipped NDVI rasters (2021–2025, including additional July–August 2024 scenes fetched with scene cloud cover < 60%). The prepared scene table holds one row per field per scene with `mean_ndvi`, `p95_ndvi`, `valid_pixel_pct`, and `usable` (`valid_pixel_pct >= 70`).
- **Peak NDVI** — per field-year maximum `mean_ndvi` among usable scenes from June 15–September 15; flags: `late season` after Aug 31, `check with grower` below 0.5 NDVI, `no reliable peak` when no scene qualifies.
- **Soil Health Score** — from per-field `ssurgo_summary.csv` (`avg_om_pct`, `total_aws_inches`, `avg_cec`), min-max scaled 0–100 across the 10 fields with equal weights, averaged, and rounded to 1 decimal.

## Dashboard explanation

Run `prepare` first, then launch Streamlit:

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
~/my-farm-advisor-runtime/data-pipeline/.venv/bin/python \
  my-farm-advisor/eda/grower-dashboard/run_grower_dashboard.py prepare \
  --grower illinois-grower
```

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
~/my-farm-advisor-runtime/data-pipeline/.venv/bin/streamlit run \
  my-farm-advisor/eda/grower-dashboard/src/dashboard.py \
  --server.headless true --server.port 8501 \
  -- --grower illinois-grower
```

Prepared tables, GeoJSON, and manifest are saved under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/dashboard/illinois-grower/`. If a grower has no soil or Sentinel NDVI data, `prepare` writes empty tables with headers and the dashboard shows a "no data" message in those sections instead of failing.

### KPI row

Field count, total acres, average peak NDVI, average growing-season rainfall, and average Soil Health Score. For Illinois: 10 fields, 2,768.5 acres, average peak NDVI 0.880, average growing-season rainfall 623.1 mm, average Soil Health Score 42.9.

![KPI row](screenshots/01-overview-kpis.png)

### Field map — soil health score

Interactive token-free Plotly map using the `carto-positron` basemap. Field boundaries are colored by Soil Health Score on a 0–100 farm-relative scale; field labels sit at interior representative points as bold dark text with a white outline. The initial view is centered on the midpoint of all field bounds with enough padding to keep every field visible (including `il-f7`). Soil scores are shown in the hover text; missing soil inputs would leave boundaries uncolored.

![Field map](screenshots/02-field-map.png)

### NDVI over time

Scene field-mean NDVI lines per field-year, colored by crop, with a field dropdown (`All fields` or a single field). Only usable scenes (`valid_pixel_pct >= 70`) are plotted as lines; unusable scenes remain as faded grey markers with hover text "cloudy, not used".

![NDVI over time](screenshots/03-ndvi-over-time.png)

### Soil Health Score vs 5-year average peak NDVI

Labeled scatter of Soil Health Score against each field's 5-year average peak NDVI, with points colored by dominant soil (Clarence vs La Hogue) and a small note on the narrow Y-axis range. The caption shows the dynamically computed Spearman rho, p, and n.

![Soil vs NDVI scatter](screenshots/04-soil-vs-ndvi-scatter.png)

### Growing-season weather

Growing-season rainfall and GDD by year, averaged across fields (April 1–October 31 from NASA POWER daily data). GDD uses base 10°C and cap 30°C.

![Weather charts](screenshots/05-growing-season-weather.png)

### Soil health score table

Friendly table columns (Field, Dominant soil, Organic matter %, Water storage (in), CEC, Score, Rank) rounded to 2 decimals, plus a "Scaled columns (0-100, farm-relative)" expander showing the three scaled components. The section explains that the score is relative to this farm's fields only and is not an absolute soil-quality rating.

![Soil health score table](screenshots/06-soil-health-score-table.png)

### Insights

Plain-language bullets computed from the prepared tables on every run: healthiest fields and fields to watch (compared with same-crop fields in the same year), weather extremes with average peak NDVI and a crop-mix caveat, soil-score vs crop-health context, and possible actions. The exact Spearman statistics appear in one small Details line, and the Sentinel/2024 data notes sit inside a collapsed "Data notes" expander. The prepared-data path and generation timestamp are shown in the footer.

![Insights](screenshots/07-insights.png)

## Analytical interpretation

- **Soil Health Score ranking:** `il-f3` (64.8) and `il-f5` (62.6) rank highest, driven by high available water storage; `il-f7` (20.5) and `il-f2` (24.0) rank lowest. The score is farm-relative: the range is about 20.5–64.8 across the 10 fields, a modest spread.
- **Healthiest fields (top 3 by 5-year average peak NDVI):** `il-f1` (0.90, +0.02 vs same-crop peers), `il-f2` (0.89, +0.02), and `il-f7` (0.89, +0.02). Each field is compared with fields growing the same crop in the same year.
- **Fields to watch (bottom 3 by 5-year average peak NDVI):** `il-f6` (0.86, -0.02 vs same-crop peers), `il-f5` (0.87, -0.02), and `il-f10` (0.87, -0.01). Differences between fields are small (about ±0.02 NDVI), so these are scouting priorities, not problems.
- **Weather:** the wettest growing season was 2021 (average 817 mm) and the driest was 2023 (524 mm). Average peak NDVI was 0.84 in 2021 and 0.87 in 2023. Crop mix differs by year (more corn in 2021), so year-to-year NDVI reflects crop as well as weather.
- **Soil score did not predict crop health:** Spearman correlation between Soil Health Score and 5-year average peak field-mean NDVI across the 10 fields is **rho = -0.70, p = 0.025, n = 10** — negative, with high-scoring fields not greener. This is an exploratory small-sample result, not causation.
- **Clarence clay fields:** the Clarence-dominated fields (`il-f6`, `il-f8`, `il-f10`) scored higher on the Soil Health Score (mean 48.8 vs 40.3) but were not greener (5-year average peak NDVI 0.867 vs 0.885).
- **Possible actions:** scout the watch fields (`il-f6`, `il-f5`, `il-f10`) first, since they trailed same-crop peers; check drainage and field conditions on Clarence clay fields, since higher soil scores there did not translate into greener canopies; and compare fields within the same crop each year, since corn and soybean have different normal NDVI levels.

## Data notes

- **Sentinel-2 processing-baseline offset fix:** 2021 scenes are processing baseline 03.00 (no offset), while 2022–2025 scenes are baseline 04.00–05.11 and require `BOA_ADD_OFFSET` (subtract 1000 DN from red/NIR, clip negatives to 0). Without the fix, 2022–2025 NDVI was heavily suppressed; after the fix, peaks are consistent with 2021 and Landsat. The fix is committed in the two data-pipeline script files; runtime rasters and manifests are regenerated outside Git.
- **2024 cloud gaps:** the 2024 season was cloud-limited. Extra scenes on 2024-07-18, 2024-07-23, and 2024-08-27 were fetched with scene cloud cover < 60%; scenes below 70% valid field pixels remain in the scene table as `usable = false` and are shown as faded grey markers in the NDVI chart. In the final 2024 peaks, `il-f5`, `il-f6`, and `il-f8` peak on 2024-09-11 and carry the `late season` flag; no 2024 field carries `check with grower`.
- **Peak rules:** peaks use only usable scenes (`valid_pixel_pct >= 70`) between June 15 and September 15. A peak after August 31 gets `late season`; a peak below 0.5 NDVI gets `check with grower`; both combine as `late season; check with grower`; a field-year with no qualifying scene gets `no reliable peak` and blank peak values.

## AI usage

I used OpenCode (plan/build mode) to inspect the runtime data, fetch soil and Sentinel-2 NDVI inputs, find and fix the Sentinel-2 processing-baseline offset bug, build the reusable `grower-dashboard` subskill, implement the data-preparation and Streamlit/Plotly code, run `prepare` for `illinois-grower`, launch and verify the dashboard sections, and draft this documentation. I reviewed every output and asked for fixes, including map zoom and label placement, handling cloudy/unusable scenes as faded markers, insight wording, and removing a misleading crop-vs-soil variance comparison (eta² vs rho²) because the two statistics use different sample sizes and are not comparable. All numbers and findings in the dashboard are computed from the runtime data rather than generated from model memory; this document records the Illinois-specific observations for reviewers.
