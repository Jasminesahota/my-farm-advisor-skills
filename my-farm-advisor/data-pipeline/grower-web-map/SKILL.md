---
name: grower-web-map
description: >
  Grower-level lightweight interactive HTML web map for My Farm Advisor data-pipeline
  growers. Use when a request needs every farm and field for a grower shown on an
  online satellite basemap with clickable metadata, zoom controls, and a field list.
license: Apache-2.0
metadata:
  author: Jasminesahota
  version: "0.1.0"
  skill-author: Jasminesahota
  skill-version: "0.1.0"
---

# Grower Web Map

Use this subskill when the request is a grower-level browser map rather than a
static farm report: all farms and fields for one grower, drawn on an online
satellite basemap, with clickable field metadata and a field list.

The map is intentionally small. It embeds only the actual field polygons and a
small metadata payload. It does not embed satellite rasters, NDVI products, or
downloaded imagery. Basemap tiles and Leaflet load from the internet.

## Start Here

- Read [README.md](README.md) for inputs, output paths, runbook, map behavior, and limits.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [PROVENANCE.md](PROVENANCE.md) before changing basemap, rendering, or provenance behavior.
- Run [`../src/scripts/reporting/generate_grower_webmap.py`](../src/scripts/reporting/generate_grower_webmap.py) from the installed runtime source copy.
- Use [`../src/scripts/tests/smoke_grower_webmap.py`](../src/scripts/tests/smoke_grower_webmap.py) for the offline smoke check.

## Runtime Command

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"

"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/reporting/generate_grower_webmap.py
```

By default every grower under `growers/` is rendered. Target specific growers
with one or more `--grower-slug` arguments.

## Output Contract

```text
growers/<grower-slug>/derived/webmaps/<grower_slug>_webmap.html
growers/<grower-slug>/derived/webmaps/<grower_slug>_webmap_manifest.json
```

The HTML is the deliverable. The manifest records farm/field counts, input
boundary paths as root-relative strings, input SHA-256 hashes, output size and
hash, basemap/Leaflet details, warnings, and the generation timestamp.

## Routing Notes

- Invoke this skill for “grower map”, “all fields for a grower”, “interactive
  field map”, “satellite field map”, “click a field to see metadata”, or
  “zoom to a field”.
- Use the data pipeline first when the grower has no `field_boundaries.geojson`
  output yet.
- Do not use this skill for static field-report figures, soil-property maps,
  NDVI cards, or farm posters. Those belong to the existing reporting scripts.
- The general admin `interactive-web-map` skill covers richer standalone
  dashboards; this subskill is scoped to existing data-pipeline grower output.

## Lightweight and Network Rules

- No rasters, base64 images, downloaded tiles, or full data bundles in the HTML.
- Coordinates are rounded to six decimal places, roughly 0.1 m.
- Field geometry comes from the pipeline boundary file, not from a redraw.
- Leaflet 1.9.4 comes from the unpkg CDN.
- Esri World Imagery and optional place-label tiles load anonymously from
  `server.arcgisonline.com`.
- A browser needs internet access to display the basemap.
- Generated HTML and manifests stay under the runtime root and must not be
  committed to Git.
