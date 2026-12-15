# Field-Level EDA

Reusable nested subskill under My Farm Advisor EDA for static, reviewable field-level comparisons of **field boundaries**, **CDL/cropland**, and **growing-season weather**.

It answers the Assignment 2 main question:

> How do Nebraska fields, in a region where center-pivot irrigation is common, differ from Illinois and Iowa fields in field shape, crop pattern, and growing-season weather?

The workflow discovers growers/farms/fields from the runtime pipeline, writes static PNG figures and CSV tables only, and keeps report generation outside the reusable subskill. Soil analysis is not required or run.

## Start here

- Read [GUIDE.md](GUIDE.md) for workflow, metric definitions, CLI usage, artifact stories, and caveats.
- Read [AGENTS.md](AGENTS.md) for local edit and runtime rules.
- Parent routing: [../INDEX.md](../INDEX.md).

## First-build scope

- **Boundary figures:** two-panel acreage/compactness box + points (`boundary_v1`), area-vs-compactness scatter (`boundary_v2`), and one satellite-basemap map with Midwest grower-location overview inset, north arrows, km scale bars, hidden coordinate ticks, and attribution (`boundary_m1`).
- **CDL figures:** field-year crop sequence/purity tile chart (`cdl_v1`) and grower-year portfolio crop mix (`cdl_v2`).
- **Weather figures:** growing-season cumulative GDD/precipitation trajectories (`weather_v1`) and unique-series-year distributions (`weather_v2`).
- **Tables:** field-level geometry, field-year crop, field-year weather, and one comparison/correlation analysis CSV per category.
- **Manifest:** inputs, parameters, checks, shared weather-series mapping, basemap sources/fallbacks, package versions, caveats, and output inventory.

Deferred from the first build: `cdl_m1` and `weather_m1` maps; any HTML/Markdown report or interactive dashboard.

## Runtime output location

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-level-eda/2021_2025/
├── figures/   # 7 static PNGs
├── tables/    # 6 CSV tables
└── manifest.json
```

Generated outputs stay in runtime storage and are never committed. Tile basemaps use Esri World Imagery, fall back to CartoDB Positron, and finally to a plain map if tile download fails; the manifest records the actual source or fallback reason.

## Key assumptions

- Weather is attached at one centroid point per field from NASA POWER; fields often share identical weather-series values (1 series in Illinois, 1 in Nebraska, 2 in Iowa in this dataset). Weather analysis collapses shared series to avoid pseudo-replication.
- The dataset has no irrigation attribute; compactness/circularity is a pivot-like geometry **signal**, while Nebraska is interpreted as a center-pivot-irrigation-region context.
- Geometry metrics are computed on an equal-area projected copy (`EPSG:5070`); map figures use `EPSG:3857` for plotting only.

## Validation

```bash
./scripts/validate.sh
```

Also run the CLI against runtime data and visually inspect each PNG before committing.
