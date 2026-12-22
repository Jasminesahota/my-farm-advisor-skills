"""CDL cropland metrics and field-level rotation summaries."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


CORN_NAMES = {"corn"}
SOY_NAMES = {"soybeans", "soybean", "soy"}


def _is_corn(name: str) -> bool:
    return name.strip().lower() in CORN_NAMES


def _is_soy(name: str) -> bool:
    return name.strip().lower() in SOY_NAMES


def compute_cdl_metrics(
    cdl_raw: pd.DataFrame, years: list[int]
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build one row per field-year with dominant crop, purity, and diversity."""
    if cdl_raw.empty:
        raise ValueError("No CDL rows loaded")

    rows: list[dict[str, Any]] = []
    for (grower, farm, field_id, year), grp in cdl_raw.groupby(
        ["grower_slug", "farm_slug", "field_id", "year"], sort=True
    ):
        pct = pd.to_numeric(grp["pct"], errors="coerce").fillna(0.0).clip(lower=0.0)
        pixels = pd.to_numeric(grp["pixel_count"], errors="coerce").fillna(0.0)
        names = grp["crop_name"].astype(str).str.strip()
        shares = pct.groupby(names, sort=True).sum()
        if shares.empty or shares.sum() <= 0:
            continue
        share_pct = shares / shares.sum() * 100.0
        dominant_crop = str(share_pct.idxmax())
        dominant_share = float(share_pct.max())
        probs = share_pct[share_pct > 0] / 100.0
        shannon = float(-(probs * np.log(probs)).sum())
        corn_pct = float(
            sum(v for k, v in share_pct.items() if _is_corn(str(k)))
        )
        soy_pct = float(sum(v for k, v in share_pct.items() if _is_soy(str(k))))
        other_pct = float(
            sum(
                v
                for k, v in share_pct.items()
                if not _is_corn(str(k)) and not _is_soy(str(k))
            )
        )
        rows.append(
            {
                "field_id": str(field_id),
                "grower_slug": str(grower),
                "farm_slug": str(farm),
                "state": str(grp["state"].iloc[0]),
                "year": int(year),
                "dominant_crop": dominant_crop,
                "dominant_crop_share_pct": dominant_share,
                "crop_richness": int((share_pct > 0).sum()),
                "shannon_diversity": shannon,
                "corn_pct": corn_pct,
                "soybean_pct": soy_pct,
                "other_pct": other_pct,
                "total_pixels": int(round(float(pixels.sum()))),
            }
        )

    field_year = pd.DataFrame(rows).sort_values(
        ["grower_slug", "field_id", "year"]
    ).reset_index(drop=True)
    info = {
        "years_loaded": sorted(int(y) for y in years),
        "field_year_rows": int(len(field_year)),
        "fields": int(field_year["field_id"].nunique()),
        "crop_names": sorted(
            cdl_raw["crop_name"].astype(str).str.strip().unique().tolist()
        ),
    }
    return field_year, info


def compute_rotation_metrics(field_year: pd.DataFrame) -> pd.DataFrame:
    """Derive per-field rotation/switch metrics from field-year crop labels."""
    rows: list[dict[str, Any]] = []
    for (grower, farm, field_id), grp in field_year.groupby(
        ["grower_slug", "farm_slug", "field_id"], sort=True
    ):
        grp = grp.sort_values("year")
        sequence = grp["dominant_crop"].astype(str).tolist()
        years = grp["year"].astype(int).tolist()
        switches = int(
            sum(1 for i in range(1, len(sequence)) if sequence[i] != sequence[i - 1])
        )
        corner_soy = sum(1 for s in sequence if _is_corn(s))
        soy_years = sum(1 for s in sequence if _is_soy(s))
        rows.append(
            {
                "field_id": str(field_id),
                "grower_slug": str(grower),
                "farm_slug": str(farm),
                "state": str(grp["state"].iloc[0]),
                "years_observed": int(len(years)),
                "year_min": int(min(years)),
                "year_max": int(max(years)),
                "dominant_sequence": " > ".join(
                    f"{y}:{s}" for y, s in zip(years, sequence)
                ),
                "corn_dominant_years": int(corner_soy),
                "soybean_dominant_years": int(soy_years),
                "other_dominant_years": int(len(sequence) - corner_soy - soy_years),
                "dominant_crop_switches": switches,
                "distinct_dominant_crops": int(len(set(sequence))),
                "mean_purity_pct": float(grp["dominant_crop_share_pct"].mean()),
                "mean_shannon_diversity": float(grp["shannon_diversity"].mean()),
                "mean_corn_pct": float(grp["corn_pct"].mean()),
                "mean_soybean_pct": float(grp["soybean_pct"].mean()),
            }
        )
    return pd.DataFrame(rows).sort_values(["grower_slug", "field_id"]).reset_index(
        drop=True
    )
