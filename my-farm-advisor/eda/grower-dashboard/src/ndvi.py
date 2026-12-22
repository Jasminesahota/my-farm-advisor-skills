"""Sentinel-2 scene NDVI statistics and peak NDVI selection."""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from shapely.geometry import mapping


SCENE_OUTPUT_COLUMNS = [
    "field_id",
    "date",
    "year",
    "crop",
    "mean_ndvi",
    "p95_ndvi",
    "valid_pixel_pct",
    "usable",
]
PEAK_OUTPUT_COLUMNS = [
    "field_id",
    "year",
    "crop",
    "peak_ndvi",
    "peak_date",
    "peak_flag",
    "peak_p95_ndvi",
    "peak_valid_pixel_pct",
]
USABLE_MIN_VALID_PIXEL_PCT = 70.0
PEAK_START_MMDD = "06-15"
PEAK_END_MMDD = "09-15"
LATE_SEASON_MMDD = "08-31"
LOW_PEAK_NDVI = 0.5


def usable_mask(values: pd.Series) -> pd.Series:
    return values.astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])


def _resolve_relative(pipeline_root: Path, raw_path: str) -> Path | None:
    p = Path(raw_path)
    if p.is_absolute():
        return p if p.exists() else None
    candidates = [pipeline_root / p, pipeline_root.parent / p]
    for cand in candidates:
        if cand.exists():
            return cand
    return None


def build_scene_table(
    fields: gpd.GeoDataFrame,
    pipeline_root: Path,
    grower_slug: str,
    crop_lookup: dict[tuple[str, int], str],
) -> tuple[pd.DataFrame, list[str], list[str]]:
    """Compute field-level NDVI stats from Sentinel manifests and NDVI rasters."""
    rows: list[dict[str, Any]] = []
    inputs: list[str] = []
    skipped: list[str] = []
    if fields is None or fields.empty:
        return pd.DataFrame(columns=SCENE_OUTPUT_COLUMNS), inputs, skipped

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for _, field_row in fields.iterrows():
            field_id = str(field_row["field_id"])
            farm_slug = str(field_row["farm_slug"])
            geom_4326 = field_row.geometry
            manifest_path = (
                pipeline_root
                / "growers"
                / grower_slug
                / "farms"
                / farm_slug
                / "fields"
                / field_id
                / "satellite"
                / "sentinel"
                / "manifest.json"
            )
            if not manifest_path.exists():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                skipped.append(f"{field_id}: unreadable Sentinel manifest")
                continue
            inputs.append(
                manifest_path.relative_to(pipeline_root).as_posix()
                if manifest_path.is_relative_to(pipeline_root)
                else str(manifest_path)
            )
            for year_entry in manifest.get("years", []):
                year = int(year_entry.get("year", 0))
                for scene in year_entry.get("scenes", []):
                    raw_ndvi = scene.get("ndvi_tif")
                    if not raw_ndvi:
                        continue
                    ndvi_path = _resolve_relative(pipeline_root, str(raw_ndvi))
                    if ndvi_path is None:
                        skipped.append(f"{field_id}: missing NDVI raster {raw_ndvi}")
                        continue
                    scene_date = str(
                        scene.get("scene_date")
                        or scene.get("date")
                        or Path(str(raw_ndvi)).stem
                    )
                    try:
                        with rasterio.open(ndvi_path) as src:
                            arr = src.read(1, masked=True).astype("float64")
                            geom = gpd.GeoSeries([geom_4326], crs="EPSG:4326").to_crs(src.crs).iloc[0]
                            inside = geometry_mask(
                                [mapping(geom)],
                                out_shape=(src.height, src.width),
                                transform=src.transform,
                                invert=True,
                            )
                    except Exception as exc:  # noqa: BLE001
                        skipped.append(f"{field_id}: failed reading {raw_ndvi} ({exc})")
                        continue
                    data = np.asarray(arr.data, dtype=float)
                    mask = np.ma.getmaskarray(arr)
                    valid_mask = (
                        inside
                        & (~mask)
                        & np.isfinite(data)
                        & (data >= -1.0)
                        & (data <= 1.0)
                    )
                    total_inside = int(inside.sum())
                    n_valid = int(valid_mask.sum())
                    if total_inside > 0 and n_valid > 0:
                        vals = data[valid_mask]
                        mean_ndvi = float(vals.mean())
                        p95_ndvi = float(np.percentile(vals, 95))
                        valid_pct = 100.0 * n_valid / total_inside
                    else:
                        mean_ndvi = float("nan")
                        p95_ndvi = float("nan")
                        valid_pct = 100.0 * n_valid / total_inside if total_inside else float("nan")
                    rows.append(
                        {
                            "field_id": field_id,
                            "date": scene_date,
                            "year": year,
                            "crop": str(crop_lookup.get((field_id, year), scene.get("crop", ""))),
                            "mean_ndvi": round(mean_ndvi, 6) if np.isfinite(mean_ndvi) else float("nan"),
                            "p95_ndvi": round(p95_ndvi, 6) if np.isfinite(p95_ndvi) else float("nan"),
                            "valid_pixel_pct": round(valid_pct, 2) if np.isfinite(valid_pct) else float("nan"),
                            "usable": "true"
                            if np.isfinite(valid_pct) and valid_pct >= USABLE_MIN_VALID_PIXEL_PCT
                            else "false",
                        }
                    )

    if not rows:
        return pd.DataFrame(columns=SCENE_OUTPUT_COLUMNS), sorted(set(inputs)), skipped
    scene_df = pd.DataFrame(rows, columns=SCENE_OUTPUT_COLUMNS)
    scene_df = scene_df.sort_values(["field_id", "date"]).reset_index(drop=True)
    return scene_df, sorted(set(inputs)), skipped


