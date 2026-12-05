"""Deterministic EDA chart aggregations, correlations, and safe sampling."""

import math
from typing import Any

import numpy as np
import pandas as pd

from ml.datasets.io import infer_schema


def _safe_float(value: Any, *, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, digits)


def _resolve_effective_types(
    df: pd.DataFrame,
    schema_columns: list[dict[str, Any]] | None,
) -> list[tuple[str, str]]:
    inferred = infer_schema(df)
    overrides: dict[str, str] = {}
    if schema_columns:
        for item in schema_columns:
            if isinstance(item, dict) and "name" in item and "effective_type" in item:
                overrides[str(item["name"])] = str(item["effective_type"])

    resolved: list[tuple[str, str]] = []
    for col in inferred["columns"]:
        name = str(col["name"])
        eff = overrides.get(name, str(col["effective_type"]))
        resolved.append((name, eff))
    return resolved


def _build_histogram_chart(col_name: str, clean: pd.Series, bins: int) -> dict[str, Any]:
    arr = clean.to_numpy(dtype=float)
    min_val = float(np.min(arr))
    max_val = float(np.max(arr))
    if min_val == max_val:
        return {
            "column": col_name,
            "bins": [
                {
                    "label": f"{round(min_val, 3)}",
                    "bin_start": round(min_val, 6),
                    "bin_end": round(max_val, 6),
                    "count": int(len(arr)),
                }
            ],
        }

    counts, edges = np.histogram(arr, bins=min(bins, max(len(arr), 1)))
    bin_items: list[dict[str, Any]] = []
    for idx, cnt in enumerate(counts):
        start = round(float(edges[idx]), 4)
        end = round(float(edges[idx + 1]), 4)
        bin_items.append(
            {
                "label": f"{start:.2f}–{end:.2f}",
                "bin_start": start,
                "bin_end": end,
                "count": int(cnt),
            }
        )
    return {"column": col_name, "bins": bin_items}


def _build_box_plot(col_name: str, clean: pd.Series) -> dict[str, Any]:
    q25 = float(clean.quantile(0.25))
    median = float(clean.quantile(0.50))
    q75 = float(clean.quantile(0.75))
    iqr = q75 - q25
    lower_fence = q25 - 1.5 * iqr
    upper_fence = q75 + 1.5 * iqr
    non_outliers = clean[(clean >= lower_fence) & (clean <= upper_fence)]
    whisker_low = float(non_outliers.min()) if not non_outliers.empty else float(clean.min())
    whisker_high = float(non_outliers.max()) if not non_outliers.empty else float(clean.max())
    outlier_count = int(((clean < lower_fence) | (clean > upper_fence)).sum())

    return {
        "column": col_name,
        "min": _safe_float(clean.min()),
        "whisker_low": _safe_float(whisker_low),
        "q25": _safe_float(q25),
        "median": _safe_float(median),
        "q75": _safe_float(q75),
        "whisker_high": _safe_float(whisker_high),
        "max": _safe_float(clean.max()),
        "outlier_count": outlier_count,
    }


def _build_categorical_bars(col_name: str, series: pd.Series, top_k: int) -> dict[str, Any]:
    non_null = series.dropna()
    if non_null.empty:
        return {"column": col_name, "unique_count": 0, "bars": []}

    str_series = non_null.astype(str)
    counts = str_series.value_counts()
    total = int(len(str_series))
    top_counts = counts.iloc[:top_k]
    bars = [
        {
            "category": str(cat),
            "count": int(cnt),
            "pct": round((float(cnt) / float(total)) * 100.0, 2),
        }
        for cat, cnt in top_counts.items()
    ]
    remainder = int(total - int(top_counts.sum()))
    if remainder > 0:
        bars.append(
            {
                "category": "Other",
                "count": remainder,
                "pct": round((float(remainder) / float(total)) * 100.0, 2),
            }
        )
    return {
        "column": col_name,
        "unique_count": int(str_series.nunique()),
        "bars": bars,
    }


def _build_correlation_matrix(
    numeric_df: pd.DataFrame,
) -> tuple[dict[str, Any] | None, tuple[str, str] | None]:
    if numeric_df.shape[1] < 2:
        return None, None

    corr = numeric_df.corr(method="pearson")
    cols = [str(c) for c in corr.columns]
    matrix: list[list[float | None]] = []
    top_pairs: list[dict[str, Any]] = []

    for i, col_x in enumerate(cols):
        row_vals: list[float | None] = []
        for j, col_y in enumerate(cols):
            val = _safe_float(corr.iloc[i, j], digits=4)
            row_vals.append(val)
            if j > i and val is not None:
                top_pairs.append({"x": col_x, "y": col_y, "correlation": val})
        matrix.append(row_vals)

    top_pairs.sort(key=lambda item: abs(float(item["correlation"])), reverse=True)
    default_pair: tuple[str, str] | None = (
        (str(top_pairs[0]["x"]), str(top_pairs[0]["y"])) if top_pairs else (cols[0], cols[1])
    )
    payload = {
        "columns": cols,
        "matrix": matrix,
        "top_pairs": top_pairs[:10],
        "note": "Correlation measures linear association only and does not imply causation.",
    }
    return payload, default_pair


