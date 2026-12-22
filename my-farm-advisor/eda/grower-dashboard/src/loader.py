"""Discover and load runtime inputs for a single grower dashboard."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterable

import geopandas as gpd
import pandas as pd


WEATHER_REQUIRED_COLUMNS = ["field_id", "date", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"]
SOIL_REQUIRED_COLUMNS = ["avg_om_pct", "total_aws_inches", "avg_cec", "dominant_soil"]
SOIL_OUTPUT_COLUMNS = [
    "field_id",
    "dominant_soil",
    "avg_om_pct",
    "total_aws_inches",
    "avg_cec",
]


def default_data_root() -> Path:
    env = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if env:
        return Path(env).expanduser()
    return Path.home() / "my-farm-advisor-runtime"


def resolve_pipeline_root(data_root: str | Path | None = None) -> Path:
    root = Path(data_root or default_data_root()).expanduser().resolve()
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


def discover_grower(pipeline_root: Path, grower_slug: str) -> dict[str, Any]:
    grower_dir = pipeline_root / "growers" / grower_slug
    if not grower_dir.exists():
        available = sorted(
            p.name for p in (pipeline_root / "growers").iterdir() if p.is_dir()
        )
        raise FileNotFoundError(
            f"Grower '{grower_slug}' not found under {pipeline_root / 'growers'}. "
            f"Available growers: {', '.join(available) or 'none'}"
        )
    farms_root = grower_dir / "farms"
    if not farms_root.exists():
        raise FileNotFoundError(f"No farms directory for grower '{grower_slug}': {farms_root}")
    farm_dirs = sorted(p for p in farms_root.iterdir() if p.is_dir())
    if not farm_dirs:
        raise FileNotFoundError(f"No farm folders for grower '{grower_slug}': {farms_root}")
    return {"grower_dir": grower_dir, "farms_root": farms_root, "farm_dirs": farm_dirs}


def _rel(path: Path, pipeline_root: Path) -> str:
    try:
        return path.relative_to(pipeline_root).as_posix()
    except ValueError:
        return str(path)


def load_fields(pipeline_root: Path, grower_slug: str, farm_dirs: Iterable[Path]) -> tuple[gpd.GeoDataFrame, list[str], list[dict[str, Any]]]:
    """Load grower field boundaries/acreage from farm or per-field GeoJSON."""
    boundary_frames: list[gpd.GeoDataFrame] = []
    inputs: list[str] = []
    farms: list[dict[str, Any]] = []

    for farm_dir in farm_dirs:
        farm_slug = farm_dir.name
        farm_meta_path = farm_dir / "farm.json"
        farm_meta: dict[str, Any] = {}
        if farm_meta_path.exists():
            farm_meta = json.loads(farm_meta_path.read_text(encoding="utf-8"))

        boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
        gdf: gpd.GeoDataFrame | None = None
        if boundary_path.exists():
            gdf = gpd.read_file(boundary_path)
            inputs.append(_rel(boundary_path, pipeline_root))
        else:
            parts: list[gpd.GeoDataFrame] = []
            for field_dir in sorted((farm_dir / "fields").glob("*")):
                p = field_dir / "boundary" / "field_boundary.geojson"
                if p.exists():
                    part = gpd.read_file(p)
                    if "field_id" not in part.columns:
                        part["field_id"] = field_dir.name
                    parts.append(part)
                    inputs.append(_rel(p, pipeline_root))
            if parts:
                gdf = gpd.concat(parts, ignore_index=True)
                gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=parts[0].crs)
        if gdf is None or gdf.empty:
            continue

        if gdf.crs is None:
            gdf = gdf.set_crs("EPSG:4326")
        gdf = gdf.to_crs("EPSG:4326")
        if "field_id" not in gdf.columns:
            raise ValueError(f"Boundary file missing field_id column: {boundary_path}")
        gdf["field_id"] = gdf["field_id"].astype(str)
        if "area_acres" in gdf.columns:
            gdf["area_acres"] = pd.to_numeric(gdf["area_acres"], errors="coerce")
        else:
            gdf["area_acres"] = float("nan")
        if "area_ha_est" in gdf.columns:
            gdf["area_ha_est"] = pd.to_numeric(gdf["area_ha_est"], errors="coerce")
        else:
            gdf["area_ha_est"] = float("nan")
        missing_area = gdf["area_acres"].isna()
        if missing_area.any():
            for idx in gdf.index[missing_area]:
                geom = gdf.at[idx, "geometry"]
                if geom is None or geom.is_empty:
                    continue
                try:
                    utm = gdf.estimate_utm_crs()
                    area_m2 = gpd.GeoSeries([geom], crs="EPSG:4326").to_crs(utm).area.iloc[0]
                    gdf.at[idx, "area_acres"] = round(float(area_m2) / 4046.8564224, 1)
                    if pd.isna(gdf.at[idx, "area_ha_est"]):
                        gdf.at[idx, "area_ha_est"] = round(float(area_m2) / 10000.0, 1)
                except Exception:  # noqa: BLE001
                    continue

        gdf["grower_slug"] = grower_slug
        gdf["farm_slug"] = farm_slug
        if "state" not in gdf.columns:
            gdf["state"] = str(farm_meta.get("state", "")).strip().upper()
        if "farm_name" not in gdf.columns:
            gdf["farm_name"] = str(farm_meta.get("display_name", farm_slug))
        boundary_frames.append(gdf)
        farms.append(
            {
                "grower_slug": grower_slug,
                "farm_slug": farm_slug,
                "farm_name": str(farm_meta.get("display_name", farm_slug)),
                "state": str(farm_meta.get("state", "")).strip().upper(),
                "prefix": farm_prefix(farm_slug),
            }
        )

    if not boundary_frames:
        raise RuntimeError(f"No field boundary files found for grower '{grower_slug}'")

    fields = gpd.GeoDataFrame(
        pd.concat(boundary_frames, ignore_index=True),
        geometry="geometry",
        crs="EPSG:4326",
    )
    fields = fields.sort_values(["farm_slug", "field_id"]).reset_index(drop=True)
    return fields, sorted(set(inputs)), farms


def load_cdl(
    pipeline_root: Path,
    grower_slug: str,
    farms: list[dict[str, Any]],
    years: list[int],
) -> tuple[pd.DataFrame, list[str], list[int]]:
    """Load CDL tables and derive one dominant-crop row per field-year."""
    frames: list[pd.DataFrame] = []
    inputs: list[str] = []
    found_years: set[int] = set()

    for farm in farms:
        farm_dir = pipeline_root / "growers" / grower_slug / "farms" / farm["farm_slug"]
        tables_dir = farm_dir / "derived" / "tables"
        prefix = farm["prefix"]
        if not tables_dir.exists():
            continue
        for year in years:
            exact = tables_dir / f"{prefix}_{year}_cdl.csv"
            matches = [exact] if exact.exists() else sorted(tables_dir.glob(f"*_{year}_cdl.csv"))
            if not matches:
                continue
            cdl_path = matches[0]
            if not cdl_path.exists():
                continue
            raw = pd.read_csv(cdl_path)
            if raw.empty:
                continue
            if "field_id" not in raw.columns or "crop_name" not in raw.columns:
                continue
            raw["field_id"] = raw["field_id"].astype(str)
            raw["year"] = year
            raw["farm_slug"] = farm["farm_slug"]
            if "pct" in raw.columns:
                raw["_share"] = pd.to_numeric(raw["pct"], errors="coerce")
            elif "pixel_count" in raw.columns:
                raw["_share"] = pd.to_numeric(raw["pixel_count"], errors="coerce")
            else:
                raw["_share"] = 0.0
            raw["_share"] = raw["_share"].fillna(-1.0)
            frames.append(raw)
            inputs.append(_rel(cdl_path, pipeline_root))
            found_years.add(year)

    if not frames:
        return (
            pd.DataFrame(
                columns=["field_id", "farm_slug", "year", "crop", "crop_purity_pct"]
            ),
            sorted(set(inputs)),
            [],
        )

    all_cdl = pd.concat(frames, ignore_index=True)
    rows: list[dict[str, Any]] = []
    for (field_id, year), grp in all_cdl.groupby(["field_id", "year"], sort=True):
        top = grp.sort_values("_share", ascending=False).iloc[0]
        rows.append(
            {
                "field_id": str(field_id),
                "farm_slug": str(top.get("farm_slug", "")),
                "year": int(year),
                "crop": str(top["crop_name"]),
                "crop_purity_pct": round(float(top["_share"]), 2)
                if pd.notna(top["_share"])
                else float("nan"),
            }
        )
    field_year_crop = pd.DataFrame(rows).sort_values(["field_id", "year"]).reset_index(drop=True)
    return field_year_crop, sorted(set(inputs)), sorted(found_years)


def discover_cdl_years(pipeline_root: Path, grower_slug: str, farms: list[dict[str, Any]]) -> list[int]:
    years: set[int] = set()
    for farm in farms:
        tables_dir = (
            pipeline_root / "growers" / grower_slug / "farms" / farm["farm_slug"] / "derived" / "tables"
        )
        if not tables_dir.exists():
            continue
        for p in tables_dir.glob("*_cdl.csv"):
            stem = p.stem
            parts = stem.split("_")
            if len(parts) >= 2 and parts[-2].isdigit() and len(parts[-2]) == 4:
                years.add(int(parts[-2]))
    return sorted(years)


def load_weather_raw(
    pipeline_root: Path,
    grower_slug: str,
    farms: list[dict[str, Any]],
) -> tuple[pd.DataFrame, list[str]]:
    """Load farm daily NASA POWER weather, falling back to per-field files."""
    frames: list[pd.DataFrame] = []
    inputs: list[str] = []

    for farm in farms:
        farm_dir = pipeline_root / "growers" / grower_slug / "farms" / farm["farm_slug"]
        prefix = farm["prefix"]
        tables_dir = farm_dir / "derived" / "tables"
        weather_paths: list[Path] = []
        if tables_dir.exists():
            exact_candidates = sorted(tables_dir.glob(f"{prefix}_weather_*.csv"))
            if exact_candidates:
                weather_paths = [exact_candidates[0]]
            else:
                weather_paths = sorted(tables_dir.glob("*_weather_*.csv"))[:1]
        if not weather_paths:
            weather_paths = sorted(farm_dir.glob("fields/*/weather/daily_weather.csv"))

        for wp in weather_paths:
            df = pd.read_csv(wp)
            missing = [c for c in WEATHER_REQUIRED_COLUMNS if c not in df.columns]
            if missing:
                continue
            df["field_id"] = df["field_id"].astype(str)
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df["farm_slug"] = farm["farm_slug"]
            frames.append(df)
            inputs.append(_rel(wp, pipeline_root))

    if not frames:
        return pd.DataFrame(columns=[*WEATHER_REQUIRED_COLUMNS, "farm_slug"]), sorted(set(inputs))
    raw = pd.concat(frames, ignore_index=True)
    return raw, sorted(set(inputs))


def load_soil_summary(
    pipeline_root: Path,
    grower_slug: str,
    farms: list[dict[str, Any]],
    fields: gpd.GeoDataFrame,
) -> tuple[pd.DataFrame, list[str]]:
    """Load ssurgo_summary.csv per field, with farm table fallback."""
    per_field: list[pd.DataFrame] = []
    inputs: list[str] = []
    seen_files: set[Path] = set()

    for farm in farms:
        farm_dir = pipeline_root / "growers" / grower_slug / "farms" / farm["farm_slug"]
        for field_id in fields.loc[fields["farm_slug"] == farm["farm_slug"], "field_id"].astype(str):
            path = farm_dir / "fields" / field_id / "soil" / "ssurgo_summary.csv"
            if not path.exists() or path in seen_files:
                continue
            seen_files.add(path)
            try:
                df = pd.read_csv(path)
            except pd.errors.EmptyDataError:
                continue
            if df.empty:
                continue
            missing = [c for c in SOIL_REQUIRED_COLUMNS if c not in df.columns]
            if missing:
                continue
            row = df.iloc[[0]].copy()
            row["field_id"] = field_id
            per_field.append(row)
            inputs.append(_rel(path, pipeline_root))

    frames: list[pd.DataFrame] = per_field
    have_fields = set()
    if per_field:
        have_fields = set(pd.concat(per_field, ignore_index=True)["field_id"].astype(str))

    for farm in farms:
        farm_dir = pipeline_root / "growers" / grower_slug / "farms" / farm["farm_slug"]
        tables_dir = farm_dir / "derived" / "tables"
        if not tables_dir.exists():
            continue
        candidates = sorted(tables_dir.glob(f"{farm['prefix']}_ssurgo_summary.csv"))
        if not candidates:
            candidates = sorted(tables_dir.glob("*_ssurgo_summary.csv"))[:1]
        for path in candidates:
            if path in seen_files or not path.exists():
                continue
            seen_files.add(path)
            try:
                df = pd.read_csv(path)
            except pd.errors.EmptyDataError:
                continue
            if df.empty or "field_id" not in df.columns:
                continue
            missing = [c for c in SOIL_REQUIRED_COLUMNS if c not in df.columns]
            if missing:
                continue
            df["field_id"] = df["field_id"].astype(str)
            df = df[~df["field_id"].isin(have_fields)].copy()
            if not df.empty:
                frames.append(df)
                inputs.append(_rel(path, pipeline_root))
                have_fields.update(df["field_id"].astype(str))

    if not frames:
        return pd.DataFrame(columns=SOIL_OUTPUT_COLUMNS), sorted(set(inputs))

    soil = pd.concat(frames, ignore_index=True)
    for col in ["avg_om_pct", "total_aws_inches", "avg_cec"]:
        soil[col] = pd.to_numeric(soil[col], errors="coerce")
    soil["dominant_soil"] = soil["dominant_soil"].fillna("").astype(str)
    soil["field_id"] = soil["field_id"].astype(str)
    soil = soil.drop_duplicates("field_id", keep="first").reset_index(drop=True)
    return soil[SOIL_OUTPUT_COLUMNS], sorted(set(inputs))
