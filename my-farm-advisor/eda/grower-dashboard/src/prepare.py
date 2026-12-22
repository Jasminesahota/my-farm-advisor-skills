"""Prepare re-runnable dashboard tables for one grower."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pandas as pd

from .loader import (
    _rel,
    default_data_root,
    discover_cdl_years,
    discover_grower,
    farm_prefix,
    load_cdl,
    load_fields,
    load_soil_summary,
    load_weather_raw,
    resolve_pipeline_root,
)
from .ndvi import (
    LATE_SEASON_MMDD,
    LOW_PEAK_NDVI,
    PEAK_END_MMDD,
    PEAK_START_MMDD,
    USABLE_MIN_VALID_PIXEL_PCT,
    build_peak_table,
    build_scene_table,
)
from .soil import build_soil_health_score
from .weather import (
    GDD_BASE_C,
    GDD_TMAX_CAP_C,
    GDD_TMIN_FLOOR_C,
    GROWING_SEASON_END_MONTH,
    GROWING_SEASON_START_MONTH,
    build_field_year_weather,
)


FIELDS_OUTPUT_COLUMNS = [
    "field_id",
    "grower_slug",
    "farm_slug",
    "area_acres",
    "area_ha_est",
    "county_name",
    "state",
]


def _package_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for module_name in [
        "numpy",
        "pandas",
        "geopandas",
        "shapely",
        "rasterio",
        "scipy",
        "streamlit",
        "plotly",
    ]:
        try:
            mod = __import__(module_name)
            versions[module_name] = str(getattr(mod, "__version__", "unknown"))
        except Exception:  # noqa: BLE001
            versions[module_name] = "missing"
    return versions


def _json_default(value: Any) -> Any:
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return str(value)


def prepare_dashboard_data(
    grower_slug: str,
    data_root: str | Path | None = None,
    years: list[int] | None = None,
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    pipeline_root = resolve_pipeline_root(data_root)
    discovered = discover_grower(pipeline_root, grower_slug)
    farm_dirs = discovered["farm_dirs"]

    fields, boundary_inputs, farms = load_fields(pipeline_root, grower_slug, farm_dirs)
    if not years:
        cdl_years = discover_cdl_years(pipeline_root, grower_slug, farms)
        years = cdl_years if cdl_years else [2021, 2022, 2023, 2024, 2025]
    years = sorted({int(y) for y in years})

    field_year_crop, cdl_inputs, cdl_years_found = load_cdl(
        pipeline_root, grower_slug, farms, years
    )
    weather_raw, weather_inputs = load_weather_raw(pipeline_root, grower_slug, farms)
    field_year_weather = build_field_year_weather(weather_raw, years)
    soil_raw, soil_inputs = load_soil_summary(pipeline_root, grower_slug, farms, fields)
    soil_score = build_soil_health_score(soil_raw, fields)

    crop_lookup = {
        (str(row["field_id"]), int(row["year"])): str(row["crop"])
        for _, row in field_year_crop.iterrows()
    }
    scene_table, sentinel_inputs, sentinel_skips = build_scene_table(
        fields, pipeline_root, grower_slug, crop_lookup
    )
    peak_table = build_peak_table(scene_table, crop_lookup)

    out_path = (
        Path(out_dir).expanduser().resolve()
        if out_dir
        else (pipeline_root / "dashboard" / grower_slug).resolve()
    )
    out_path.mkdir(parents=True, exist_ok=True)

    fields_cols = [c for c in FIELDS_OUTPUT_COLUMNS if c in fields.columns]
    fields[fields_cols].to_csv(out_path / "fields.csv", index=False)

    boundaries_out = fields.copy()
    if not soil_score.empty:
        score_cols = soil_score[["field_id", "soil_health_score", "rank"]].rename(
            columns={"rank": "soil_health_rank"}
        )
        boundaries_out = boundaries_out.drop(
            columns=[c for c in ["soil_health_score", "soil_health_rank"] if c in boundaries_out.columns]
        ).merge(score_cols, on="field_id", how="left")
    boundaries_path = out_path / "field_boundaries.geojson"
    if boundaries_path.exists():
        boundaries_path.unlink()
    boundaries_out.to_file(boundaries_path, driver="GeoJSON")

    field_year_crop.to_csv(out_path / "field_year_crop.csv", index=False)
    field_year_weather.to_csv(out_path / "field_year_weather.csv", index=False)
    scene_table.to_csv(out_path / "sentinel_scene_ndvi.csv", index=False)
    peak_table.to_csv(out_path / "peak_ndvi.csv", index=False)
    soil_score.to_csv(out_path / "soil_health_score.csv", index=False)

    missing_inputs: list[str] = []
    if field_year_crop.empty:
        missing_inputs.append("cdl_crop")
    if field_year_weather.empty:
        missing_inputs.append("weather")
    if soil_score.empty or soil_score["soil_health_score"].isna().all():
        missing_inputs.append("soil")
    if scene_table.empty:
        missing_inputs.append("sentinel_ndvi")

    output_tables = {
        "fields": "fields.csv",
        "field_boundaries": "field_boundaries.geojson",
        "field_year_crop": "field_year_crop.csv",
        "field_year_weather": "field_year_weather.csv",
        "sentinel_scene_ndvi": "sentinel_scene_ndvi.csv",
        "peak_ndvi": "peak_ndvi.csv",
        "soil_health_score": "soil_health_score.csv",
    }
    manifest = {
        "skill": "my-farm-advisor/eda/grower-dashboard",
        "grower_slug": grower_slug,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "data_root": str(Path(data_root or default_data_root()).expanduser().resolve()),
        "pipeline_root": str(pipeline_root),
        "out_dir": str(out_path),
        "years": years,
        "farms": farms,
        "parameters": {
            "growing_season": f"April 1 - October 31",
            "growing_season_months": [GROWING_SEASON_START_MONTH, GROWING_SEASON_END_MONTH],
            "gdd_formula": "max(0, ((min(T2M_MAX, 30) + max(T2M_MIN, 10)) / 2) - 10)",
            "gdd_base_c": GDD_BASE_C,
            "gdd_tmax_cap_c": GDD_TMAX_CAP_C,
            "gdd_tmin_floor_c": GDD_TMIN_FLOOR_C,
            "usable_min_valid_pixel_pct": USABLE_MIN_VALID_PIXEL_PCT,
            "peak_window_mmdd": [PEAK_START_MMDD, PEAK_END_MMDD],
            "peak_late_season_after_mmdd": LATE_SEASON_MMDD,
            "peak_check_with_grower_below_ndvi": LOW_PEAK_NDVI,
            "peak_flag_rule": "late season if peak date after Aug 31; check with grower if peak NDVI < 0.5; combine with '; ' if both; 'no reliable peak' if no eligible scene",
            "soil_health_score": "equal-weight average of min-max 0-100 scaled avg_om_pct, total_aws_inches, avg_cec across grower fields; constant metric -> 50",
        },
        "inputs": {
            "boundaries": boundary_inputs,
            "cdl": cdl_inputs,
            "weather": weather_inputs,
            "soil": soil_inputs,
            "sentinel_manifests_and_rasters": sentinel_inputs,
        },
        "row_counts": {
            "fields": int(len(fields)),
            "field_year_crop": int(len(field_year_crop)),
            "field_year_weather": int(len(field_year_weather)),
            "sentinel_scene_ndvi": int(len(scene_table)),
            "peak_ndvi": int(len(peak_table)),
            "soil_health_score": int(len(soil_score)),
            "soil_fields_with_score": int(soil_score["soil_health_score"].notna().sum())
            if not soil_score.empty
            else 0,
        },
        "cdl_years_found": cdl_years_found,
        "missing_inputs": missing_inputs,
        "sentinel_skipped": sentinel_skips,
        "outputs": output_tables,
        "package_versions": _package_versions(),
    }
    (out_path / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=_json_default) + "\n", encoding="utf-8"
    )
    return manifest
