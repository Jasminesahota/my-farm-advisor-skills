"""Discover and load canonical runtime boundaries, CDL tables, and weather data."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd


WEATHER_COLUMNS = [
    "T2M",
    "T2M_MAX",
    "T2M_MIN",
    "PRECTOTCORR",
    "ALLSKY_SFC_SW_DWN",
    "RH2M",
    "WS10M",
]


def resolve_pipeline_root(data_root: str | Path) -> Path:
    root = Path(data_root).expanduser().resolve()
    candidate = root / "data-pipeline"
    if (candidate / "growers").exists():
        return candidate
    if (root / "growers").exists():
        return root
    raise FileNotFoundError(
        f"Could not find data-pipeline/growers under {root}. "
        "Pass --data-root pointing at DATA_PIPELINE_DATA_ROOT."
    )


def farm_prefix(farm_slug: str) -> str:
    normalized = str(farm_slug).replace("-", "_")
    if normalized.endswith("_farm"):
        normalized = normalized[: -len("_farm")]
    return normalized


def load_dataset(
    data_root: str | Path,
    years: list[int],
) -> dict[str, Any]:
    pipeline_root = resolve_pipeline_root(data_root)
    growers_root = pipeline_root / "growers"
    if not growers_root.exists():
        raise FileNotFoundError(f"Growers directory not found: {growers_root}")

    boundary_frames: list[gpd.GeoDataFrame] = []
    cdl_frames: list[pd.DataFrame] = []
    weather_frames: list[pd.DataFrame] = []
    farms: list[dict[str, Any]] = []
    inputs: list[str] = []

    for grower_dir in sorted(p for p in growers_root.iterdir() if p.is_dir()):
        grower_slug = grower_dir.name
        farms_root = grower_dir / "farms"
        if not farms_root.exists():
            continue
        for farm_dir in sorted(p for p in farms_root.iterdir() if p.is_dir()):
            farm_slug = farm_dir.name
            prefix = farm_prefix(farm_slug)
            boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
            if not boundary_path.exists():
                continue

            farm_meta_path = farm_dir / "farm.json"
            farm_meta = {}
            if farm_meta_path.exists():
                import json

                farm_meta = json.loads(farm_meta_path.read_text(encoding="utf-8"))
            state = str(farm_meta.get("state", "")).strip().upper()
            farm_name = str(farm_meta.get("display_name", farm_slug))

            boundary_gdf = gpd.read_file(boundary_path)
            if boundary_gdf.crs is None:
                raise ValueError(f"Boundary file has no CRS: {boundary_path}")
            boundary_gdf = boundary_gdf.to_crs("EPSG:4326")
            boundary_gdf["grower_slug"] = grower_slug
            boundary_gdf["farm_slug"] = farm_slug
            boundary_gdf["farm_name"] = farm_name
            boundary_gdf["state"] = state
            boundary_gdf["field_id"] = boundary_gdf["field_id"].astype(str)
            boundary_frames.append(boundary_gdf)
            inputs.append(boundary_path.relative_to(pipeline_root).as_posix())

            weather_path = (
                farm_dir / "derived" / "tables" / f"{prefix}_weather_2021_2025.csv"
            )
            if not weather_path.exists():
                matches = sorted(
                    (farm_dir / "derived" / "tables").glob("*_weather_*_*.csv")
                )
                if matches:
                    weather_path = matches[0]
            if weather_path.exists():
                weather_df = pd.read_csv(weather_path, parse_dates=["date"])
                missing_cols = [
                    c
                    for c in ["field_id", "lat", "lon", "date", *WEATHER_COLUMNS]
                    if c not in weather_df.columns
                ]
                if missing_cols:
                    raise ValueError(
                        f"Weather table missing columns {missing_cols}: {weather_path}"
                    )
                weather_df["grower_slug"] = grower_slug
                weather_df["farm_slug"] = farm_slug
                weather_df["state"] = state
                weather_df["field_id"] = weather_df["field_id"].astype(str)
                weather_frames.append(weather_df)
                inputs.append(weather_path.relative_to(pipeline_root).as_posix())
            else:
                raise FileNotFoundError(f"Weather table not found for {farm_slug}")

            missing_cdl_years = []
            for year in years:
                cdl_path = farm_dir / "derived" / "tables" / f"{prefix}_{year}_cdl.csv"
                if not cdl_path.exists():
                    missing_cdl_years.append(year)
                    continue
                cdl_df = pd.read_csv(cdl_path)
                required = [
                    "field_id",
                    "year",
                    "crop_code",
                    "crop_name",
                    "pixel_count",
                    "pct",
                    "crop_source",
                ]
                missing = [c for c in required if c not in cdl_df.columns]
                if missing:
                    raise ValueError(f"CDL table missing columns {missing}: {cdl_path}")
                cdl_df["grower_slug"] = grower_slug
                cdl_df["farm_slug"] = farm_slug
                cdl_df["state"] = state
                cdl_df["field_id"] = cdl_df["field_id"].astype(str)
                cdl_frames.append(cdl_df)
                inputs.append(cdl_path.relative_to(pipeline_root).as_posix())
            if missing_cdl_years:
                raise FileNotFoundError(
                    f"Missing CDL years {missing_cdl_years} for {grower_slug}/{farm_slug}"
                )

            farms.append(
                {
                    "grower_slug": grower_slug,
                    "farm_slug": farm_slug,
                    "farm_name": farm_name,
                    "state": state,
                    "prefix": prefix,
                }
            )

    if not boundary_frames:
        raise RuntimeError(f"No farm boundary files found under {growers_root}")

    boundaries = pd.concat(boundary_frames, ignore_index=True)
    boundaries = gpd.GeoDataFrame(
        boundaries, geometry="geometry", crs=boundary_frames[0].crs
    )
    cdl_raw = (
        pd.concat(cdl_frames, ignore_index=True)
        if cdl_frames
        else pd.DataFrame()
    )
    weather_raw = (
        pd.concat(weather_frames, ignore_index=True)
        if weather_frames
        else pd.DataFrame()
    )

    states_path = (
        pipeline_root / "shared" / "geoadmin" / "l1_states" / "states_usa.geojson"
    )
    states = None
    if states_path.exists():
        states = gpd.read_file(states_path)
        inputs.append(states_path.relative_to(pipeline_root).as_posix())

    return {
        "pipeline_root": pipeline_root,
        "farms": farms,
        "boundaries": boundaries,
        "cdl_raw": cdl_raw,
        "weather_raw": weather_raw,
        "states": states,
        "inputs": sorted(set(inputs)),
    }
