---
name: field-season-storyline
description: Build one aligned four-panel field-season dashboard from Sentinel scene NDVI, daily weather, and the current CDL dominant crop for any supported field-year.
version: 1.0.0
author: My Farm Advisor
tags: [eda, field-season, ndvi, weather, gdd, cdl]
---

# Field-Season Storyline

Use this subskill for a compact, reproducible visual story of one field-year:

- Sentinel scene NDVI,
- daily precipitation,
- daily temperature and extremes,
- cumulative growing degree days (GDD).

## Start here

1. Read [GUIDE.md](GUIDE.md) for inputs, checks, formulas, event thresholds, captions, and output paths.
2. Read [README.md](README.md) for the human overview and example gallery.
3. Read [AGENTS.md](AGENTS.md) for local scope rules.

## Run

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
python my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
  --data-root ~/my-farm-advisor-runtime \
  --field il-f2 \
  --years 2021 2022 2023 2024 2025 \
  --out-dir my-farm-advisor/eda/field-season-storyline/examples/field-season-storyline/output
```

For a single year, use `--year 2023`.

## Rules

- Read only under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- Read crop from `<state>_cdl_2021_2025_full_composition.csv`; never use `ndvi_year_crop_join.csv`.
- Do not require a fixed crop; resolve the dominant crop for every field-year from CDL.
- Generated runtime outputs stay outside Git. Checked-in demo images belong only under `examples/**/output/` and require vision review.
