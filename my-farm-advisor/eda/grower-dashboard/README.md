# Grower Dashboard

Reusable nested subskill under My Farm Advisor EDA that prepares grower-level tables from runtime pipeline files and launches an interactive **Streamlit + Plotly** dashboard for one grower (all its fields). It works for any grower slug; the current Illinois run is documented in [DASHBOARD_INFO.md](DASHBOARD_INFO.md).

## What it does

- Re-runnable `prepare` step reads field boundaries/acreage, CDL dominant crop per field-year, NASA POWER growing-season rainfall and GDD (Apr–Oct, base 10°C / cap 30°C), Sentinel scene field-mean NDVI (with p95 and valid pixel %), peak NDVI (usable ≥70% valid pixels, Jun 15–Sep 15, with `late season` / `check with grower` flags), and the farm-relative Soil Health Score.
- Saves prepared tables under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/dashboard/<grower>/`.
- Launches a Streamlit dashboard with KPI cards, a token-free Plotly field map (`carto-positron`) colored by Soil Health Score, NDVI-over-time chart with a field dropdown, soil-vs-NDVI scatter, weather-by-year charts, soil table, and dynamically computed insights.
- Insights are computed from the prepared tables on every run, so no grower-specific numbers are hard-coded. Missing soil or NDVI data shows “no data” instead of crashing.

## Start here

- Read [GUIDE.md](GUIDE.md) for inputs, metric definitions, CLI usage, and dashboard behavior.
- Read [AGENTS.md](AGENTS.md) for local edit and runtime rules.
- Read [DASHBOARD_INFO.md](DASHBOARD_INFO.md) for the Illinois-grower overview, findings, and AI usage notes.
- Parent routing: [../INDEX.md](../INDEX.md).

## Run it

Prepare data (re-runnable from runtime files):

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
~/my-farm-advisor-runtime/data-pipeline/.venv/bin/python \
  my-farm-advisor/eda/grower-dashboard/run_grower_dashboard.py prepare \
  --grower illinois-grower
```

Launch the dashboard:

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
~/my-farm-advisor-runtime/data-pipeline/.venv/bin/streamlit run \
  my-farm-advisor/eda/grower-dashboard/src/dashboard.py \
  --server.headless true --server.port 8501 \
  -- --grower illinois-grower
```

Open `http://localhost:8501`.

## Runtime outputs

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

Generated outputs stay in runtime storage and are never committed.

## Dependencies

Run with the runtime venv (or install into your environment):

- `streamlit`
- `plotly`
- `pandas`, `numpy`, `geopandas`, `shapely`, `rasterio`, `scipy`

## Validation

```bash
./scripts/validate.sh
```

Also run `prepare`, launch the dashboard, and verify all sections render (including the missing-data path) before committing.
