"""Growing-season weather summaries and shared-series detection."""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np
import pandas as pd

from .loader import WEATHER_COLUMNS


GROWING_SEASON_START_MONTH = 4
GROWING_SEASON_END_MONTH = 10
GDD_TMAX_CAP_C = 30.0
GDD_TMIN_FLOOR_C = 10.0
GDD_BASE_C = 10.0


def assign_weather_series(weather_raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Assign identical daily-weather fields to shared series.

    Weather values are hashed per field (dates + values) within each grower.
    This detects identical NASA POWER grid series without assuming field
    adjacency or same centroid coordinates.
    """
    if weather_raw.empty:
        raise ValueError("No weather rows loaded")

    series_rows: list[dict[str, Any]] = []
    for grower, grower_df in weather_raw.groupby("grower_slug", sort=True):
        field_digests: dict[str, str] = {}
        field_frames: dict[str, pd.DataFrame] = {}
        for field_id, fdf in grower_df.groupby("field_id", sort=True):
            ordered = fdf.sort_values("date")
            payload = pd.concat(
                [
                    ordered["date"].astype(str).reset_index(drop=True).rename("date"),
                    ordered[WEATHER_COLUMNS].round(5).reset_index(drop=True),
                ],
                axis=1,
            )
            field_digests[str(field_id)] = hashlib.sha256(
                payload.to_csv(index=False).encode("utf-8")
            ).hexdigest()[:16]
            field_frames[str(field_id)] = fdf
        digest_to_series: dict[str, str] = {}
        for idx, digest in enumerate(sorted(set(field_digests.values())), start=1):
            digest_to_series[digest] = f"{grower}:series-{idx}"
        for field_id in sorted(field_digests):
            fdf = field_frames[field_id]
            series_id = digest_to_series[field_digests[field_id]]
            series_rows.append(
                {
                    "weather_series_id": series_id,
                    "grower_slug": str(grower),
                    "state": str(fdf["state"].iloc[0]),
                    "farm_slug": str(fdf["farm_slug"].iloc[0]),
                    "field_id": field_id,
                    "lat": float(fdf["lat"].iloc[0]),
                    "lon": float(fdf["lon"].iloc[0]),
                }
            )

    mapping = pd.DataFrame(series_rows).drop_duplicates(
        ["grower_slug", "field_id"]
    ).reset_index(drop=True)
    series_fields = (
        mapping.groupby(["grower_slug", "weather_series_id"])["field_id"]
        .apply(lambda s: sorted(set(s)))
        .reset_index(name="fields")
    )
    series_fields["n_fields"] = series_fields["fields"].apply(len)
    info = {
        "unique_series_total": int(mapping["weather_series_id"].nunique()),
        "fields_total": int(len(mapping)),
        "series_by_grower": {
            str(grower): {
                "unique_series": int(grp["weather_series_id"].nunique()),
                "fields": int(len(grp)),
                "series_n_fields": {
                    str(row["weather_series_id"]): int(
                        grp["field_id"][grp["weather_series_id"] == row["weather_series_id"]].nunique()
                    )
                    for _, row in grp.drop_duplicates("weather_series_id").iterrows()
                },
            }
            for grower, grp in mapping.groupby("grower_slug")
        },
    }
    return mapping, series_fields, info


def _expected_season_dates(year: int) -> pd.DatetimeIndex:
    start = pd.Timestamp(year=year, month=GROWING_SEASON_START_MONTH, day=1)
    end = pd.Timestamp(year=year, month=GROWING_SEASON_END_MONTH, day=31)
    return pd.date_range(start, end, freq="D")


def compute_weather_metrics(
    weather_raw: pd.DataFrame,
    series_mapping: pd.DataFrame,
    years: list[int],
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Summarize Apr 1-Oct 31 weather per field-year and daily trajectories."""
    weather = weather_raw.copy()
    weather["date"] = pd.to_datetime(weather["date"])
    weather = weather[weather["date"].dt.year.isin(years)].copy()
    weather["year"] = weather["date"].dt.year.astype(int)
    weather = weather.merge(
        series_mapping[["grower_slug", "field_id", "weather_series_id"]],
        on=["grower_slug", "field_id"],
        how="left",
    )
    if weather["weather_series_id"].isna().any():
        raise ValueError("Some weather rows could not be matched to a series")

    rows: list[dict[str, Any]] = []
    seasonal_parts: list[pd.DataFrame] = []
    invalid_value_count = 0
    missing_day_cases = 0
    for (grower, farm, field_id, year), grp in weather.groupby(
        ["grower_slug", "farm_slug", "field_id", "year"], sort=True
    ):
        grp = grp.sort_values("date")
        year_int = int(year)
        season = grp[
            (grp["date"].dt.month >= GROWING_SEASON_START_MONTH)
            & (grp["date"].dt.month <= GROWING_SEASON_END_MONTH)
        ].copy()
        expected = _expected_season_dates(year_int)
        observed_dates = pd.DatetimeIndex(season["date"].dt.normalize())
        missing_dates = expected.difference(observed_dates)
        if len(missing_dates):
            missing_day_cases += 1

        numeric = season[WEATHER_COLUMNS].apply(pd.to_numeric, errors="coerce")
        invalid = numeric.isna() | numeric.eq(-999)
        bad_cells = int(invalid.sum().sum())
        invalid_value_count += bad_cells
        clean = numeric.mask(invalid)
        t2m = clean["T2M"]
        tmax = clean["T2M_MAX"]
        tmin = clean["T2M_MIN"]
        precip = clean["PRECTOTCORR"]
        tmax_adj = tmax.clip(upper=GDD_TMAX_CAP_C)
        tmin_adj = tmin.clip(lower=GDD_TMIN_FLOOR_C)
        gdd_daily = ((tmax_adj + tmin_adj) / 2.0 - GDD_BASE_C).clip(lower=0.0)

        rows.append(
            {
                "field_id": str(field_id),
                "grower_slug": str(grower),
                "farm_slug": str(farm),
                "state": str(grp["state"].iloc[0]),
                "weather_series_id": str(grp["weather_series_id"].iloc[0]),
                "year": year_int,
                "lat": float(grp["lat"].iloc[0]),
                "lon": float(grp["lon"].iloc[0]),
                "n_days_expected": int(len(expected)),
                "n_days_observed": int(len(season)),
                "n_missing_days": int(len(missing_dates)),
                "n_invalid_values": bad_cells,
                "complete_season": bool(
                    len(missing_dates) == 0 and len(season) > 0 and bad_cells == 0
                ),
                "season_gdd_c": float(gdd_daily.sum(min_count=1)),
                "season_precip_mm": float(precip.sum(min_count=1)),
                "season_mean_temp_c": float(t2m.mean()),
                "heat_days_tmax_ge30c": int((tmax >= 30.0).sum()),
                "dry_days_precip_lt1mm": int((precip < 1.0).sum()),
            }
        )

        # Trajectory rows only need one representative field per unique series.
        season_out = pd.DataFrame(
            {
                "weather_series_id": str(grp["weather_series_id"].iloc[0]),
                "grower_slug": str(grower),
                "state": str(grp["state"].iloc[0]),
                "field_id": str(field_id),
                "year": year_int,
                "date": season["date"].dt.normalize(),
                "gdd_daily_c": gdd_daily.to_numpy(dtype=float),
                "precip_mm": precip.to_numpy(dtype=float),
            }
        )
        seasonal_parts.append(season_out)

    field_year = pd.DataFrame(rows).sort_values(
        ["grower_slug", "field_id", "year"]
    ).reset_index(drop=True)

    daily = (
        pd.concat(seasonal_parts, ignore_index=True)
        if seasonal_parts
        else pd.DataFrame()
    )
    if not daily.empty:
        # Prefer first field in sorted order as representative for each series/date.
        daily = (
            daily.sort_values(["weather_series_id", "date", "field_id"])
            .drop_duplicates(["weather_series_id", "date"], keep="first")
            .sort_values(["grower_slug", "weather_series_id", "date"])
            .reset_index(drop=True)
        )
        daily["cum_gdd_c"] = daily.groupby(
            ["weather_series_id", "year"]
        )["gdd_daily_c"].cumsum()
        daily["cum_precip_mm"] = daily.groupby(
            ["weather_series_id", "year"]
        )["precip_mm"].cumsum()
        daily["day_of_season"] = (
            daily["date"] - daily.groupby(["weather_series_id", "year"])["date"].transform("min")
        ).dt.days + 1

    info = {
        "growing_season": "April 1 - October 31",
        "days_per_season_expected": int(len(_expected_season_dates(years[0]))) if years else 0,
        "field_year_rows": int(len(field_year)),
        "missing_day_cases": missing_day_cases,
        "invalid_value_count": invalid_value_count,
        "all_seasons_complete": bool(field_year["complete_season"].all()),
    }
    return field_year, daily, info