def _build_scatter_plot(
    numeric_df: pd.DataFrame,
    x_col: str,
    y_col: str,
    *,
    sample_size: int,
    random_seed: int,
) -> dict[str, Any] | None:
    if x_col not in numeric_df.columns or y_col not in numeric_df.columns:
        return None
    pair_df = numeric_df[[x_col, y_col]].dropna()
    total_valid = int(len(pair_df))
    if total_valid == 0:
        return {
            "x_column": x_col,
            "y_column": y_col,
            "total_valid_points": 0,
            "sampled_points": 0,
            "points": [],
        }

    if total_valid > sample_size:
        pair_df = pair_df.sample(n=sample_size, random_state=random_seed)

    points = [
        {"x": _safe_float(row[0], digits=6), "y": _safe_float(row[1], digits=6)}
        for row in pair_df.itertuples(index=False, name=None)
    ]
    return {
        "x_column": x_col,
        "y_column": y_col,
        "total_valid_points": total_valid,
        "sampled_points": len(points),
        "points": points,
    }


def _build_time_trend(
    df: pd.DataFrame,
    datetime_col: str,
    numeric_col: str | None,
) -> dict[str, Any] | None:
    parsed = pd.to_datetime(df[datetime_col], errors="coerce", format="mixed")
    valid_mask = parsed.notna()
    if int(valid_mask.sum()) == 0:
        return None

    temp = pd.DataFrame({"dt": parsed[valid_mask]})
    if numeric_col is not None:
        temp["val"] = pd.to_numeric(df.loc[valid_mask, numeric_col], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )

    span_days = (temp["dt"].max() - temp["dt"].min()).total_seconds() / 86400.0
    freq = "ME" if span_days > 90 else "D"
    granularity = "month" if freq == "ME" else "day"
    temp["period"] = temp["dt"].dt.to_period("M" if freq == "ME" else "D").astype(str)

    grouped = temp.groupby("period", sort=True)
    points: list[dict[str, Any]] = []
    for period, group in list(grouped)[:60]:
        mean_val = _safe_float(group["val"].mean()) if "val" in group else None
        points.append(
            {
                "period": str(period),
                "count": int(len(group)),
                "mean_value": mean_val,
            }
        )

    return {
        "datetime_column": datetime_col,
        "value_column": numeric_col,
        "granularity": granularity,
        "points": points,
    }


def compute_eda_payload(
    df: pd.DataFrame,
    *,
    schema_columns: list[dict[str, Any]] | None = None,
    max_rows: int = 200_000,
    scatter_sample_size: int = 1_000,
    histogram_bins: int = 15,
    top_k: int = 12,
    random_seed: int = 42,
    selected_x: str | None = None,
    selected_y: str | None = None,
) -> dict[str, Any]:
    """Build deterministic EDA chart payloads with sampling for large datasets."""
    total_row_count = int(len(df))
    sampled = total_row_count > max_rows
    work_df = df.sample(n=max_rows, random_state=random_seed) if sampled else df
    analyzed_row_count = int(len(work_df))

    col_types = _resolve_effective_types(work_df, schema_columns)
    numeric_cols = [name for name, ctype in col_types if ctype == "numeric"]
    categorical_cols = [name for name, ctype in col_types if ctype in ("categorical", "boolean")]
    datetime_cols = [name for name, ctype in col_types if ctype == "datetime"]

    numeric_frame_dict: dict[str, pd.Series] = {}
    histograms: list[dict[str, Any]] = []
    box_plots: list[dict[str, Any]] = []

    for col_name in numeric_cols[:15]:
        cleaned = pd.to_numeric(work_df[col_name], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )
        numeric_frame_dict[col_name] = cleaned
        non_null = cleaned.dropna()
        if not non_null.empty and len(histograms) < 12:
            histograms.append(_build_histogram_chart(col_name, non_null, bins=histogram_bins))
            box_plots.append(_build_box_plot(col_name, non_null))

    numeric_df = pd.DataFrame(numeric_frame_dict) if numeric_frame_dict else pd.DataFrame()
    categorical_bars = [
        _build_categorical_bars(col_name, work_df[col_name], top_k=top_k)
        for col_name in categorical_cols[:12]
    ]

    correlation_matrix, default_pair = _build_correlation_matrix(numeric_df)

    scatter_plots: list[dict[str, Any]] = []
    if (
        selected_x
        and selected_y
        and selected_x in numeric_df.columns
        and selected_y in numeric_df.columns
    ):
        scatter = _build_scatter_plot(
            numeric_df,
            selected_x,
            selected_y,
            sample_size=scatter_sample_size,
            random_seed=random_seed,
        )
        if scatter is not None:
            scatter_plots.append(scatter)
    elif default_pair is not None:
        scatter = _build_scatter_plot(
            numeric_df,
            default_pair[0],
            default_pair[1],
            sample_size=scatter_sample_size,
            random_seed=random_seed,
        )
        if scatter is not None:
            scatter_plots.append(scatter)

    time_trends: list[dict[str, Any]] = []
    if datetime_cols:
        first_num = numeric_cols[0] if numeric_cols else None
        trend = _build_time_trend(work_df, datetime_cols[0], first_num)
        if trend is not None:
            time_trends.append(trend)

    return {
        "total_row_count": total_row_count,
        "analyzed_row_count": analyzed_row_count,
        "sampled": sampled,
        "numeric_columns": numeric_cols,
        "categorical_columns": categorical_cols,
        "datetime_columns": datetime_cols,
        "histograms": histograms,
        "box_plots": box_plots,
        "categorical_bars": categorical_bars,
        "correlation_matrix": correlation_matrix,
        "scatter_plots": scatter_plots,
        "time_trends": time_trends,
    }
