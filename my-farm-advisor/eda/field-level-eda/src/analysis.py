"""Group comparisons, correlations, and weather-series summaries."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


ANALYSIS_COLUMNS = [
    "category",
    "analysis",
    "metric",
    "scope",
    "group_a",
    "group_b",
    "n_a",
    "n_b",
    "value",
    "statistic",
    "p_value",
    "effect_size",
    "notes",
]


def _peak_safe_p(p: float) -> float | None:
    if p is None or not np.isfinite(p):
        return None
    return float(p)


def build_grower_labels(dataset: dict[str, Any]) -> dict[str, str]:
    """Map grower slugs to human-readable state labels when available."""
    states = dataset.get("states")
    state_names: dict[str, str] = {}
    if states is not None and not states.empty:
        for _, row in states.iterrows():
            code = str(row.get("state_code", "")).strip().upper()
            name = str(row.get("state_name", "")).strip()
            if code and name:
                state_names[code] = name
    labels: dict[str, str] = {}
    for farm in dataset.get("farms", []):
        slug = farm["grower_slug"]
        state = str(farm.get("state", "")).strip().upper()
        if slug not in labels:
            labels[slug] = state_names.get(state, slug.replace("-", " ").title())
    return labels


def label_growers(df: pd.DataFrame, labels: dict[str, str]) -> pd.DataFrame:
    if df.empty or "grower_slug" not in df.columns:
        return df
    out = df.copy()
    out.insert(
        out.columns.get_loc("grower_slug") + 1,
        "grower",
        out["grower_slug"].map(labels).fillna(out["grower_slug"]),
    )
    return out


def grower_order(df: pd.DataFrame, labels: dict[str, str]) -> list[str]:
    slugs = df["grower_slug"].dropna().astype(str).unique().tolist()
    return sorted(slugs, key=lambda s: labels.get(s, s))


def _grower_summary_rows(
    category: str,
    df: pd.DataFrame,
    metrics: list[str],
    labels: dict[str, str],
    scope: str,
    analysis: str = "grower_summary",
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for slug in grower_order(df, labels):
        grp = df[df["grower_slug"] == slug]
        for metric in metrics:
            vals = pd.to_numeric(grp[metric], errors="coerce").dropna()
            if vals.empty:
                continue
            rows.append(
                {
                    "category": category,
                    "analysis": analysis,
                    "metric": metric,
                    "scope": scope,
                    "group_a": labels.get(slug, slug),
                    "group_b": None,
                    "n_a": int(len(vals)),
                    "n_b": None,
                    "value": float(vals.median()),
                    "statistic": "median",
                    "p_value": None,
                    "effect_size": None,
                    "notes": (
                        f"mean={vals.mean():.4g}; q1={vals.quantile(0.25):.4g}; "
                        f"q3={vals.quantile(0.75):.4g}; min={vals.min():.4g}; "
                        f"max={vals.max():.4g}"
                    ),
                }
            )
    return rows


def _kruskal_row(
    category: str,
    df: pd.DataFrame,
    metric: str,
    labels: dict[str, str],
    scope: str,
) -> dict[str, Any]:
    groups = []
    for slug in grower_order(df, labels):
        vals = pd.to_numeric(
            df.loc[df["grower_slug"] == slug, metric], errors="coerce"
        ).dropna()
        if len(vals):
            groups.append(vals.to_numpy())
    if len(groups) >= 2:
        try:
            h, p = stats.kruskal(*groups)
        except ValueError:
            h, p = np.nan, np.nan
    else:
        h, p = np.nan, np.nan
    return {
        "category": category,
        "analysis": "kruskal_wallis",
        "metric": metric,
        "scope": scope,
        "group_a": "all_growers",
        "group_b": None,
        "n_a": int(sum(len(g) for g in groups)),
        "n_b": None,
        "value": float(h) if np.isfinite(h) else None,
        "statistic": "H",
        "p_value": _peak_safe_p(p),
        "effect_size": None,
        "notes": "omnibus test across growers; small field counts",
    }


def _cliffs_delta(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) == 0 or len(b) == 0:
        return float("nan")
    comparisons = np.sign(a[:, None] - b[None, :]).astype(float)
    return float(comparisons.mean())


def _pairwise_rows(
    category: str,
    df: pd.DataFrame,
    metrics: list[str],
    labels: dict[str, str],
    focus_slug: str,
    scope: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    others = [s for s in grower_order(df, labels) if s != focus_slug]
    a_label = labels.get(focus_slug, focus_slug)
    for metric in metrics:
        a_vals = pd.to_numeric(
            df.loc[df["grower_slug"] == focus_slug, metric], errors="coerce"
        ).dropna()
        for other in others:
            b_vals = pd.to_numeric(
                df.loc[df["grower_slug"] == other, metric], errors="coerce"
            ).dropna()
            u_stat, p_val = np.nan, np.nan
            if len(a_vals) and len(b_vals):
                try:
                    res = stats.mannwhitneyu(
                        a_vals.to_numpy(), b_vals.to_numpy(), alternative="two-sided"
                    )
                    u_stat, p_val = float(res.statistic), float(res.pvalue)
                except ValueError:
                    pass
            effect = _cliffs_delta(a_vals.to_numpy(), b_vals.to_numpy())
            rows.append(
                {
                    "category": category,
                    "analysis": "mann_whitney_u",
                    "metric": metric,
                    "scope": scope,
                    "group_a": a_label,
                    "group_b": labels.get(other, other),
                    "n_a": int(len(a_vals)),
                    "n_b": int(len(b_vals)),
                    "value": float(u_stat) if np.isfinite(u_stat) else None,
                    "statistic": "Mann-Whitney U",
                    "p_value": _peak_safe_p(p_val),
                    "effect_size": float(effect) if np.isfinite(effect) else None,
                    "notes": (
                        f"median_a={a_vals.median():.4g}; median_b={b_vals.median():.4g}; "
                        "effect_size=Cliff's delta; exploratory small-n test"
                    )
                    if len(a_vals) and len(b_vals)
                    else "insufficient data",
                }
            )
    return rows


def _spearman_row(
    category: str,
    x: pd.Series,
    y: pd.Series,
    metric: str,
    scope: str,
    group_a: str,
    group_b: str | None,
    notes: str,
) -> dict[str, Any]:
    frame = pd.DataFrame({"x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}).dropna()
    if len(frame) >= 3 and frame["x"].nunique() > 1 and frame["y"].nunique() > 1:
        rho, p = stats.spearmanr(frame["x"], frame["y"])
    else:
        rho, p = np.nan, np.nan
    return {
        "category": category,
        "analysis": "spearman_correlation",
        "metric": metric,
        "scope": scope,
        "group_a": group_a,
        "group_b": group_b,
        "n_a": int(len(frame)),
        "n_b": None,
        "value": float(rho) if np.isfinite(rho) else None,
        "statistic": "Spearman rho",
        "p_value": _peak_safe_p(p),
        "effect_size": None,
        "notes": notes,
    }


def build_boundary_analysis(
    geometry: pd.DataFrame,
    labels: dict[str, str],
    focus_slug: str,
) -> pd.DataFrame:
    category = "field_boundaries"
    metrics = ["area_acres", "compactness"]
    rows: list[dict[str, Any]] = []
    rows.extend(
        _grower_summary_rows(
            category, geometry, metrics, labels, "across_fields_within_grower"
        )
    )
    for metric in metrics:
        rows.append(
            _kruskal_row(
                category, geometry, metric, labels, "across_growers"
            )
        )
    rows.extend(
        _pairwise_rows(
            category,
            geometry,
            metrics,
            labels,
            focus_slug,
            "across_growers",
        )
    )
    rows.append(
        _spearman_row(
            category,
            geometry["area_acres"],
            geometry["compactness"],
            "area_acres_vs_compactness",
            "across_fields",
            "all_growers",
            None,
            "across all fields; small n per grower",
        )
    )
    return pd.DataFrame(rows, columns=ANALYSIS_COLUMNS)


def build_cdl_analysis(
    rotation: pd.DataFrame,
    geometry: pd.DataFrame,
    labels: dict[str, str],
    focus_slug: str,
) -> pd.DataFrame:
    category = "cdl_cropland"
    merged = rotation.merge(
        geometry[
            ["field_id", "grower_slug", "area_acres", "compactness", "convexity"]
        ],
        on=["field_id", "grower_slug"],
        how="left",
        validate="one_to_one",
    )
    metrics = [
        "mean_purity_pct",
        "mean_shannon_diversity",
        "dominant_crop_switches",
        "corn_dominant_years",
        "soybean_dominant_years",
    ]
    rows: list[dict[str, Any]] = []
    rows.extend(
        _grower_summary_rows(
            category,
            merged,
            metrics,
            labels,
            "within_field_over_time",
        )
    )
    for metric in metrics:
        rows.append(
            _kruskal_row(
                category, merged, metric, labels, "across_growers"
            )
        )
    rows.extend(
        _pairwise_rows(
            category,
            merged,
            metrics,
            labels,
            focus_slug,
            "across_growers",
        )
    )
    corr_specs = [
        ("area_acres", "mean_purity_pct"),
        ("compactness", "mean_purity_pct"),
        ("area_acres", "mean_shannon_diversity"),
        ("compactness", "mean_shannon_diversity"),
    ]
    for xcol, ycol in corr_specs:
        rows.append(
            _spearman_row(
                category,
                merged[xcol],
                merged[ycol],
                f"{xcol}_vs_{ycol}",
                "across_fields",
                "all_growers",
                None,
                "links equal-area field geometry to CDL crop-pattern metrics",
            )
        )
    return pd.DataFrame(rows, columns=ANALYSIS_COLUMNS)


def build_weather_analysis(
    field_year_weather: pd.DataFrame,
    labels: dict[str, str],
    focus_slug: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return series-year deduplicated table and weather analysis rows."""
    category = "growing_season_weather"
    fyw = field_year_weather.merge(
        field_year_weather.groupby("weather_series_id")["field_id"]
        .nunique()
        .rename("series_n_fields")
        .reset_index(),
        on="weather_series_id",
        how="left",
    )
    series_year = (
        fyw.sort_values(["weather_series_id", "year", "field_id"])
        .drop_duplicates(["weather_series_id", "year"], keep="first")
        .reset_index(drop=True)
    )
    metrics = [
        "season_gdd_c",
        "season_precip_mm",
        "season_mean_temp_c",
        "heat_days_tmax_ge30c",
        "dry_days_precip_lt1mm",
    ]
    rows: list[dict[str, Any]] = []
    summary_rows = _grower_summary_rows(
        category,
        series_year,
        metrics,
        labels,
        "within_series_over_time_and_across_fields",
    )
    for row in summary_rows:
        slug_match = next(
            (slug for slug in labels if labels.get(slug) == row["group_a"]),
            None,
        )
        if slug_match is not None:
            sub = series_year[series_year["grower_slug"] == slug_match]
            n_series = int(sub["weather_series_id"].nunique())
            n_fields = int(sub.drop_duplicates("weather_series_id")["series_n_fields"].sum())
            row["notes"] = (
                f"{row['notes']}; unique_series={n_series}; fields={n_fields}; "
                f"series_years={len(sub)}"
            )
    rows.extend(summary_rows)
    # Explicit per-series summaries to expose shared weather series.
    for (slug, series_id), grp in series_year.groupby(
        ["grower_slug", "weather_series_id"], sort=True
    ):
        n_fields = int(grp["series_n_fields"].iloc[0])
        for metric in ["season_gdd_c", "season_precip_mm"]:
            vals = pd.to_numeric(grp[metric], errors="coerce").dropna()
            if vals.empty:
                continue
            rows.append(
                {
                    "category": category,
                    "analysis": "weather_series_summary",
                    "metric": metric,
                    "scope": "within_series_over_time",
                    "group_a": str(series_id),
                    "group_b": labels.get(slug, slug),
                    "n_a": int(len(vals)),
                    "n_b": None,
                    "value": float(vals.median()),
                    "statistic": "median",
                    "p_value": None,
                    "effect_size": None,
                    "notes": (
                        f"grower={labels.get(slug, slug)}; n_fields_sharing_series={n_fields}; "
                        f"n_years={len(vals)}; mean={vals.mean():.4g}"
                    ),
                }
            )
    for metric in metrics:
        rows.append(
            _kruskal_row(
                category, series_year, metric, labels, "across_growers"
            )
        )
    rows.extend(
        _pairwise_rows(
            category,
            series_year,
            metrics,
            labels,
            focus_slug,
            "across_growers",
        )
    )
    rows.append(
        _spearman_row(
            category,
            series_year["season_precip_mm"],
            series_year["season_gdd_c"],
            "season_precip_mm_vs_season_gdd_c",
            "across_series_years",
            "unique_weather_series_years",
            None,
            "unique series-year rows only; avoids pseudo-replication from shared weather",
        )
    )
    for (slug, series_id), grp in series_year.groupby(
        ["grower_slug", "weather_series_id"], sort=True
    ):
        for metric in ["season_gdd_c", "season_precip_mm"]:
            row = _spearman_row(
                category,
                grp["year"],
                grp[metric],
                f"year_vs_{metric}",
                "within_series_over_time",
                str(series_id),
                labels.get(slug, slug),
                "5-year within-series trend; descriptive only, small n",
            )
            row["analysis"] = "spearman_trend"
            rows.append(row)

    return series_year, pd.DataFrame(rows, columns=ANALYSIS_COLUMNS)