def peak_flag_for(date_str: str, peak_ndvi: float) -> str:
    flags: list[str] = []
    mmdd = str(date_str)[5:10]
    if mmdd > LATE_SEASON_MMDD:
        flags.append("late season")
    if pd.notna(peak_ndvi) and float(peak_ndvi) < LOW_PEAK_NDVI:
        flags.append("check with grower")
    return "; ".join(flags)


def build_peak_table(
    scene_df: pd.DataFrame,
    crop_lookup: dict[tuple[str, int], str],
) -> pd.DataFrame:
    """Select max field-mean NDVI from usable Jun 15-Sep 15 scenes per field-year."""
    if scene_df is None or scene_df.empty:
        return pd.DataFrame(columns=PEAK_OUTPUT_COLUMNS)

    df = scene_df.copy()
    df["date"] = df["date"].astype(str)
    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
    df["mean_ndvi"] = pd.to_numeric(df["mean_ndvi"], errors="coerce")
    df["usable_bool"] = usable_mask(df["usable"])
    df["mmdd"] = df["date"].str.slice(5, 10)
    df = df[df["year"].notna()].copy()
    if df.empty:
        return pd.DataFrame(columns=PEAK_OUTPUT_COLUMNS)
    years = sorted(int(y) for y in df["year"].dropna().unique())
    fields = sorted(df["field_id"].astype(str).unique())
    eligible = df[
        df["usable_bool"]
        & (df["mmdd"] >= PEAK_START_MMDD)
        & (df["mmdd"] <= PEAK_END_MMDD)
        & df["mean_ndvi"].notna()
    ].copy()

    positions = {fid: idx for idx, fid in enumerate(fields)}
    rows: list[dict[str, Any]] = []
    for field_id in fields:
        for year in years:
            crop = str(crop_lookup.get((field_id, int(year)), ""))
            sub = eligible[(eligible["field_id"].astype(str) == field_id) & (eligible["year"] == year)]
            if sub.empty:
                rows.append(
                    {
                        "field_id": field_id,
                        "year": int(year),
                        "crop": crop,
                        "peak_ndvi": float("nan"),
                        "peak_date": "",
                        "peak_flag": "no reliable peak",
                        "peak_p95_ndvi": float("nan"),
                        "peak_valid_pixel_pct": float("nan"),
                    }
                )
                continue
            best = sub.sort_values(["mean_ndvi", "date"], ascending=[False, True]).iloc[0]
            peak_value = float(best["mean_ndvi"])
            peak_date = str(best["date"])
            flag = peak_flag_for(peak_date, peak_value)
            rows.append(
                {
                    "field_id": field_id,
                    "year": int(year),
                    "crop": crop or str(best.get("crop", "")),
                    "peak_ndvi": round(peak_value, 6),
                    "peak_date": peak_date,
                    "peak_flag": flag,
                    "peak_p95_ndvi": round(float(best["p95_ndvi"]), 6)
                    if pd.notna(best.get("p95_ndvi"))
                    else float("nan"),
                    "peak_valid_pixel_pct": round(float(best["valid_pixel_pct"]), 2)
                    if pd.notna(best.get("valid_pixel_pct"))
                    else float("nan"),
                }
            )
    out = pd.DataFrame(rows, columns=PEAK_OUTPUT_COLUMNS)
    return out.sort_values(["field_id", "year"]).reset_index(drop=True)
