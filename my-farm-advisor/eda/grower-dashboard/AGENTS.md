# Local Instructions

## Purpose

This folder owns the reusable grower-level Streamlit + Plotly dashboard subskill. It prepares grower dashboard tables from runtime pipeline files and launches an interactive dashboard for any grower slug.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly asks for a broader change (for example, linking it from `../INDEX.md` or the root README). Do not change parent `SKILL.md`, sibling EDA workflows, or root policy from this subskill task.

## Read nearby docs first

Read `GUIDE.md` first for inputs, metric definitions, CLI usage, and dashboard behavior. Read `README.md` for the human overview and `DASHBOARD_INFO.md` for the Illinois-grower story, findings, and AI usage notes. If routing context is needed, read `../INDEX.md` and `../../SKILL.md`.

## Runtime boundary

Prepared tables, GeoJSON, and manifests belong under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/dashboard/<grower>/`, never in this repository. The dashboard reads only those prepared runtime files; do not hard-code grower-specific findings or values in the dashboard code. Compute insights dynamically each run so any grower works.

## Missing data rule

If a grower lacks soil or Sentinel NDVI inputs, `prepare` writes empty tables with headers and records the missing input in `manifest.json`. The dashboard must show a "no data" message in that section instead of crashing.

## Local validation

Run `prepare` against runtime data, launch the dashboard and confirm every section renders, test at least one grower missing soil/NDVI if available, then run `./scripts/validate.sh` from the repository root.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or root files. Do not duplicate root-wide asset, vendor, or validation policy here except this pointer to `../../../AGENTS.md`.
