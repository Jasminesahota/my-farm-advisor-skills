"""Field-boundary validation and equal-area geometry metrics."""

from __future__ import annotations

from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.validation import make_valid


def choose_analysis_crs(boundaries: gpd.GeoDataFrame) -> str:
    """Pick a single equal-area CRS suitable for all loaded fields.

    CONUS fields use NAD83 / Conus Albers (EPSG:5070). Other locations fall
    back to a local UTM zone derived from the combined centroid; UTM is
    conformal rather than equal-area, so we note that in the manifest.
    """
    wgs = boundaries.to_crs("EPSG:4326")
    minx, miny, maxx, maxy = wgs.total_bounds
    if minx >= -130 and maxx <= -60 and miny >= 20 and maxy <= 52:
        return "EPSG:5070"
    return wgs.estimate_utm_crs().to_string()


def _aspect_ratio(geom) -> float:
    rect = geom.minimum_rotated_rectangle
    if rect.is_empty or rect.geom_type != "Polygon":
        return float("nan")
    coords = list(rect.exterior.coords)
    if len(coords) < 4:
        return float("nan")
    edges = [
        np.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1])
        for i in range(3)
    ]
    short, long = min(edges[0], edges[1]), max(edges[0], edges[1])
    if short <= 0:
        return float("nan")
    return float(long / short)


def compute_geometry_metrics(
    boundaries: gpd.GeoDataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate boundaries and compute shape metrics on an equal-area copy."""
    original_crs = boundaries.crs.to_string() if boundaries.crs else None
    geom_wgs = boundaries.to_crs("EPSG:4326").copy()
    valid_mask = geom_wgs.geometry.is_valid
    invalid_count = int((~valid_mask).sum())
    if invalid_count:
        geom_wgs.loc[~valid_mask, "geometry"] = geom_wgs.loc[
            ~valid_mask, "geometry"
        ].apply(make_valid)

    analysis_crs = choose_analysis_crs(geom_wgs)
    projected = geom_wgs.to_crs(analysis_crs)
    projected["geometry"] = projected.geometry.apply(
        lambda g: g if g.is_valid else make_valid(g)
    )

    area_m2 = projected.geometry.area.to_numpy(dtype=float)
    perimeter_m = projected.geometry.length.to_numpy(dtype=float)
    compactness = np.where(
        perimeter_m > 0, 4.0 * np.pi * area_m2 / np.square(perimeter_m), np.nan
    )
    convex_hull_area = projected.geometry.convex_hull.area.to_numpy(dtype=float)
    convexity = np.where(convex_hull_area > 0, area_m2 / convex_hull_area, np.nan)
    aspect = np.array([_aspect_ratio(g) for g in projected.geometry], dtype=float)

    centroids_wgs = projected.geometry.centroid.to_crs("EPSG:4326")
    metrics = pd.DataFrame(
        {
            "field_id": geom_wgs["field_id"].astype(str).to_numpy(),
            "grower_slug": geom_wgs["grower_slug"].astype(str).to_numpy(),
            "farm_slug": geom_wgs["farm_slug"].astype(str).to_numpy(),
            "state": geom_wgs["state"].astype(str).to_numpy(),
            "county_name": (
                geom_wgs["county_name"].astype(str).to_numpy()
                if "county_name" in geom_wgs.columns
                else [""] * len(geom_wgs)
            ),
            "area_acres": area_m2 / 4046.8564224,
            "area_ha": area_m2 / 10000.0,
            "area_m2": area_m2,
            "perimeter_m": perimeter_m,
            "compactness": compactness,
            "convexity": convexity,
            "aspect_ratio": aspect,
            "centroid_lat": centroids_wgs.y.to_numpy(dtype=float),
            "centroid_lon": centroids_wgs.x.to_numpy(dtype=float),
            "geometry_valid": valid_mask.to_numpy(dtype=bool),
        }
    )
    if "area_acres" in geom_wgs.columns:
        metrics["source_area_acres"] = pd.to_numeric(
            geom_wgs["area_acres"], errors="coerce"
        ).to_numpy(dtype=float)

    # Keep the Web Mercator copy separate from equal-area calculations.
    boundaries_3857 = geom_wgs.to_crs("EPSG:3857")
    info = {
        "source_crs": original_crs,
        "analysis_crs": analysis_crs,
        "analysis_crs_is_equal_area": analysis_crs == "EPSG:5070",
        "plot_crs": "EPSG:3857",
        "feature_count": int(len(geom_wgs)),
        "invalid_geometry_count": invalid_count,
        "geometry_types": sorted(geom_wgs.geom_type.unique().tolist()),
    }
    return metrics, {"info": info, "boundaries_4326": geom_wgs, "boundaries_3857": boundaries_3857}
