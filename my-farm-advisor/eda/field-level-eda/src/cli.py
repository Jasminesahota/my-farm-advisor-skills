"""Command-line orchestration for the field-level EDA subskill."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd

from .analysis import (
    build_boundary_analysis,
    build_cdl_analysis,
    build_grower_labels,
    build_weather_analysis,
    label_growers,
)
from .cdl import compute_cdl_metrics, compute_rotation_metrics
from .geometry import compute_geometry_metrics
from .loader import load_dataset
from .plots import (
    plot_boundary_m1,
    plot_boundary_v1,
    plot_boundary_v2,
    plot_cdl_v1,
    plot_cdl_v2,
    plot_weather_v1,
    plot_weather_v2,
)
from .weather import assign_weather_series, compute_weather_metrics


MAIN_QUESTION = (
    "How do Nebraska fields, in a region where center-pivot irrigation is common, "
    "differ from Illinois and Iowa fields in field shape, crop pattern, and "
    "growing-season weather?"
)


def _package_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for module_name in [
        "numpy",
        "pandas",
        "geopandas",
        "shapely",
        "pyproj",
        "scipy",
        "matplotlib",
        "contextily",
    ]:
        try:
            mod = __import__(module_name)
            versions[module_name] = str(getattr(mod, "__version__", "unknown"))
        except Exception:  # noqa: BLE001
            versions[module_name] = "missing"
    return versions


def _default_data_root() -> Path:
    env = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if env:
        return Path(env).expanduser()
    return Path.home() / "my-farm-advisor-runtime"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Static field-level EDA comparing boundaries, CDL/cropland, and "
            "growing-season weather across growers/farms."
        )
    )
    parser.add_argument(
        "--data-root",
        default=str(_default_data_root()),
        help="DATA_PIPELINE_DATA_ROOT (defaults to env or ~/my-farm-advisor-runtime)",
    )
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=[2021, 2022, 2023, 2024, 2025],
        help="Analysis years (default: 2021 2022 2023 2024 2025)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help=(
            "Output directory. Default: "
            "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-level-eda/<start>_<end>"
        ),
    )
    parser.add_argument(
        "--focus-state",
        default="NE",
        help="State code for the pairwise focus grower (default: NE; falls back to first grower)",
    )
    parser.add_argument(
        "--no-basemap",
        action="store_true",
        help="Skip basemap tile downloads and draw a plain map",
    )
    parser.add_argument(
        "--basemap-timeout",
        type=float,
        default=12.0,
        help="Timeout in seconds for each basemap tile request (default: 12)",
    )
    return parser


def run(args: argparse.Namespace) -> dict[str, Any]:
    years = sorted(set(int(y) for y in args.years))
    if not years:
        raise ValueError("At least one year is required")
    dataset = load_dataset(args.data_root, years)
    pipeline_root = dataset["pipeline_root"]

    geometry, geom_pack = compute_geometry_metrics(dataset["boundaries"])
    boundaries_4326 = geom_pack["boundaries_4326"]
    boundaries_3857 = geom_pack["boundaries_3857"]

    field_year_crop, cdl_info = compute_cdl_metrics(dataset["cdl_raw"], years)
    rotation = compute_rotation_metrics(field_year_crop)

    series_mapping, series_fields, series_info = assign_weather_series(
        dataset["weather_raw"]
    )
    field_year_weather, weather_daily, weather_info = compute_weather_metrics(
        dataset["weather_raw"], series_mapping, years
    )

    labels = build_grower_labels(dataset)
    state_to_slug = {
        str(farm.get("state", "")).strip().upper(): farm["grower_slug"]
        for farm in dataset["farms"]
    }
    focus_requested = str(args.focus_state).strip().upper()
    focus_slug = state_to_slug.get(focus_requested)
    focus_found = focus_slug is not None
    if focus_slug is None:
        focus_slug = sorted(
            geometry["grower_slug"].unique(), key=lambda s: labels.get(s, s)
        )[0]

    geometry_out = label_growers(geometry, labels)
    field_year_crop_out = label_growers(field_year_crop, labels)
    field_year_weather_out = label_growers(field_year_weather, labels)

    boundary_analysis = build_boundary_analysis(geometry_out, labels, focus_slug)
    cdl_analysis = build_cdl_analysis(rotation, geometry_out, labels, focus_slug)
    series_year, weather_analysis = build_weather_analysis(
        field_year_weather_out, labels, focus_slug
    )

    if args.out:
        out_dir = Path(args.out).expanduser().resolve()
    else:
        out_dir = (
            pipeline_root
            / "eda"
            / "field-level-eda"
            / f"{min(years)}_{max(years)}"
        ).resolve()
    fig_dir = out_dir / "figures"
    table_dir = out_dir / "tables"
    fig_dir.mkdir(parents=True, exist_ok=True)
    table_dir.mkdir(parents=True, exist_ok=True)

    table_outputs = {
        "field_geometry.csv": geometry_out,
        "field_year_crop.csv": field_year_crop_out,
        "field_year_weather.csv": field_year_weather_out,
        "boundary_a1_comparison.csv": boundary_analysis,
        "cdl_a1_comparison.csv": cdl_analysis,
        "weather_a1_comparison.csv": weather_analysis,
    }
    table_relative: list[str] = []
    for filename, frame in table_outputs.items():
        path = table_dir / filename
        frame.to_csv(path, index=False)
        table_relative.append(f"tables/{filename}")

    fig_relative: list[str] = []
    plot_boundary_v1(geometry_out, labels, fig_dir / "boundary_v1_field_shape_by_grower.png")
    plot_boundary_v2(geometry_out, labels, fig_dir / "boundary_v2_area_vs_compactness.png")
    map_info = plot_boundary_m1(
        boundaries_4326,
        boundaries_3857,
        dataset,
        labels,
        fig_dir / "boundary_m1_grower_boundary_maps.png",
        basemap_timeout=float(args.basemap_timeout),
        enable_basemap=not bool(args.no_basemap),
    )
    plot_cdl_v1(field_year_crop_out, labels, fig_dir / "cdl_v1_field_year_crop_sequence.png")
    plot_cdl_v2(dataset["cdl_raw"], labels, fig_dir / "cdl_v2_crop_mix_by_grower_year.png")
    plot_weather_v1(
        weather_daily,
        field_year_weather_out,
        labels,
        fig_dir / "weather_v1_seasonal_trajectories.png",
    )
    plot_weather_v2(
        series_year,
        labels,
        fig_dir / "weather_v2_seasonal_weather_distributions.png",
    )
    fig_relative = [
        "figures/boundary_v1_field_shape_by_grower.png",
        "figures/boundary_v2_area_vs_compactness.png",
        "figures/boundary_m1_grower_boundary_maps.png",
        "figures/cdl_v1_field_year_crop_sequence.png",
        "figures/cdl_v2_crop_mix_by_grower_year.png",
        "figures/weather_v1_seasonal_trajectories.png",
        "figures/weather_v2_seasonal_weather_distributions.png",
    ]

    growers_manifest = {}
    for slug in sorted(geometry_out["grower_slug"].unique()):
        sub = geometry_out[geometry_out["grower_slug"] == slug]
        state = str(sub["state"].iloc[0]) if "state" in sub.columns else ""
        growers_manifest[slug] = {
            "label": labels.get(slug, slug),
            "state": state,
            "farms": sorted(sub["farm_slug"].unique().tolist()),
            "n_fields": int(len(sub)),
            "weather_series": series_info["series_by_grower"].get(slug, {}),
        }

    caveats = [
        "No irrigation attribute exists in the runtime data; Nebraska is interpreted as a center-pivot-irrigation-region context, not a measured irrigated-vs-rainfed management comparison.",
        "Compactness (4*pi*A/P^2) and convexity are geometry signals; circular fields can suggest pivot-like shape but do not prove irrigation.",
        "Fields within a grower often share identical NASA POWER daily weather (shared grid cell); weather statistics collapse to unique weather-series x year rows to avoid pseudo-replication.",
        "Field boundaries are static, so within-field temporal comparisons apply only to CDL and weather.",
        "Statistical tests are exploratory with small sample sizes (n=10 fields per grower; 4 unique weather series), not confirmatory inference.",
        "This reusable subskill produces static PNG figures, CSV tables, and a JSON manifest only; report generation is a separate later artifact.",
    ]
    manifest = {
        "skill": "my-farm-advisor/eda/field-level-eda",
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "main_question": MAIN_QUESTION,
        "parameters": {
            "data_root": str(Path(args.data_root).expanduser().resolve()),
            "pipeline_root": str(pipeline_root),
            "years": years,
            "out_dir": str(out_dir),
            "focus_state_requested": focus_requested,
            "focus_state_found": focus_found,
            "focus_grower_slug": focus_slug,
            "focus_grower_label": labels.get(focus_slug, focus_slug),
            "growing_season": weather_info["growing_season"],
            "gdd_formula": "max(0, ((min(T2M_MAX, 30) + max(T2M_MIN, 10)) / 2) - 10)",
            "basemap_requested": not bool(args.no_basemap),
            "basemap_timeout_seconds": float(args.basemap_timeout),
        },
        "inputs": dataset["inputs"],
        "growers": growers_manifest,
        "row_counts": {
            "fields": int(len(geometry_out)),
            "field_year_crop_rows": int(len(field_year_crop_out)),
            "field_year_weather_rows": int(len(field_year_weather_out)),
            "unique_weather_series_years": int(len(series_year)),
            "boundary_analysis_rows": int(len(boundary_analysis)),
            "cdl_analysis_rows": int(len(cdl_analysis)),
            "weather_analysis_rows": int(len(weather_analysis)),
        },
        "geometry": geom_pack["info"],
        "cdl": cdl_info,
        "weather": {
            **weather_info,
            **series_info,
            "series_mapping": series_mapping[
                ["grower_slug", "field_id", "weather_series_id"]
            ].to_dict("records"),
        },
        "basemap": map_info,
        "outputs": {
            "figures": fig_relative,
            "tables": table_relative,
            "manifest": "manifest.json",
        },
        "package_versions": _package_versions(),
        "caveats": caveats,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    manifest = run(args)
    print(f"Wrote {len(manifest['outputs']['figures'])} figures and "
          f"{len(manifest['outputs']['tables'])} tables to {manifest['parameters']['out_dir']}")
    basemaps = manifest["basemap"]["basemaps"]
    print("Basemaps:", {k: v["source"] for k, v in basemaps.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
