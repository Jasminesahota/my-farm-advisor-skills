"""Growing-season (Apr-Oct) rainfall and GDD summaries."""

from __future__ import annotations

from typing import Any

import pandas as pd


GROWING_SEASON_START_MONTH = 4
GROWING_SEASON_END_MONTH = 10
GDD_TMAX_CAP_C = 30.0
GDD_TMIN_FLOOR_C = 10.0
GDD_BASE_C = 10.0
WEATHER_OUTPUT_COLUMNS = [
    "field_id",
    "farm_slug",
    "year",
    "growing_season_precip_mm",
    "growing_season_gdd",
    "n_days_observed",
    "n_days_expected",
    "complete_season",
]


def expected_season_days(year: int) -> int:
    start = pd.Timestamp(year=int(year), month=GROWING_SEASON_START_MONTH, day=1)
    end = pd.Timestamp(year=int(year), month=GROWING_SEASON_END_MONTH, day=31)
    return int(len(pd.date_range(start, end, freq="D")))


def build_field_year_weather(
    weather_raw: pd.DataFrame,
    years: list[int] | None = None,
) -> pd.DataFrame:
    """Compute Apr 1-Oct 31 precipitation sum and GDD (base 10C, cap 30C)."""
    if weather_raw is None or weather_raw.empty:
        return pd.DataFrame(columns=WEATHER_OUTPUT_COLUMNS)

    w = weather_raw.copy()
    w["date"] = pd.to_datetime(w["date"], errors="coerce")
    w = w.dropna(subset=["date"])
    if w.empty:
        return pd.DataFrame(columns=WEATHER_OUTPUT_COLUMNS)
    w["year"] = w["date"].dt.year.astype(int)
    if years:
        w = w[w["year"].isin([int(y) for y in years])].copy()
    w = w[(w["date"].dt.month >= GROWING_SEASON_START_MONTH) & (w["date"].dt.month <= GROWING_SEASON_END_MONTH)].copy()
    if w.empty:
        return pd.DataFrame(columns=WEATHER_OUTPUT_COLUMNS)
    w["date"] = w["date"].dt.normalize()

    for col in ["T2M_MAX", "T2M_MIN", "PRECTOTCORR"]:
        w[col] = pd.to_numeric(w[col], errors="coerce")
        w.loc[w[col] == -999, col] = pd.NA

    tmax = pd.to_numeric(w["T2M_MAX"], errors="coerce")
    tmin = pd.to_numeric(w["T2M_MIN"], errors="coerce")
    precip = pd.to_numeric(w["PRECTOTCORR"], errors="coerce")
    tmax_adj = tmax.clip(upper=GDD_TMAX_CAP_C)
    tmin_adj = tmin.clip(lower=GDD_TMIN_FLOOR_C)
    w["gdd_daily"] = ((tmax_adj + tmin_adj) / 2.0 - GDD_BASE_C).clip(lower=0.0)
    w["precip_mm"] = precip

    rows: list[dict[str, Any]] = []
    for (field_id, farm_slug, year), grp in w.groupby(["field_id", "farm_slug", "year"], sort=True):
        n_observed = int(grp["date"].nunique())
        n_expected = expected_season_days(int(year))
        valid_days = int(grp[["T2M_MAX", "T2M_MIN", "PRECTOTCORR"]].notna().all(axis=1).sum())
        rows.append(
            {
                "field_id": str(field_id),
                "farm_slug": str(farm_slug),
                "year": int(year),
                "growing_season_precip_mm": round(float(grp["precip_mm"].sum(min_count=1)), 2)
                if grp["precip_mm"].notna().any()
                else float("nan"),
                "growing_season_gdd": round(float(grp["gdd_daily"].sum(min_count=1)), 1)
                if grp["gdd_daily"].notna().any()
                else float("nan"),
                "n_days_observed": n_observed,
                "n_days_expected": n_expected,
                "complete_season": bool(n_observed >= n_expected and valid_days == n_observed),
            }
        )

    out = pd.DataFrame(rows, columns=WEATHER_OUTPUT_COLUMNS)
    return out.sort_values(["field_id", "year"]).reset_index(drop=True)
