# Grower Web Map Provenance

This file records the origin and policy decisions for the `grower-web-map`
subskill inside the My Farm Advisor data-pipeline skill area.

## Creation Record

- Created: 2026-12-13.
- Scope: Assignment 1, grower-level interactive web map.
- Author: Jasminesahota.
- Relationship to existing skills: new data-pipeline subskill. It complements
  the existing farm report, field poster, soil-map, and NDVI-card reporting
  outputs. It does not replace the general admin `interactive-web-map` skill,
  which covers richer standalone dashboards.
- Code provenance: the generator and smoke test were written for this
  subskill. No external skill source tree or generated asset was copied into
  this repository.

## Field Boundary Provenance

The map reads boundaries that the data pipeline already created:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
```

For the seeded Illinois and Iowa demo growers, those boundaries came from the
runtime's USDA NASS Crop Sequence Boundaries source served by FIBOA. The
per-farm provenance records remain in:

```text
growers/<grower>/farms/<farm>/manifests/csb_fields_provenance.json
```

This subskill does not re-download or redraw boundaries. It preserves the
pipeline's field polygons and carries their field ID, crop, area, county,
state, and source attributes into the web map when present.

## Basemap and Browser Libraries

- Basemap: Esri World Imagery, keyless public tile service at
  `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}`.
- Optional labels: Esri `Reference/World_Boundaries_and_Places` tile service.
- Attribution: “Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and
  the GIS User Community.” The map displays this attribution.
- Mapping library: Leaflet 1.9.4 from `https://unpkg.com/leaflet@1.9.4/`.
- Neither Leaflet nor Esri tiles are vendored into the repository. They are
  loaded by the browser at view time, so viewing a generated map requires
  internet access.

## Generated Output Policy

- Generated HTML maps and manifests are runtime-only artifacts under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/webmaps/`.
- Do not commit generated HTML, manifests, basemap tiles, downloaded imagery,
  rasters, or base64 image payloads.
- The subskill commits only code and documentation.
- The map embeds only field geometry and a compact metadata payload. It
  deliberately excludes satellite rasters, NDVI products, soil grids, and full
  data bundles.

## Maintenance Notes

- Changing the basemap provider requires updating the tile URL, attribution,
  and this provenance record.
- Changing the Leaflet version requires updating the CDN URLs and the smoke
  test expectation.
- Any change to the metadata contract should update the README and the
  generator's manifest fields together.
- The runtime copy is installed from the repository `src/` tree. A forced full
  source refresh can overwrite runtime-only fixes, so preserve those before
  refreshing a live runtime.
