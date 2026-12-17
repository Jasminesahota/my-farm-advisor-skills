# Field-Season Storyline Provenance

This subskill is authored for the My Farm Advisor EDA area. No code or assets are copied from excluded Superior Byteworks skills.

## Inputs

- **Sentinel-2 scene NDVI:** per-field runtime outputs referenced by `satellite/sentinel/manifest.json` under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/...`.
- **Daily weather:** field-level `weather/daily_weather.csv` derived from NASA POWER by the data pipeline (`PRECTOTCORR`, `T2M`, `T2M_MAX`, `T2M_MIN`).
- **CDL dominant crop:** current farm-level `<state>_cdl_2021_2025_full_composition.csv` table produced from USDA Cropland Data Layer rasters.

## Explicit exclusions

- The archived `archive_assignment1_cdl/` tables.
- Stale per-field `ndvi_year_crop_join.csv` tables.
- Landsat imagery and non-runtime repositories/paths.

## Figure policy

Generated runtime dashboards stay outside Git. The five checked-in `il-f2` example images under `examples/field-season-storyline/output/` are reviewed examples permitted by the repository asset policy.
