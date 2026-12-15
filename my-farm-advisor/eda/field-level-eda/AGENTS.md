# Local Instructions

## Purpose

This folder owns the reusable field-level EDA subskill for comparing field boundaries, CDL/cropland tables, and growing-season weather within fields over time and across fields and growers.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly asks for a broader change. Do not change the parent `SKILL.md`, sibling EDA workflows, or root policy from this subskill task.

## Read nearby docs first

Read `GUIDE.md` first for the workflow and metric definitions. Read `README.md` for the human overview and artifact catalog. If routing context is needed, read `../INDEX.md` and `../../SKILL.md`.

## Runtime boundary

Generated figures, tables, and manifests belong under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-level-eda/<start>_<end>/`, never in this repository. Report generation, dashboards, and soil analysis are outside this reusable subskill.

## Local validation

Run the CLI against runtime data and visually inspect the generated PNGs before committing. Run `./scripts/validate.sh` from the repository root after structural or documentation changes.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or root files. Do not duplicate root-wide asset, vendor, or validation policy here except this pointer to `../../../AGENTS.md`.
