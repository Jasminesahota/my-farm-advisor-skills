"""Load, check, align, and summarize one field-year storyline."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import rasterio


WEATHER_REQUIRED = ["date", "PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"]
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
HEAVY_RAIN_MM = 25.0
HOT_DAY_C = 30.0
COOL_NIGHT_C = 10.0
COOL_PERIOD_MIN_DAYS = 3
NDVI_DIP_THRESHOLD = -0.10
NDVI_RISE_THRESHOLD = 0.15
SPARSE_SCENE_COUNT = 5
SPARSE_SCENE_GAP_DAYS = 30


class YearError(RuntimeError):
    """A field-year cannot be loaded or rendered."""


@dataclass
class YearData:
    field_id: str
    year: int
    crop_name: str
    crop_code: str
    crop_pct: float
    grower_slug: str
    farm_slug: str
    pipeline_root: Path
    season_start: pd.Timestamp
    season_end: pd.Timestamp
    weather: pd.DataFrame
    scenes: pd.DataFrame
    crop_table: Path
    warnings: list[str] = field(default_factory=list)
    events: dict[str, Any] = field(default_factory=dict)
    captions: dict[str, str] = field(default_factory=dict)
    checks: dict[str, Any] = field(default_factory=dict)


def resolve_pipeline_root(data_root: str | Path) -> Path:
    root = Path(data_root).expanduser().resolve()
    candidate = root / "data-pipeline"
    if (candidate / "growers").exists():
        return candidate
    if (root / "growers").exists():
        return root
    raise FileNotFoundError(
        f"Could not find data-pipeline/growers under {root}. "
        "Pass --data-root pointing at the runtime data-pipeline root or its parent."
    )


def discover_field(pipeline_root: Path, field_id: str) -> dict[str, Any]:
    matches = []
    for path in sorted(pipeline_root.glob(f"growers/*/farms/*/fields/{field_id}")):
        if path.is_dir():
            matches.append(path)
    if not matches:
        raise YearError(f"Field '{field_id}' not found under {pipeline_root}/growers")
    if len(matches) > 1:
        found = ", ".join(str(p) for p in matches)
        raise YearError(f"Field '{field_id}' is ambiguous: {found}")
    field_dir = matches[0]
    farm_dir = field_dir.parents[1]
    grower_dir = farm_dir.parents[1]
    return {
        "field_dir": field_dir,
        "farm_dir": farm_dir,
        "grower_slug": grower_dir.name,
        "farm_slug": farm_dir.name,
    }


def _farm_prefix(farm_slug: str) -> str:
    prefix = farm_slug.replace("-", "_")
    if prefix.endswith("_farm"):
        prefix = prefix[: -len("_farm")]
    return prefix


def _under_root(pipeline_root: Path, value: str | Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = pipeline_root / path
    path = path.resolve()
    if not path.is_relative_to(pipeline_root):
        raise YearError(f"Input path is outside data-pipeline: {value}")
    return path


def load_crop(
    pipeline_root: Path,
    farm_dir: Path,
    field_id: str,
    year: int,
) -> dict[str, Any]:
    prefix = _farm_prefix(farm_dir.name)
    table = (
        farm_dir
        / "derived"
        / "tables"
        / f"{prefix}_cdl_2021_2025_full_composition.csv"
    )
    if not table.exists():
        matches = sorted(
            (farm_dir / "derived" / "tables").glob(
                "*_cdl_2021_2025_full_composition.csv"
            )
        )
        if matches:
            table = matches[0]
    if not table.exists():
        raise YearError(
            f"CDL composition table not found for {farm_dir.name}: {table.name}"
        )

    cdl = pd.read_csv(table, dtype={"field_id": str, "crop_code": str})
    missing = [c for c in ["field_id", "year", "crop_name", "pct"] if c not in cdl.columns]
    if missing:
        raise YearError(f"CDL table missing columns {missing}: {table}")

    rows = cdl.loc[
        cdl["field_id"].astype(str).eq(str(field_id))
        & pd.to_numeric(cdl["year"], errors="coerce").eq(int(year))
    ].copy()
    if rows.empty:
        raise YearError(
            f"CDL field-year missing for {field_id} {year} in {table.name}"
        )

    rows["crop_name"] = rows["crop_name"].astype(str).str.strip()
    rows["pct"] = pd.to_numeric(rows["pct"], errors="coerce").fillna(0.0)
    rows["pixel_count"] = pd.to_numeric(
        rows.get("pixel_count", 0), errors="coerce"
    ).fillna(0.0)
    rows = rows.loc[
        rows["crop_name"].ne("") & rows["crop_name"].str.lower().ne("nan")
    ]
    if rows.empty:
        raise YearError(f"CDL field-year has no usable crop for {field_id} {year}")

    best = rows.sort_values(["pct", "pixel_count"], ascending=False).iloc[0]
    return {
        "crop_name": str(best["crop_name"]),
        "crop_code": str(best.get("crop_code", "")),
        "pct": float(best["pct"]),
        "table": table,
    }


def load_weather(
    field_dir: Path,
    field_id: str,
    year: int,
    season_start: pd.Timestamp,
    season_end: pd.Timestamp,
    warnings: list[str],
) -> pd.DataFrame:
    path = field_dir / "weather" / "daily_weather.csv"
    if not path.exists():
        raise YearError(f"Weather file missing: {path}")
    weather = pd.read_csv(path, dtype={"field_id": str})
    missing = [c for c in WEATHER_REQUIRED if c not in weather.columns]
    if missing:
        raise YearError(f"Weather file missing required columns {missing}: {path}")
    if "field_id" in weather.columns:
        weather = weather.loc[weather["field_id"].astype(str).eq(str(field_id))].copy()

    weather["date"] = pd.to_datetime(weather["date"], errors="coerce")
    if weather["date"].isna().any():
        warnings.append("Weather has unparseable or empty dates; those rows were dropped.")
        weather = weather.loc[weather["date"].notna()].copy()

    for col in ["PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"]:
        weather[col] = pd.to_numeric(weather[col], errors="coerce")

    weather = weather.loc[
        weather["date"].between(season_start, season_end, inclusive="both")
    ].copy()
    if weather.empty:
        raise YearError(f"No weather rows inside growing season for {field_id} {year}")

    duplicate_dates = weather["date"].duplicated(keep=False)
    if duplicate_dates.any():
        n_dup = int(weather.loc[duplicate_dates, "date"].nunique())
        warnings.append(f"Weather has duplicate dates ({n_dup}); mean values were used.")
        agg = {c: "mean" for c in ["PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"]}
        weather = weather.groupby("date", as_index=False).agg(agg)

    full_index = pd.date_range(season_start, season_end, freq="D")
    weather = (
        weather.set_index("date")
        .reindex(full_index)
        .rename_axis("date")
        .reset_index()
    )
    missing_dates = weather["T2M"].isna() & weather["T2M_MAX"].isna()
    n_missing_dates = int(missing_dates.sum())
    if n_missing_dates:
        dates = weather.loc[missing_dates, "date"]
        warnings.append(
            f"Weather missing {n_missing_dates} day(s) "
            f"({dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d} range)."
        )

    for col in ["PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"]:
        n_missing = int(weather[col].isna().sum())
        if n_missing:
            warnings.append(f"Weather column {col} has {n_missing} missing value(s).")

    tmax = weather["T2M_MAX"]
    tmin = weather["T2M_MIN"]
    weather["gdd"] = np.maximum(
        0.0,
        (np.minimum(tmax, GDD_CAP_C) + np.maximum(tmin, GDD_BASE_C)) / 2.0
        - GDD_BASE_C,
    )
    weather["gdd"] = weather["gdd"].fillna(0.0)
    weather["cumulative_gdd"] = weather["gdd"].cumsum()
    return weather


def load_sentinel_scenes(
    pipeline_root: Path,
    field_dir: Path,
    year: int,
    season_start: pd.Timestamp,
    season_end: pd.Timestamp,
    warnings: list[str],
) -> pd.DataFrame:
    manifest_path = field_dir / "satellite" / "sentinel" / "manifest.json"
    if not manifest_path.exists():
        raise YearError(f"Sentinel manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    year_entry = next(
        (y for y in manifest.get("years", []) if int(y.get("year", -1)) == int(year)),
        None,
    )
    if year_entry is None or not year_entry.get("scenes"):
        raise YearError(f"Sentinel NDVI scenes missing for {year} in manifest")

    rows = []
    for scene in year_entry["scenes"]:
        scene_date = pd.Timestamp(scene.get("scene_date"))
        ndvi_rel = scene.get("ndvi_tif")
        if ndvi_rel is None:
            continue
        path = _under_root(pipeline_root, ndvi_rel)
        if not path.exists():
            warnings.append(
                f"Sentinel NDVI raster missing for {scene_date:%Y-%m-%d}: {ndvi_rel}"
            )
            continue
        with rasterio.open(path) as ds:
            arr = ds.read(1, masked=True)
            vals = np.asarray(arr.compressed(), dtype="float64")
            vals = vals[np.isfinite(vals)]
            valid_fraction = float(vals.size / arr.size) if arr.size else 0.0
            mean_ndvi = float(vals.mean()) if vals.size else float("nan")
        if not np.isfinite(mean_ndvi):
            warnings.append(
                f"Sentinel NDVI raster has no valid pixels: {path.name}"
            )
            continue
        rows.append(
            {
                "date": scene_date,
                "ndvi": mean_ndvi,
                "valid_fraction": valid_fraction,
                "cloud_cover": scene.get("cloud_cover"),
                "source": ndvi_rel,
                "in_season": bool(season_start <= scene_date <= season_end),
            }
        )

    if not rows:
        raise YearError(f"No readable Sentinel NDVI scenes for {year}")

    scenes = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    outside = scenes.loc[~scenes["in_season"], "date"]
    if not outside.empty:
        dates = ", ".join(d.strftime("%Y-%m-%d") for d in outside)
        warnings.append(
            f"{len(outside)} Sentinel scene(s) outside Apr 1-Oct 31 excluded: {dates}."
        )
    scenes = scenes.loc[scenes["in_season"]].reset_index(drop=True)
    if scenes.empty:
        raise YearError(f"No Sentinel NDVI scenes inside Apr 1-Oct 31 for {year}")

    n_scenes = len(scenes)
    gaps = scenes["date"].diff().dt.days.dropna()
    max_gap = int(gaps.max()) if not gaps.empty else 0
    if n_scenes < SPARSE_SCENE_COUNT or max_gap > SPARSE_SCENE_GAP_DAYS:
        warnings.append(
            f"NDVI sparse: {n_scenes} in-season scene(s), max gap {max_gap} days "
            f"(thresholds: <{SPARSE_SCENE_COUNT} scenes or >{SPARSE_SCENE_GAP_DAYS} days)."
        )
    return scenes


def detect_events(weather: pd.DataFrame, scenes: pd.DataFrame) -> dict[str, Any]:
    rain = weather.loc[weather["PRECTOTCORR"] >= HEAVY_RAIN_MM].copy()
    top_rain = rain.loc[rain["PRECTOTCORR"].idxmax()] if not rain.empty else None

    hot = weather.loc[weather["T2M_MAX"] >= HOT_DAY_C].copy()
    hottest = weather.loc[weather["T2M_MAX"].idxmax()] if not weather.empty else None

    cool_runs: list[dict[str, Any]] = []
    active: list[int] = []
    for idx, is_cool in enumerate(weather["T2M_MIN"].le(COOL_NIGHT_C).tolist()):
        if is_cool:
            active.append(idx)
        else:
            if len(active) >= COOL_PERIOD_MIN_DAYS:
                cool_runs.append(_cool_run(weather, active))
            active = []
    if len(active) >= COOL_PERIOD_MIN_DAYS:
        cool_runs.append(_cool_run(weather, active))
    longest_cool = (
        sorted(cool_runs, key=lambda r: (-r["days"], r["min_temp_c"]))[0]
        if cool_runs
        else None
    )

    ndvi_events = {"dip": None, "rise": None, "peak": None, "max_gap_days": 0}
    if not scenes.empty:
        peak = scenes.loc[scenes["ndvi"].idxmax()]
        ndvi_events["peak"] = {
            "date": peak["date"],
            "ndvi": float(peak["ndvi"]),
            "valid_fraction": float(peak["valid_fraction"]),
        }
        gaps = scenes["date"].diff().dt.days.dropna()
        ndvi_events["max_gap_days"] = int(gaps.max()) if not gaps.empty else 0
        changes = []
        for i in range(1, len(scenes)):
            prev = scenes.iloc[i - 1]
            cur = scenes.iloc[i]
            changes.append(
                {
                    "from_date": prev["date"],
                    "to_date": cur["date"],
                    "from_ndvi": float(prev["ndvi"]),
                    "to_ndvi": float(cur["ndvi"]),
                    "delta": float(cur["ndvi"] - prev["ndvi"]),
                    "days": int((cur["date"] - prev["date"]).days),
                }
            )
        dips = [c for c in changes if c["delta"] <= NDVI_DIP_THRESHOLD]
        rises = [c for c in changes if c["delta"] >= NDVI_RISE_THRESHOLD]
        if dips:
            ndvi_events["dip"] = min(dips, key=lambda c: c["delta"])
        if rises:
            ndvi_events["rise"] = max(rises, key=lambda c: c["delta"])
        ndvi_events["changes"] = changes

    return {
        "heavy_rain_days": int(len(rain)),
        "top_rain": (
            {
                "date": top_rain["date"],
                "mm": float(top_rain["PRECTOTCORR"]),
            }
            if top_rain is not None
            else None
        ),
        "season_precip_mm": float(weather["PRECTOTCORR"].sum()),
        "hot_days": int(len(hot)),
        "hottest": (
            {
                "date": hottest["date"],
                "tmax_c": float(hottest["T2M_MAX"]),
            }
            if hottest is not None
            else None
        ),
        "cool_periods": cool_runs,
        "longest_cool": longest_cool,
        "ndvi": ndvi_events,
        "season_gdd": float(weather["cumulative_gdd"].iloc[-1]),
        "max_temp_mean_c": float(weather["T2M"].max()),
        "min_temp_mean_c": float(weather["T2M"].min()),
    }


def _cool_run(weather: pd.DataFrame, indices: list[int]) -> dict[str, Any]:
    subset = weather.iloc[indices]
    return {
        "start": subset["date"].iloc[0],
        "end": subset["date"].iloc[-1],
        "days": int(len(subset)),
        "min_temp_c": float(subset["T2M_MIN"].min()),
    }


def _fmt_date(value: Any) -> str:
    ts = pd.Timestamp(value)
    return ts.strftime("%b %-d")


def generate_captions(data: YearData) -> dict[str, str]:
    e = data.events
    crop = data.crop_name
    ndvi = e["ndvi"]
    parts = [f"{crop} · {len(data.scenes)} Sentinel scene(s)"]
    if ndvi.get("peak"):
        parts.append(
            f"peak mean NDVI {ndvi['peak']['ndvi']:.3f} on {_fmt_date(ndvi['peak']['date'])}"
        )
    if ndvi.get("rise"):
        r = ndvi["rise"]
        parts.append(
            f"largest rise +{r['delta']:.3f} "
            f"({_fmt_date(r['from_date'])} to {_fmt_date(r['to_date'])}, {r['days']} d)"
        )
    if ndvi.get("dip"):
        d = ndvi["dip"]
        parts.append(
            f"largest drop {d['delta']:.3f} "
            f"({_fmt_date(d['from_date'])} to {_fmt_date(d['to_date'])}, {d['days']} d)"
        )
    if len(data.scenes) < SPARSE_SCENE_COUNT or ndvi.get("max_gap_days", 0) > SPARSE_SCENE_GAP_DAYS:
        parts.append(f"sparse interval: max gap {ndvi.get('max_gap_days', 0)} d")
    ndvi_caption = "; ".join(parts) + "."

    rain = e["top_rain"]
    if rain:
        rain_text = (
            f"Season total {e['season_precip_mm']:.1f} mm; "
            f"{e['heavy_rain_days']} heavy-rain day(s) >= {HEAVY_RAIN_MM:.0f} mm; "
            f"largest {rain['mm']:.1f} mm on {_fmt_date(rain['date'])}."
        )
    else:
        rain_text = (
            f"Season total {e['season_precip_mm']:.1f} mm; "
            f"no days >= {HEAVY_RAIN_MM:.0f} mm."
        )

    hottest = e["hottest"]
    temp_parts = [
        f"{crop}",
        f"{e['hot_days']} day(s) with max >= {HOT_DAY_C:.0f}°C",
    ]
    if hottest:
        temp_parts.append(
            f"hottest {hottest['tmax_c']:.1f}°C on {_fmt_date(hottest['date'])}"
        )
    if e["longest_cool"]:
        c = e["longest_cool"]
        temp_parts.append(
            f"longest cool period {c['days']} d "
            f"({_fmt_date(c['start'])} to {_fmt_date(c['end'])}, "
            f"min {c['min_temp_c']:.1f}°C)"
        )
    temp_caption = "; ".join(temp_parts) + "."

    gdd_caption = (
        f"{crop} · Cumulative GDD {e['season_gdd']:.0f} °C·day through "
        f"{data.season_end:%b %-d} "
        f"(base {GDD_BASE_C:.0f}°C, cap {GDD_CAP_C:.0f}°C; "
        f"daily GDD = max(0, (min(Tmax, {GDD_CAP_C:.0f}) + "
        f"max(Tmin, {GDD_BASE_C:.0f}))/2 - {GDD_BASE_C:.0f}))."
    )

    return {
        "ndvi": ndvi_caption,
        "precipitation": f"{crop} · {rain_text}",
        "temperature": temp_caption,
        "gdd": gdd_caption,
    }


def load_year(
    data_root: str | Path,
    field_id: str,
    year: int,
    season_start_month: int = 4,
    season_start_day: int = 1,
    season_end_month: int = 10,
    season_end_day: int = 31,
) -> YearData:
    pipeline_root = resolve_pipeline_root(data_root)
    info = discover_field(pipeline_root, field_id)
    field_dir = info["field_dir"]
    farm_dir = info["farm_dir"]
    season_start = pd.Timestamp(year=year, month=season_start_month, day=season_start_day)
    season_end = pd.Timestamp(year=year, month=season_end_month, day=season_end_day)
    warnings: list[str] = []

    crop = load_crop(pipeline_root, farm_dir, field_id, year)
    weather = load_weather(
        field_dir, field_id, year, season_start, season_end, warnings
    )
    scenes = load_sentinel_scenes(
        pipeline_root, field_dir, year, season_start, season_end, warnings
    )
    events = detect_events(weather, scenes)

    data = YearData(
        field_id=field_id,
        year=year,
        crop_name=crop["crop_name"],
        crop_code=crop["crop_code"],
        crop_pct=crop["pct"],
        grower_slug=info["grower_slug"],
        farm_slug=info["farm_slug"],
        pipeline_root=pipeline_root,
        season_start=season_start,
        season_end=season_end,
        weather=weather,
        scenes=scenes,
        crop_table=crop["table"],
        warnings=warnings,
        events=events,
    )
    data.captions = generate_captions(data)
    data.checks = {
        "season_days_expected": int((season_end - season_start).days + 1),
        "weather_rows": int(len(weather)),
        "weather_missing_days": int(
            (weather["T2M"].isna() & weather["T2M_MAX"].isna()).sum()
        ),
        "ndvi_in_season_scenes": int(len(scenes)),
        "ndvi_max_gap_days": int(events["ndvi"].get("max_gap_days", 0)),
        "ndvi_mean_valid_fraction": (
            float(scenes["valid_fraction"].mean()) if len(scenes) else None
        ),
    }
    return data
