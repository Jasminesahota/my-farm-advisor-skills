#!/usr/bin/env python3
"""Offline smoke checks for the grower web map generator."""

from __future__ import annotations

import importlib.util
import json
import re
import tempfile
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve()
SCRIPTS_DIR = SCRIPT_PATH.parents[1]
GENERATOR_PATH = SCRIPTS_DIR / "reporting" / "generate_grower_webmap.py"


def _load_generator():
    spec = importlib.util.spec_from_file_location(
        "generate_grower_webmap_smoke", GENERATOR_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load {GENERATOR_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_fixture(root: Path) -> Path:
    growers = root / "growers"
    grower = growers / "smoke-grower"
    farm = grower / "farms" / "smoke-farm"
    (farm / "boundary").mkdir(parents=True)
    (farm / "manifests").mkdir(parents=True)
    (grower / "manifests").mkdir(parents=True)

    boundary = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "field_id": "field-a",
                    "field_slug": "field-a",
                    "crop_name": "Corn",
                    "area_acres": 120.0,
                    "area_ha_est": 48.6,
                    "county_name": "Test",
                    "state": "IL",
                    "source": "smoke",
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [-89.0, 40.0],
                            [-88.99, 40.0],
                            [-88.99, 40.01],
                            [-89.0, 40.01],
                            [-89.0, 40.0],
                        ]
                    ],
                },
            },
            {
                "type": "Feature",
                "properties": {
                    "field_id": "field-b",
                    "field_slug": "field-b",
                    "crop_name": "Soybeans",
                    "area_acres": 80.0,
                    "area_ha_est": 32.4,
                    "county_name": "Test",
                    "state": "IL",
                    "source": "smoke",
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [-88.98, 40.0],
                            [-88.97, 40.0],
                            [-88.97, 40.01],
                            [-88.98, 40.01],
                            [-88.98, 40.0],
                        ]
                    ],
                },
            },
        ],
    }
    (farm / "boundary" / "field_boundaries.geojson").write_text(
        json.dumps(boundary), encoding="utf-8"
    )
    (farm / "manifests" / "field-inventory.csv").write_text(
        "field_id,field_slug\nfield-a,alpha\nfield-b,beta\n",
        encoding="utf-8",
    )
    (grower / "manifests" / "pipeline_schedule.json").write_text(
        json.dumps(
            {
                "grower_slug": "smoke-grower",
                "farms": [
                    {"farm_slug": "smoke-farm", "farm_name": "Smoke Farm"}
                ],
            }
        ),
        encoding="utf-8",
    )
    return growers


def main() -> int:
    module = _load_generator()
    with tempfile.TemporaryDirectory(prefix="mfa-grower-webmap-") as raw:
        root = Path(raw)
        growers = _write_fixture(root)
        output_dir = root / "out"
        html_path = module.generate_grower_map(
            growers_root=growers,
            grower_slug="smoke-grower",
            output_dir=output_dir,
            runtime_base=root,
        )
        assert html_path.is_file(), html_path
        assert html_path.stat().st_size < 200_000, html_path.stat().st_size

        text = html_path.read_text(encoding="utf-8")
        for needle in (
            "World_Imagery",
            "leaflet@1.9.4",
            "Smoke Farm",
            "field-a",
            "field-b",
            "Corn",
            "Soybeans",
        ):
            assert needle in text, needle

        match = re.search(r"const FEATURES = (\{.*?\});", text)
        assert match, "embedded feature collection not found"
        payload = json.loads(match.group(1))
        assert len(payload["features"]) == 2, len(payload["features"])

        manifest_path = output_dir / "smoke_grower_webmap_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["status"] == "complete", manifest["status"]
        assert manifest["field_count"] == 2, manifest["field_count"]
        assert manifest["farm_count"] == 1, manifest["farm_count"]
        assert manifest["farms"][0]["boundary_rel"].startswith("growers/"), manifest["farms"][0]

    print("PASS: grower web map smoke checks completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
