# Grower Web Map Index

Use this subskill for grower-level interactive HTML maps built from existing
data-pipeline field boundaries. Start with the file that matches the task.

## Human and Routing Docs

- [SKILL.md](SKILL.md) — compact routing entrypoint for agents.
- [README.md](README.md) — inputs, output contract, runbook, map behavior,
  lightweight rules, network limits, and validation.
- [PROVENANCE.md](PROVENANCE.md) — creation record, basemap/Leaflet sources,
  boundary provenance, and generated-output policy.

## Implementation

- [`../src/scripts/reporting/generate_grower_webmap.py`](../src/scripts/reporting/generate_grower_webmap.py) —
  grower discovery, boundary/metadata loading, HTML rendering, and manifest
  writing.
- [`../src/scripts/tests/smoke_grower_webmap.py`](../src/scripts/tests/smoke_grower_webmap.py) —
  offline synthetic-grower smoke test.

## Output Boundary

Generated HTML maps and manifests are runtime artifacts:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/webmaps/
```

They must not be committed to the skill repository. The subskill ships code and
docs only; it does not ship basemap tiles, downloaded imagery, or generated
grower maps.
