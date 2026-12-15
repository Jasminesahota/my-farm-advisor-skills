# Grower Web Map

This subskill generates one lightweight interactive HTML map per grower from
the field boundaries already produced by the My Farm Advisor data pipeline. It
is designed for a quick grower-level view: all farms, all fields, a satellite
basemap, clickable metadata, and a field list that zooms to each field.

It is not a replacement for the existing farm report, field poster, soil-map,
or NDVI-card outputs. Those remain the static reporting products under each
farm's `derived/` tree.

## What It Reads

For each grower under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/`:

| Input | Purpose |
| --- | --- |
| `farms/*/boundary/field_boundaries.geojson` | Actual field polygons and boundary metadata |
| `farms/*/manifests/field-inventory.csv` | Field ID to field-name/slug mapping |
| `manifests/pipeline_schedule.json` | Farm display names |

The generator discovers every farm directory that has a boundary file. It does
not read rasters, satellite scenes, or derived imagery. Missing boundaries are
reported as warnings; if a grower has no usable field polygons at all, the
generator fails for that grower.

## Output

```text
growers/<grower-slug>/derived/webmaps/<grower_slug>_webmap.html
growers/<grower-slug>/derived/webmaps/<grower_slug>_webmap_manifest.json
```

Example for the seeded demo runtime:

```text
growers/illinois-grower/derived/webmaps/illinois_grower_webmap.html
growers/iowa-grower/derived/webmaps/iowa_grower_webmap.html
```

The manifest is deliberately small and records:

- grower slug and display name
- farm count and field count
- per-farm boundary path relative to the runtime root
- per-farm boundary SHA-256
- output HTML path relative to the runtime root, byte size, and SHA-256
- basemap provider, tile URLs, and attribution
- Leaflet version and CDN URLs
- warnings and generation timestamp

## Runbook

Install into an existing runtime by copying the reporting script and this
subskill folder, or let a normal data-pipeline source install copy the
`src/` tree. Do not run a forced full refresh over a runtime that contains
intentional runtime-only fixes unless you have preserved those fixes first.

```bash
export DATA_PIPELINE_DATA_ROOT="$HOME/my-farm-advisor-runtime"
cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"

# All growers
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  scripts/reporting/generate_grower_webmap.py

# One or more specific growers
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  scripts/reporting/generate_grower_webmap.py \
  --grower-slug illinois-grower \
  --grower-slug iowa-grower
```

Optional flags:

| Flag | Effect |
| --- | --- |
| `--grower-slug SLUG` | Render only this grower; repeatable |
| `--output-dir DIR` | Write all selected maps to a different directory |
| `--max-bytes N` | Warn when an HTML file exceeds `N` bytes (default 1,000,000) |
| `--quiet` | Print errors only |

## Map Behavior

- Leaflet 1.9.4, loaded from `https://unpkg.com/leaflet@1.9.4/`.
- Esri World Imagery tiles from
  `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}`.
- Optional Esri place-label overlay from the
  `Reference/World_Boundaries_and_Places` service.
- Default zoom controls, mouse-wheel zoom, and a scale bar.
- All fields for the grower are fitted into view on load.
- Fields are colored by crop with a small legend.
- Clicking a field opens a popup and fills the sidebar details panel with:
  grower, farm, field name, field ID, crop, acres, hectares, county/state, and
  source when those attributes exist.
- The sidebar groups fields by farm and provides a button per field that zooms
  to the polygon and opens its popup.
- “Fit all fields” resets the view.
- “Labels on/off” toggles the place-label overlay.

## Lightweight Contract

- Only field polygons and a compact metadata payload are embedded.
- No raster, base64 image, downloaded tile, or full data bundle is embedded.
- Coordinates are rounded to six decimal places.
- A typical three-field grower should be tens of KB, not megabytes.
- The generator warns if an HTML file exceeds the configured `--max-bytes`.

## Determinism and Idempotency

- Growers, farms, and fields are processed in sorted order.
- The same boundary file and metadata produce the same embedded geometry and
  field order.
- The generation timestamp and file hashes naturally change on each run.
- Re-running overwrites the existing HTML and manifest for the selected
  growers.

## Network Requirements and Limits

- A browser needs internet access for Leaflet and Esri tiles.
- Esri World Imagery is keyless but requires attribution, which the map
  includes.
- The map is read-only; it does not edit fields or write back to the runtime.
- Field names come from the inventory `field_name`/`field_slug` value, falling
  back to the boundary `field_name`/`field_slug`, then the field ID.
- Areas use boundary `area_acres`/`area_ha_est` values when present; otherwise
  they are computed with an EPSG:6933 equal-area projection.
- The map shows boundaries from the runtime, so it reflects the current farm
  pipeline output, not a live field-boundary service.

## Validation

Offline smoke test:

```bash
cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  scripts/tests/smoke_grower_webmap.py
```

Repository validation:

```bash
cd /path/to/my-farm-advisor-skills
./scripts/validate.sh
```

## Related

- [SKILL.md](SKILL.md) — compact routing entrypoint.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources, basemap terms, and output policy.
- [`../src/scripts/reporting/generate_grower_webmap.py`](../src/scripts/reporting/generate_grower_webmap.py) — generator.
- [`../src/scripts/tests/smoke_grower_webmap.py`](../src/scripts/tests/smoke_grower_webmap.py) — offline smoke check.
- `../README.md` — data-pipeline runtime setup and global workflow docs in the skill checkout.
