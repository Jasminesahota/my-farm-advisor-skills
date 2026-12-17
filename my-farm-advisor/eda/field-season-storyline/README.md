# Field-Season Storyline

Reusable nested subskill under My Farm Advisor EDA for a compact, aligned field-year storyline.

It combines:

- Sentinel scene NDVI for the selected field,
- daily precipitation from `daily_weather.csv`,
- daily temperature and extremes,
- cumulative growing degree days (GDD),
- the dominant crop resolved from the current CDL composition table for that field-year.

The first build renders one four-panel dashboard per field-year and can rerun for 2021–2025.

## Example gallery: il-f2 (Illinois)

| Year | Dominant CDL crop | Dashboard |
|---|---|---|
| 2021 | Corn | [il-f2_2021_storyline.png](examples/field-season-storyline/output/il-f2_2021_storyline.png) |
| 2022 | Soybeans | [il-f2_2022_storyline.png](examples/field-season-storyline/output/il-f2_2022_storyline.png) |
| 2023 | Corn | [il-f2_2023_storyline.png](examples/field-season-storyline/output/il-f2_2023_storyline.png) |
| 2024 | Soybeans | [il-f2_2024_storyline.png](examples/field-season-storyline/output/il-f2_2024_storyline.png) |
| 2025 | Corn | [il-f2_2025_storyline.png](examples/field-season-storyline/output/il-f2_2025_storyline.png) |

![il-f2 2023 field-season storyline](examples/field-season-storyline/output/il-f2_2023_storyline.png)

## Start here

- [GUIDE.md](GUIDE.md) — workflow, checks, formulas, thresholds, captions, and CLI.
- [SKILL.md](SKILL.md) — compact routing entrypoint.
- [AGENTS.md](AGENTS.md) — local scope and runtime rules.
- Parent routing: [../INDEX.md](../INDEX.md).

## Quick run

```bash
DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime \
python my-farm-advisor/eda/field-season-storyline/run_field_season_storyline.py \
  --data-root ~/my-farm-advisor-runtime \
  --field il-f2 \
  --year 2023 \
  --out-dir /tmp/field-season-storyline
```

Use `--years 2021 2022 2023 2024 2025` to render all years.

## Key assumptions

- Growing season is April 1–October 31 (configurable).
- NDVI is shown only on Sentinel scene dates; it is not interpolated to daily values.
- GDD uses base 10°C, upper cap 30°C, lower floor 10°C, in °C·day.
- Event flags are descriptive, not causal diagnoses.
- Generated runtime outputs stay outside Git; the checked-in example PNGs are the permitted `examples/**/output/` demo fixtures.

## Validation

```bash
./scripts/validate.sh
```

Also inspect every generated PNG before commit.
