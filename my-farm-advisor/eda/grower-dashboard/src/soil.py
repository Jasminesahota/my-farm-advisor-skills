"""Farm-relative Soil Health Score (equal-weight min-max of OM, AWS, CEC)."""

from __future__ import annotations

import numpy as np
import pandas as pd


SOIL_SCORE_COLUMNS = [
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
METRIC_COLUMNS = ["avg_om_pct", "total_aws_inches", "avg_cec"]
SCALED_COLUMNS = {
    "avg_om_pct": "om_scaled",
    "total_aws_inches": "aws_scaled",
    "avg_cec": "cec_scaled",
}


def _minmax_0_100(values: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(values, errors="coerce")
    valid = numeric.dropna()
    if valid.empty:
        return pd.Series(np.nan, index=values.index, dtype="float64")
    lo = float(valid.min())
    hi = float(valid.max())
    if hi <= lo:
        return numeric.where(numeric.isna(), 50.0)
    return (numeric - lo) / (hi - lo) * 100.0


def build_soil_health_score(
    soil_df: pd.DataFrame,
    fields: pd.DataFrame | pd.Series,
) -> pd.DataFrame:
    """Build soil health table across all grower fields; rows with no soil stay blank."""
    if fields is None:
        field_ids: list[str] = []
    elif isinstance(fields, pd.DataFrame):
        field_ids = fields["field_id"].astype(str).tolist() if "field_id" in fields.columns else []
    else:
        field_ids = [str(x) for x in fields.tolist()]
    field_ids = sorted(dict.fromkeys(field_ids))

    if soil_df is None or soil_df.empty:
        return pd.DataFrame(columns=SOIL_SCORE_COLUMNS)

    soil = soil_df.copy()
    soil["field_id"] = soil["field_id"].astype(str)
    soil = soil.drop_duplicates("field_id", keep="first")
    soil["dominant_soil"] = soil.get("dominant_soil", "").fillna("").astype(str)
    for col in METRIC_COLUMNS:
        if col not in soil.columns:
            soil[col] = np.nan
        soil[col] = pd.to_numeric(soil[col], errors="coerce")

    all_ids = sorted(set(field_ids) | set(soil["field_id"].unique()))
    base = pd.DataFrame({"field_id": all_ids})
    merged = base.merge(
        soil[["field_id", "dominant_soil", *METRIC_COLUMNS]], on="field_id", how="left"
    )
    merged["dominant_soil"] = merged["dominant_soil"].fillna("").astype(str)

    for metric, scaled_col in SCALED_COLUMNS.items():
        merged[scaled_col] = _minmax_0_100(merged[metric]).round(2)

    scaled_cols = list(SCALED_COLUMNS.values())
    raw_score = merged[scaled_cols].mean(axis=1, skipna=False)
    merged["soil_health_score"] = raw_score.round(1)
    rank = raw_score.rank(ascending=False, method="min")
    merged["rank"] = rank.astype("Int64")
    merged = merged[SOIL_SCORE_COLUMNS]
    return merged.sort_values(["soil_health_score", "field_id"], ascending=[False, True], na_position="last").reset_index(drop=True)
