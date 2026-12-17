# Local Instructions

## Purpose

This folder owns the reusable field-season storyline subskill: one aligned dashboard per field-year built from Sentinel scene NDVI, daily weather, and current CDL dominant crop.

## Safe edit scope

Edits stay in this folder and its children, plus the link in `../INDEX.md`. Do not change the parent `SKILL.md`, sibling EDA workflows, or root policy from this subskill task.

## Read nearby docs first

Read `GUIDE.md` for formulas, checks, thresholds, captions, and output behavior. Read `README.md` for the overview and example gallery. Read `../INDEX.md` for routing context.

## Runtime and data boundary

- Read only under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- Use `<state>_cdl_2021_2025_full_composition.csv`; never use stale `ndvi_year_crop_join.csv` files.
- Generated runtime outputs go under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-storyline/`.
- Checked-in demo images are permitted only at `examples/**/output/` and must pass figure review before commit.

## Local validation

Run the CLI for one year and all five years, inspect every PNG, and run:

```bash
./scripts/validate.sh
```

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or root files. Do not duplicate root-wide asset, vendor, or validation policy here except this pointer to `../../../AGENTS.md`.
