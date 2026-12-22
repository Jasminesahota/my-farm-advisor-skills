"""Streamlit + Plotly grower dashboard reading prepared runtime tables."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import warnings
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402

from src.loader import default_data_root, resolve_pipeline_root  # noqa: E402


SCENE_COLUMNS = [
    "field_id",
    "date",
    "year",
    "crop",
    "mean_ndvi",
    "p95_ndvi",
    "valid_pixel_pct",
    "usable",
]
PEAK_COLUMNS = [
    "field_id",
    "year",
    "crop",
    "peak_ndvi",
    "peak_date",
    "peak_flag",
    "peak_p95_ndvi",
    "peak_valid_pixel_pct",
]
SOIL_COLUMNS = [
    "field_id",
    "dominant_soil",
    "avg_om_pct",
    "total_aws_inches",
    "avg_cec",
    "om_scaled",
    "aws_scaled",
    "cec_scaled",
    "soil_health_score",
    "rank",
]
WEATHER_COLUMNS = [
    "field_id",
    "farm_slug",
    "year",
    "growing_season_precip_mm",
    "growing_season_gdd",
    "n_days_observed",
    "n_days_expected",
    "complete_season",
]
CROP_COLUMNS = ["field_id", "farm_slug", "year", "crop", "crop_purity_pct"]
DATA_NOTES_TEXT = (
    "**Data notes:** Sentinel-2 NDVI for 2022-2025 uses the processing-baseline "
    "offset fix (`BOA_ADD_OFFSET`: subtract 1000 DN from red/NIR for baseline >= 04.00, "
    "clip negatives to 0); 2021 scenes (baseline 03.00) are unchanged. 2024 has cloud "
    "gaps; additional Jul-Aug 2024 scenes were fetched with scene cloud cover < 60%. "
    "All scenes stay in the scene table with `usable = false` below 70% valid field "
    "pixels, and peaks use only usable scenes between Jun 15 and Sep 15, with "
    "`late season` (after Aug 31) and `check with grower` (< 0.5 NDVI) flags."
)
FIELDS_COLUMNS = [
    "field_id",
    "grower_slug",
    "farm_slug",
    "area_acres",
    "area_ha_est",
    "county_name",
    "state",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--grower",
        default=os.environ.get("AG_GROWER_SLUG") or "illinois-grower",
        help="Grower slug (e.g. illinois-grower)",
    )
    parser.add_argument(
        "--data-root",
        default=str(default_data_root()),
        help="DATA_PIPELINE_DATA_ROOT",
    )
    args, _ = parser.parse_known_args(sys.argv[1:])
    return args


def safe_read_csv(path: Path, columns: list[str]) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=columns)
    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=columns)
    if df.empty and len(df.columns) == 0:
        return pd.DataFrame(columns=columns)
    return df


def load_prepared(prepared_dir: Path) -> dict[str, Any]:
    fields = safe_read_csv(prepared_dir / "fields.csv", FIELDS_COLUMNS)
    crop = safe_read_csv(prepared_dir / "field_year_crop.csv", CROP_COLUMNS)
    weather = safe_read_csv(prepared_dir / "field_year_weather.csv", WEATHER_COLUMNS)
    scenes = safe_read_csv(prepared_dir / "sentinel_scene_ndvi.csv", SCENE_COLUMNS)
    peaks = safe_read_csv(prepared_dir / "peak_ndvi.csv", PEAK_COLUMNS)
    soil = safe_read_csv(prepared_dir / "soil_health_score.csv", SOIL_COLUMNS)

    boundaries = None
    boundary_path = prepared_dir / "field_boundaries.geojson"
    if boundary_path.exists():
        try:
            boundaries = gpd.read_file(boundary_path)
            if boundaries.crs is not None:
                boundaries = boundaries.to_crs("EPSG:4326")
        except Exception:  # noqa: BLE001
            boundaries = None

    manifest: dict[str, Any] = {}
    manifest_path = prepared_dir / "manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            manifest = {}

    for df in (fields, crop, weather, scenes, peaks, soil):
        if "field_id" in df.columns:
            df["field_id"] = df["field_id"].astype(str)

    return {
        "fields": fields,
        "field_year_crop": crop,
        "field_year_weather": weather,
        "scenes": scenes,
        "peaks": peaks,
        "soil": soil,
        "boundaries": boundaries,
        "manifest": manifest,
    }


def _fmt_number(value: Any, decimals: int = 0) -> str:
    if value is None or pd.isna(value):
        return "no data"
    return f"{float(value):,.{decimals}f}"


def _fmt_metric(value: Any, decimals: int = 2) -> str:
    if value is None or pd.isna(value):
        return "no data"
    return f"{float(value):.{decimals}f}"


def _usable_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])


def _spearman(x: pd.Series, y: pd.Series) -> tuple[float, float, int]:
    frame = pd.DataFrame({"x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}).dropna()
    n = int(len(frame))
    if n < 2 or frame["x"].nunique() < 2 or frame["y"].nunique() < 2:
        return float("nan"), float("nan"), n
    try:
        rho, p = spearmanr(frame["x"], frame["y"])
        return float(rho), float(p), n
    except Exception:  # noqa: BLE001
        return float("nan"), float("nan"), n


def _avg_peak_by_field(peaks: pd.DataFrame) -> pd.Series:
    if peaks is None or peaks.empty or "peak_ndvi" not in peaks.columns:
        return pd.Series(dtype="float64")
    df = peaks.copy()
    df["peak_ndvi"] = pd.to_numeric(df["peak_ndvi"], errors="coerce")
    df = df.dropna(subset=["peak_ndvi"])
    if df.empty:
        return pd.Series(dtype="float64")
    return df.groupby("field_id")["peak_ndvi"].mean()


def _map_view(
    gdf: gpd.GeoDataFrame,
    map_width_px: float = 1000.0,
    map_height_px: float = 560.0,
    padding_fraction: float = 0.22,
) -> tuple[float, float, float, float, float]:
    """Center on all field bounds and choose a zoom that keeps them inside padded edges."""
    bounds = gdf.total_bounds
    minx, miny, maxx, maxy = [float(b) for b in bounds]
    center_lat = (miny + maxy) / 2.0
    center_lon = (minx + maxx) / 2.0
    lon_span = max(maxx - minx, 1e-5)
    lat_span = max(maxy - miny, 1e-5)

    usable_w = map_width_px * (1.0 - padding_fraction)
    usable_h = map_height_px * (1.0 - padding_fraction)
    cos_lat = max(math.cos(math.radians(center_lat)), 0.2)
    # At zoom z: longitude degrees per pixel = 360 / (256 * 2^z);
    # latitude degrees per pixel is scaled by cos(latitude).
    z_lon = math.log2((usable_w * 360.0) / (256.0 * lon_span))
    z_lat = math.log2((usable_h * 360.0 * cos_lat) / (256.0 * lat_span))
    zoom_raw = min(z_lon, z_lat)
    zoom = max(1.0, min(18.0, math.floor(zoom_raw * 4.0) / 4.0 - 0.5))
    world_px = 256.0 * (2.0 ** zoom)
    deg_per_px_lon = 360.0 / world_px
    deg_per_px_lat = deg_per_px_lon * cos_lat
    return center_lat, center_lon, zoom, deg_per_px_lon, deg_per_px_lat


def build_field_map(boundaries: gpd.GeoDataFrame, fields: pd.DataFrame) -> tuple[go.Figure, bool]:
    gdf = boundaries.copy()
    gdf["field_id"] = gdf["field_id"].astype(str)
    if "soil_health_score" in gdf.columns:
        gdf["soil_health_score"] = pd.to_numeric(gdf["soil_health_score"], errors="coerce")
    else:
        gdf["soil_health_score"] = np.nan
    has_scores = bool(gdf["soil_health_score"].notna().any())

    geo = gdf[["field_id", "geometry"]].copy()
    geojson = json.loads(geo.to_json())

    # Representative points stay inside each polygon and reduce label collisions.
    rep_points = gdf.geometry.representative_point()
    lons = [float(x) for x in rep_points.x.tolist()]
    lats = [float(y) for y in rep_points.y.tolist()]
    field_ids = gdf["field_id"].tolist()
    hover_fields = []
    for idx, row in gdf.iterrows():
        score = row.get("soil_health_score")
        hover_fields.append(
            f"{row['field_id']}<br>Soil health score: "
            f"{'no data' if pd.isna(score) else f'{float(score):.1f}'}"
        )

    fig = go.Figure()
    if has_scores:
        z_values = [
            None if pd.isna(v) else float(v) for v in gdf["soil_health_score"].tolist()
        ]
        fig.add_trace(
            go.Choroplethmap(
                geojson=geojson,
                locations=field_ids,
                z=z_values,
                featureidkey="properties.field_id",
                colorscale="YlGn",
                zmin=0,
                zmax=100,
                marker=dict(opacity=0.72, line=dict(width=0.5, color="#ffffff")),
                colorbar=dict(
                    title=dict(text="Soil health score", side="top"),
                    ticksuffix="",
                    y=0.5,
                    yanchor="middle",
                    len=0.55,
                ),
                hovertemplate="%{hovertext}<extra></extra>",
                hovertext=hover_fields,
                showscale=True,
                name="Soil health score",
            )
        )

    # Boundary outlines and labels (also drawn when soil scores are missing).
    polygon_lats: list[float | None] = []
    polygon_lons: list[float | None] = []
    for geom in gdf.geometry:
        if geom is None or geom.is_empty:
            continue
        polygons = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
        for poly in polygons:
            if getattr(poly, "geom_type", "") != "Polygon":
                continue
            coords = list(poly.exterior.coords)
            for lon, lat in coords:
                polygon_lons.append(float(lon))
                polygon_lats.append(float(lat))
            polygon_lons.append(None)
            polygon_lats.append(None)

    fig.add_trace(
        go.Scattermap(
            lat=polygon_lats,
            lon=polygon_lons,
            mode="lines",
            line=dict(width=1.6, color="#2f3b2f"),
            hoverinfo="skip",
            showlegend=False,
        )
    )

    center_lat, center_lon, zoom, deg_per_px_lon, deg_per_px_lat = _map_view(gdf)
    # White outline for readable labels: draw the label in white at small pixel
    # offsets around each representative point, then the dark label on top.
    halo_px = 1.6
    dx = halo_px * deg_per_px_lon
    dy = halo_px * deg_per_px_lat
    offsets = [
        (-dx, 0.0),
        (dx, 0.0),
        (0.0, -dy),
        (0.0, dy),
        (-dx, -dy),
        (dx, dy),
        (-dx, dy),
        (dx, -dy),
    ]
    halo_lats: list[float] = []
    halo_lons: list[float] = []
    halo_text: list[str] = []
    for field_id, lon, lat in zip(field_ids, lons, lats):
        for ox, oy in offsets:
            halo_lons.append(lon + ox)
            halo_lats.append(lat + oy)
            halo_text.append(field_id)
    fig.add_trace(
        go.Scattermap(
            lat=halo_lats,
            lon=halo_lons,
            mode="markers+text",
            text=halo_text,
            textposition="middle center",
            textfont=dict(size=11, color="#ffffff", weight="bold"),
            marker=dict(size=4, color="rgba(0,0,0,0)"),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    fig.add_trace(
        go.Scattermap(
            lat=lats,
            lon=lons,
            mode="markers+text",
            text=field_ids,
            textposition="middle center",
            textfont=dict(size=11, color="#111111", weight="bold"),
            marker=dict(size=4, color="rgba(0,0,0,0)"),
            hovertext=hover_fields,
            hoverinfo="text",
            showlegend=False,
        )
    )

    fig.update_layout(
        map={
            "style": "carto-positron",
            "fitbounds": False,
            "center": {"lat": center_lat, "lon": center_lon},
            "zoom": zoom,
        },
        margin=dict(l=0, r=0, t=0, b=0),
        height=560,
        showlegend=False,
    )
    return fig, has_scores


def build_ndvi_chart(scenes: pd.DataFrame, selected_field: str) -> go.Figure:
    df = scenes.copy()
    df["mean_ndvi"] = pd.to_numeric(df["mean_ndvi"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "mean_ndvi"])
    if selected_field != "All fields":
        df = df[df["field_id"].astype(str) == str(selected_field)]
    df = df.sort_values(["field_id", "date"])

    crop_values = sorted({str(c) for c in df.get("crop", pd.Series(dtype=str)).fillna("").tolist() if str(c)})
    palette = [
        "#1f77b4",
        "#ff7f0e",
        "#2ca02c",
        "#d62728",
        "#9467bd",
        "#8c564b",
        "#e377c2",
        "#7f7f7f",
        "#bcbd22",
        "#17becf",
    ]
    crop_colors = {crop: palette[i % len(palette)] for i, crop in enumerate(crop_values)}

    fig = go.Figure()
    if df.empty:
        return fig
    seen_crops: set[str] = set()
    seen_unusable = False
    unusable_traces: list[go.Scatter] = []
    usable_traces: list[go.Scatter] = []

    for (field_id, year, crop), grp in df.groupby(["field_id", "year", "crop"], sort=True, dropna=False):
        grp = grp.sort_values("date")
        crop_label = str(crop) if pd.notna(crop) and str(crop) else "Unknown"
        color = crop_colors.get(crop_label, "#1f77b4")
        valid_num = pd.to_numeric(grp["valid_pixel_pct"], errors="coerce")
        usable_bool = _usable_bool(grp["usable"]) & (valid_num >= 70)
        usable_grp = grp[usable_bool]
        unusable_grp = grp[~usable_bool]
        customdata = np.column_stack(
            [
                valid_num.fillna(np.nan).to_numpy(),
                grp["usable"].astype(str).to_numpy(),
            ]
        )

        if not usable_grp.empty:
            usable_idx = usable_bool[usable_bool].index
            usable_custom = customdata[grp.index.get_indexer(usable_idx)]
            usable_traces.append(
                go.Scatter(
                    x=usable_grp["date"],
                    y=usable_grp["mean_ndvi"],
                    mode="lines+markers",
                    line=dict(color=color, width=2),
                    marker=dict(color=color, size=6),
                    name=crop_label,
                    legendgroup=crop_label,
                    showlegend=crop_label not in seen_crops,
                    customdata=usable_custom,
                    hovertemplate=(
                        f"{field_id} ({int(year)})<br>"
                        "%{x|%Y-%m-%d}<br>"
                        "Field mean NDVI: %{y:.3f}<br>"
                        "Crop: " + crop_label + "<br>"
                        "Valid pixels: %{customdata[0]:.1f}%<br>"
                        "Usable: %{customdata[1]}<extra></extra>"
                    ),
                )
            )
            seen_crops.add(crop_label)

        if not unusable_grp.empty:
            unusable_idx = (~usable_bool)[~usable_bool].index
            unusable_custom = customdata[grp.index.get_indexer(unusable_idx)]
            unusable_traces.append(
                go.Scatter(
                    x=unusable_grp["date"],
                    y=unusable_grp["mean_ndvi"],
                    mode="markers",
                    marker=dict(color="#9e9e9e", opacity=0.55, size=6),
                    name="Cloudy, not used",
                    legendgroup="unusable",
                    showlegend=not seen_unusable,
                    customdata=unusable_custom,
                    hovertemplate=(
                        f"{field_id} ({int(year)})<br>"
                        "%{x|%Y-%m-%d}<br>"
                        "Field mean NDVI: %{y:.3f}<br>"
                        "cloudy, not used<br>"
                        "Valid pixels: %{customdata[0]:.1f}%<extra></extra>"
                    ),
                )
            )
            seen_unusable = True

    for trace in unusable_traces:
        fig.add_trace(trace)
    for trace in usable_traces:
        fig.add_trace(trace)

    fig.update_layout(
        xaxis=dict(title="Scene date"),
        yaxis=dict(title="Field mean NDVI", range=[-0.05, 1.0]),
        legend=dict(title="Crop / scene status"),
        margin=dict(l=10, r=10, t=20, b=10),
        height=440,
        hovermode="closest",
    )
    return fig


def build_soil_ndvi_scatter(soil: pd.DataFrame, peaks: pd.DataFrame) -> tuple[go.Figure | None, dict[str, float]]:
    stats: dict[str, float] = {
        "rho": float("nan"),
        "p": float("nan"),
        "n": 0,
        "y_floor": float("nan"),
        "y_ceil": float("nan"),
    }
    if soil is None or soil.empty or peaks is None or peaks.empty:
        return None, stats
    soil_df = soil.copy()
    soil_df["soil_health_score"] = pd.to_numeric(soil_df["soil_health_score"], errors="coerce")
    soil_df = soil_df.dropna(subset=["soil_health_score"])
    avg_peak = _avg_peak_by_field(peaks)
    if soil_df.empty or avg_peak.empty:
        return None, stats
    merged = soil_df[["field_id", "dominant_soil", "soil_health_score"]].merge(
        avg_peak.rename("avg_peak_ndvi").reset_index(), on="field_id", how="inner"
    )
    if merged.empty:
        return None, stats
    merged["dominant_soil"] = (
        merged.get("dominant_soil", pd.Series(index=merged.index, dtype=object))
        .fillna("")
        .astype(str)
        .replace("", "Unknown")
    )
    rho, p, n = _spearman(merged["soil_health_score"], merged["avg_peak_ndvi"])
    y_min = float(merged["avg_peak_ndvi"].min())
    y_max = float(merged["avg_peak_ndvi"].max())
    stats = {
        "rho": rho,
        "p": p,
        "n": n,
        "y_floor": math.floor(y_min * 100.0) / 100.0,
        "y_ceil": math.ceil(y_max * 100.0) / 100.0,
    }

    soil_values = sorted(merged["dominant_soil"].unique().tolist())
    palette = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]
    soil_colors = {soil_name: palette[i % len(palette)] for i, soil_name in enumerate(soil_values)}
    fig = go.Figure()
    for soil_name in soil_values:
        sub = merged[merged["dominant_soil"] == soil_name]
        fig.add_trace(
            go.Scatter(
                x=sub["soil_health_score"],
                y=sub["avg_peak_ndvi"],
                mode="markers+text",
                text=sub["field_id"],
                textposition="top center",
                textfont=dict(size=11),
                name=soil_name,
                legendgroup=soil_name,
                marker=dict(
                    size=10,
                    color=soil_colors[soil_name],
                    line=dict(width=1, color="#ffffff"),
                ),
                hovertemplate=(
                    "%{text}<br>Dominant soil: " + soil_name + "<br>"
                    "Soil health score: %{x:.1f}<br>"
                    "5-year average peak NDVI: %{y:.3f}<extra></extra>"
                ),
            )
        )
    fig.update_layout(
        xaxis=dict(title="Soil health score (0-100, farm-relative)"),
        yaxis=dict(title="5-year average peak NDVI"),
        legend=dict(title="Dominant soil"),
        margin=dict(l=10, r=10, t=20, b=10),
        height=420,
    )
    return fig, stats


def build_weather_charts(weather: pd.DataFrame) -> tuple[go.Figure | None, go.Figure | None]:
    if weather is None or weather.empty:
        return None, None
    w = weather.copy()
    w["year"] = pd.to_numeric(w["year"], errors="coerce")
    w["growing_season_precip_mm"] = pd.to_numeric(w["growing_season_precip_mm"], errors="coerce")
    w["growing_season_gdd"] = pd.to_numeric(w["growing_season_gdd"], errors="coerce")
    w = w.dropna(subset=["year"])
    if w.empty:
        return None, None
    by_year = (
        w.groupby(w["year"].astype(int))
        .agg(
            precip_mean=("growing_season_precip_mm", "mean"),
            gdd_mean=("growing_season_gdd", "mean"),
            n_fields=("field_id", "nunique"),
        )
        .reset_index()
        .rename(columns={"year": "year"})
    )
    if by_year["precip_mean"].isna().all() and by_year["gdd_mean"].isna().all():
        return None, None

    years = by_year["year"].astype(str).tolist()
    precip_fig = go.Figure(
        go.Bar(
            x=years,
            y=by_year["precip_mean"],
            marker_color="#4c78a8",
            text=[f"{v:.0f}" if pd.notna(v) else "" for v in by_year["precip_mean"]],
            textposition="outside",
            customdata=by_year[["n_fields"]].to_numpy(),
            hovertemplate="Year %{x}<br>Avg growing-season rainfall: %{y:.1f} mm<br>Fields: %{customdata[0]}<extra></extra>",
        )
    )
    precip_fig.update_layout(
        title="Growing-season rainfall by year",
        xaxis=dict(title="Year"),
        yaxis=dict(title="Avg Apr-Oct precipitation (mm)"),
        margin=dict(l=10, r=10, t=45, b=10),
        height=360,
    )

    gdd_fig = go.Figure(
        go.Bar(
            x=years,
            y=by_year["gdd_mean"],
            marker_color="#f58518",
            text=[f"{v:.0f}" if pd.notna(v) else "" for v in by_year["gdd_mean"]],
            textposition="outside",
            customdata=by_year[["n_fields"]].to_numpy(),
            hovertemplate="Year %{x}<br>Avg growing-season GDD: %{y:.1f}<br>Fields: %{customdata[0]}<extra></extra>",
        )
    )
    gdd_fig.update_layout(
        title="Growing-season GDD by year",
        xaxis=dict(title="Year"),
        yaxis=dict(title="Avg Apr-Oct GDD (base 10°C, cap 30°C)"),
        margin=dict(l=10, r=10, t=45, b=10),
        height=360,
    )
    return precip_fig, gdd_fig


def compute_insights(data: dict[str, Any]) -> tuple[list[str], str]:
    peaks = data["peaks"]
    soil = data["soil"]
    weather = data["field_year_weather"]
    insights: list[str] = []

    pv = peaks.copy() if peaks is not None and not peaks.empty else pd.DataFrame()
    if not pv.empty:
        pv["peak_ndvi"] = pd.to_numeric(pv.get("peak_ndvi"), errors="coerce")
        pv["year"] = pd.to_numeric(pv.get("year"), errors="coerce")
        pv["field_id"] = pv["field_id"].astype(str)
        pv = pv.dropna(subset=["peak_ndvi", "field_id", "year"]).copy()
        if "crop" not in pv.columns:
            pv["crop"] = ""
        pv["crop"] = pv["crop"].fillna("").astype(str).replace("", "Unknown")

    avg_peak = _avg_peak_by_field(peaks)

    soil_df = soil.copy() if soil is not None and not soil.empty else pd.DataFrame()
    if not soil_df.empty and "soil_health_score" in soil_df.columns:
        soil_df["soil_health_score"] = pd.to_numeric(soil_df["soil_health_score"], errors="coerce")
        soil_df["avg_cec"] = pd.to_numeric(soil_df.get("avg_cec"), errors="coerce")
        soil_valid = soil_df.dropna(subset=["soil_health_score"]).copy()
    else:
        soil_valid = pd.DataFrame()

    # Field average peak compared with same-crop fields in the same year.
    peer_diff = pd.Series(dtype="float64")
    if not pv.empty:
        diff_rows: list[dict[str, Any]] = []
        for _, grp in pv.groupby(["year", "crop"], sort=True):
            vals = grp.groupby("field_id")["peak_ndvi"].mean()
            for field_id, value in vals.items():
                others = vals.drop(index=field_id)
                if not others.empty:
                    diff_rows.append({"field_id": str(field_id), "diff": float(value - others.mean())})
        if diff_rows:
            peer_diff = pd.DataFrame(diff_rows).groupby("field_id")["diff"].mean()

    def _format_field_ranking(order: pd.Series) -> str:
        parts = []
        for field_id in order.index:
            value = float(order.loc[field_id])
            diff = peer_diff.get(str(field_id), float("nan"))
            if pd.notna(diff):
                parts.append(f"{field_id} ({value:.2f}, {float(diff):+.2f} vs same-crop peers)")
            else:
                parts.append(f"{field_id} ({value:.2f})")
        return ", ".join(parts)

    if not avg_peak.empty:
        top_peak = avg_peak.sort_values(ascending=False).head(3)
        bottom_peak = avg_peak.sort_values(ascending=True).head(3)
        insights.append(
            "**Healthiest fields (top 3 by 5-year average peak NDVI):** "
            f"{_format_field_ranking(top_peak)}. Each field is compared with fields "
            "growing the same crop in the same year."
        )
        insights.append(
            "**Fields to watch (bottom 3 by 5-year average peak NDVI):** "
            f"{_format_field_ranking(bottom_peak)}."
        )
        if not peer_diff.empty:
            diff_scale = float(peer_diff.abs().max())
            insights.append(
                f"Differences between fields are small (about ±{diff_scale:.2f} NDVI), "
                "so treat these as scouting priorities, not problems."
            )
        else:
            insights.append(
                "Differences between fields are small (about ±0.02 NDVI), so treat these as "
                "scouting priorities, not problems."
            )
    else:
        top_peak = pd.Series(dtype="float64")
        bottom_peak = pd.Series(dtype="float64")
        insights.append(
            "**Healthiest fields / fields to watch:** no peak NDVI data available for this grower."
        )

    # Weather: wettest and driest growing seasons and average peak NDVI in those years.
    weather_df = weather.copy() if weather is not None and not weather.empty else pd.DataFrame()
    if not weather_df.empty:
        weather_df["year"] = pd.to_numeric(weather_df.get("year"), errors="coerce")
        weather_df["growing_season_precip_mm"] = pd.to_numeric(
            weather_df.get("growing_season_precip_mm"), errors="coerce"
        )
        by_year_precip = (
            weather_df.dropna(subset=["year", "growing_season_precip_mm"])
            .groupby(weather_df["year"].astype(int))["growing_season_precip_mm"]
            .mean()
        )
    else:
        by_year_precip = pd.Series(dtype="float64")

    if not by_year_precip.empty:
        wettest_year = int(by_year_precip.idxmax())
        driest_year = int(by_year_precip.idxmin())
        peak_by_year = (
            pv.groupby(pv["year"].astype(int))["peak_ndvi"].mean() if not pv.empty else pd.Series(dtype="float64")
        )
        crop_mix_note = (
            " Crop mix differs by year (more corn in 2021), so year-to-year NDVI reflects "
            "crop as well as weather."
        )
        if wettest_year == driest_year:
            year_peak = peak_by_year.get(wettest_year, float("nan"))
            insights.append(
                f"**Weather:** only one growing season is available ({wettest_year}, "
                f"{float(by_year_precip.loc[wettest_year]):.0f} mm average); average peak NDVI "
                f"was {year_peak:.2f}." + crop_mix_note
            )
        else:
            wettest_peak = peak_by_year.get(wettest_year, float("nan"))
            driest_peak = peak_by_year.get(driest_year, float("nan"))
            insights.append(
                f"**Weather:** the wettest growing season was **{wettest_year}** "
                f"(average {float(by_year_precip.loc[wettest_year]):.0f} mm) and the driest "
                f"was **{driest_year}** ({float(by_year_precip.loc[driest_year]):.0f} mm). "
                f"Average peak NDVI was {wettest_peak:.2f} in {wettest_year} and "
                f"{driest_peak:.2f} in {driest_year}." + crop_mix_note
            )
    else:
        insights.append("**Weather:** no growing-season weather data available for this grower.")

    # Soil relationship and dominant-soil contrast.
    rho = float("nan")
    p_value = float("nan")
    corr_n = 0
    comparison = pd.DataFrame()
    if not soil_valid.empty and not avg_peak.empty:
        comparison = soil_valid[["field_id", "dominant_soil", "avg_cec", "soil_health_score"]].merge(
            avg_peak.rename("avg_peak_ndvi").reset_index(), on="field_id", how="inner"
        )
        if not comparison.empty:
            rho, p_value, corr_n = _spearman(
                comparison["soil_health_score"], comparison["avg_peak_ndvi"]
            )

    if np.isfinite(rho):
        if rho > 0 and np.isfinite(p_value) and p_value < 0.05:
            soil_lead = "higher Soil Health Scores went with higher NDVI on this farm"
        elif rho < 0 or (np.isfinite(p_value) and p_value >= 0.05):
            soil_lead = "the Soil Health Score did not predict crop health on this farm"
        else:
            soil_lead = "the Soil Health Score showed no clear link to crop health on this farm"
    else:
        soil_lead = "there was not enough soil and NDVI data to compare the Soil Health Score with crop health"

    if not comparison.empty:
        comp = comparison.copy()
        comp["dominant_soil"] = (
            comp.get("dominant_soil", pd.Series(index=comp.index, dtype=object))
            .fillna("")
            .astype(str)
            .replace("", "Unknown")
        )
        groups = (
            comp.groupby("dominant_soil")
            .agg(
                n_fields=("field_id", "nunique"),
                mean_score=("soil_health_score", "mean"),
                mean_cec=("avg_cec", "mean"),
                mean_peak_ndvi=("avg_peak_ndvi", "mean"),
            )
            .reset_index()
            .sort_values(["mean_score", "dominant_soil"], ascending=[False, True])
        )
        top_group = groups.iloc[0]
        top_soil = str(top_group["dominant_soil"]) or "Unspecified"
        top_label = (
            f"{top_soil} clay fields"
            if top_soil.strip().lower() == "clarence"
            else f"{top_soil}-dominant fields"
        )
        others = comp[comp["dominant_soil"] != top_group["dominant_soil"]]
        if not others.empty:
            other_score = float(others["soil_health_score"].mean())
            other_ndvi = float(others["avg_peak_ndvi"].mean())
            top_score = float(top_group["mean_score"])
            top_ndvi = float(top_group["mean_peak_ndvi"])
            if top_score > other_score and top_ndvi <= other_ndvi:
                soil_detail = (
                    f"**{top_label}** scored higher on the Soil Health Score "
                    f"(mean {top_score:.1f} vs {other_score:.1f}) but were not greener "
                    f"(5-year average peak NDVI {top_ndvi:.3f} vs {other_ndvi:.3f})."
                )
            elif top_score > other_score and top_ndvi > other_ndvi:
                soil_detail = (
                    f"**{top_label}** scored higher on the Soil Health Score "
                    f"(mean {top_score:.1f} vs {other_score:.1f}) and were also greener "
                    f"(5-year average peak NDVI {top_ndvi:.3f} vs {other_ndvi:.3f})."
                )
            else:
                soil_detail = (
                    f"**{top_label}** averaged Soil Health Score {top_score:.1f} and "
                    f"5-year peak NDVI {top_ndvi:.3f}, vs {other_score:.1f} and "
                    f"{other_ndvi:.3f} for other fields."
                )
        else:
            soil_detail = (
                f"Only one dominant soil group ({top_soil}) is represented, so there is no "
                "other soil group to compare on this farm."
            )
        insights.append(f"**Soil:** {soil_lead}; {soil_detail}")
    elif not soil_valid.empty:
        insights.append(f"**Soil:** {soil_lead}.")
    else:
        insights.append("**Soil:** no soil data available for this grower.")

    # Possible actions: 2-3 short, data-driven suggestions.
    actions: list[str] = []
    if not bottom_peak.empty:
        bottom_ids = ", ".join(str(x) for x in bottom_peak.index.tolist())
        actions.append(f"scout the **watch fields** ({bottom_ids}) first, since they trailed same-crop peers")
    if not comparison.empty:
        top_soil_name = str(comparison.groupby("dominant_soil")["soil_health_score"].mean().idxmax())
        top_action_label = (
            f"{top_soil_name} clay fields"
            if top_soil_name.strip().lower() == "clarence"
            else f"{top_soil_name}-dominant fields"
        )
        actions.append(
            f"check drainage and field conditions on **{top_action_label}**, since higher soil scores there did not translate into greener canopies"
        )
    if not pv.empty and pv["crop"].nunique() >= 1:
        actions.append(
            "compare fields within the same crop each year, since corn and soybean have "
            "different normal NDVI levels"
        )
    if actions:
        insights.append("**Possible actions:** " + "; ".join(actions) + ".")

    if np.isfinite(rho):
        details = (
            f"Details: Spearman rho = {rho:.2f}, p = {p_value:.3f}, "
            f"n = {corr_n} fields (Soil Health Score vs 5-year average peak NDVI; exploratory small sample)."
        )
    elif corr_n:
        details = f"Details: correlation not available (n = {corr_n} fields; too few or constant values)."
    else:
        details = "Details: correlation not available (no soil and/or peak NDVI data for this grower)."
    return insights, details


def main() -> None:
    args = parse_args()
    grower_slug = str(args.grower)
    st.set_page_config(page_title=f"{grower_slug} dashboard", layout="wide")

    try:
        pipeline_root = resolve_pipeline_root(args.data_root)
    except FileNotFoundError as exc:
        st.error(str(exc))
        return

    prepared_dir = pipeline_root / "dashboard" / grower_slug
    if not prepared_dir.exists():
        st.error(
            f"No prepared dashboard data found at `{prepared_dir}`. "
            "Run `python my-farm-advisor/eda/grower-dashboard/run_grower_dashboard.py "
            f"prepare --grower {grower_slug}` first."
        )
        return

    data = load_prepared(prepared_dir)
    fields = data["fields"]
    scenes = data["scenes"]
    peaks = data["peaks"]
    soil = data["soil"]
    weather = data["field_year_weather"]
    manifest = data["manifest"]

    st.title(f"Grower Dashboard - {grower_slug}")
    prepared_at = manifest.get("generated_at_utc", "")

    # KPI row
    st.header("Overview")
    field_count = len(fields)
    total_acres = pd.to_numeric(fields.get("area_acres", pd.Series(dtype=float)), errors="coerce").sum(min_count=1)
    avg_peak_value = pd.to_numeric(peaks.get("peak_ndvi", pd.Series(dtype=float)), errors="coerce").mean() if not peaks.empty else float("nan")
    avg_rain = pd.to_numeric(weather.get("growing_season_precip_mm", pd.Series(dtype=float)), errors="coerce").mean() if not weather.empty else float("nan")
    avg_soil = pd.to_numeric(soil.get("soil_health_score", pd.Series(dtype=float)), errors="coerce").mean() if not soil.empty else float("nan")

    kpi_cols = st.columns(5)
    kpi_cols[0].metric("Fields", _fmt_number(field_count, 0))
    kpi_cols[1].metric("Total acres", _fmt_number(total_acres, 1))
    kpi_cols[2].metric("Avg peak NDVI", _fmt_metric(avg_peak_value, 3))
    kpi_cols[3].metric("Avg growing-season rainfall (mm)", _fmt_metric(avg_rain, 1))
    kpi_cols[4].metric("Avg soil health score", _fmt_metric(avg_soil, 1))

    # Map
    st.header("Field map - soil health score")
    boundaries = data["boundaries"]
    if boundaries is None or boundaries.empty:
        st.info("No field boundaries available for this grower.")
    else:
        map_fig, has_scores = build_field_map(boundaries, fields)
        if not has_scores:
            st.info("No soil data available for this grower - showing field boundaries without soil colors.")
        st.plotly_chart(map_fig, width="stretch")

    # NDVI over time
    st.header("NDVI over time")
    if scenes.empty or pd.to_numeric(scenes.get("mean_ndvi", pd.Series(dtype=float)), errors="coerce").dropna().empty:
        st.info("No NDVI data available for this grower.")
    else:
        field_options = ["All fields"] + sorted(scenes["field_id"].astype(str).unique().tolist())
        default_index = 1 if len(field_options) > 1 else 0
        selected_field = st.selectbox("Field", field_options, index=default_index, key="ndvi_field_select")
        ndvi_fig = build_ndvi_chart(scenes, selected_field)
        if len(ndvi_fig.data) == 0:
            st.info("No scene field-mean NDVI values available for the selected field.")
        else:
            st.plotly_chart(ndvi_fig, width="stretch")
            st.caption(
                "Lines show usable scenes only (valid_pixel_pct >= 70%), colored by crop; "
                "faded grey markers are unusable scenes (cloudy, not used)."
            )

    # Soil vs NDVI scatter
    st.header("Soil health score vs 5-year average peak NDVI")
    scatter_fig, scatter_stats = build_soil_ndvi_scatter(soil, peaks)
    if scatter_fig is None:
        st.info("No soil health score and/or peak NDVI data available for this grower.")
    else:
        st.plotly_chart(scatter_fig, width="stretch")
        y_floor = scatter_stats.get("y_floor", float("nan"))
        y_ceil = scatter_stats.get("y_ceil", float("nan"))
        if np.isfinite(y_floor) and np.isfinite(y_ceil):
            if (y_ceil - y_floor) <= 0.1:
                st.caption(
                    f"Y-axis range is narrow; all fields are within {y_floor:.2f}–{y_ceil:.2f}."
                )
            else:
                st.caption(f"All fields are within {y_floor:.2f}–{y_ceil:.2f}.")

    # Weather
    st.header("Growing-season weather")
    precip_fig, gdd_fig = build_weather_charts(weather)
    if precip_fig is None or gdd_fig is None:
        st.info("No weather data available for this grower.")
    else:
        weather_cols = st.columns(2)
        weather_cols[0].plotly_chart(precip_fig, width="stretch")
        weather_cols[1].plotly_chart(gdd_fig, width="stretch")
        st.caption(
            "Growing season is April 1-October 31 from NASA POWER daily data. "
            "GDD = max(0, ((min(T2M_MAX, 30) + max(T2M_MIN, 10)) / 2) - 10) in °C; precipitation is PRECTOTCORR in mm."
        )

    # Soil section
    st.header("Soil health score")
    st.markdown(
        "**How the score is built:** `soil_health_score` is the equal-weight average of "
        "three metrics min-max scaled to 0-100 across this grower's fields: "
        "`avg_om_pct` (organic matter %), `total_aws_inches` (available water storage), "
        "and `avg_cec` (cation exchange capacity). A field with the lowest value for a "
        "metric gets 0 and the highest gets 100; if a metric is constant across fields "
        "it is scored 50. **The score is relative to this farm only** (100 = best field "
        "in this grower for that metric, 0 = worst); it is not an absolute soil-quality "
        "rating and values are not comparable across growers."
    )
    if soil.empty or pd.to_numeric(soil.get("soil_health_score", pd.Series(dtype=float)), errors="coerce").dropna().empty:
        st.info("No soil data available for this grower.")
    else:
        display_soil = soil.copy()
        display_soil["soil_health_score"] = pd.to_numeric(display_soil["soil_health_score"], errors="coerce")
        display_soil = display_soil.sort_values(
            ["soil_health_score", "field_id"], ascending=[False, True], na_position="last"
        )
        main_soil = display_soil[
            [
                "field_id",
                "dominant_soil",
                "avg_om_pct",
                "total_aws_inches",
                "avg_cec",
                "soil_health_score",
                "rank",
            ]
        ].rename(
            columns={
                "field_id": "Field",
                "dominant_soil": "Dominant soil",
                "avg_om_pct": "Organic matter %",
                "total_aws_inches": "Water storage (in)",
                "avg_cec": "CEC",
                "soil_health_score": "Score",
                "rank": "Rank",
            }
        )
        for col in ["Organic matter %", "Water storage (in)", "CEC", "Score"]:
            main_soil[col] = pd.to_numeric(main_soil[col], errors="coerce").round(2)
        st.dataframe(main_soil, width="stretch", hide_index=True)
        with st.expander("Scaled columns (0-100, farm-relative)"):
            scaled = display_soil[["field_id", "om_scaled", "aws_scaled", "cec_scaled"]].rename(
                columns={
                    "field_id": "Field",
                    "om_scaled": "Organic matter scaled",
                    "aws_scaled": "Water storage scaled",
                    "cec_scaled": "CEC scaled",
                }
            )
            for col in ["Organic matter scaled", "Water storage scaled", "CEC scaled"]:
                scaled[col] = pd.to_numeric(scaled[col], errors="coerce").round(2)
            st.dataframe(scaled, width="stretch", hide_index=True)

    # Insights
    st.header("Insights")
    insights, details = compute_insights(data)
    for insight in insights:
        st.markdown(f"- {insight}")
    with st.expander("Data notes", expanded=False):
        st.markdown(DATA_NOTES_TEXT)
    st.caption(details)

    st.divider()
    st.caption(
        f"Prepared data: `{prepared_dir}`"
        + (f" · prepared {prepared_at}" if prepared_at else "")
    )


if __name__ == "__main__":
    main()
