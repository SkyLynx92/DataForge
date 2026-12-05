"""Unit tests for deterministic Python EDA charts, correlation, and sampling."""

import json

import pandas as pd
import pytest

from ml.eda.charts import compute_eda_payload


def test_eda_payload_builds_charts_correlations_and_scatter() -> None:
    """EDA builds histograms, box plots, bars, correlations, scatter, and time trend."""
    df = pd.DataFrame(
        {
            "x": [1.0, 2.0, 3.0, 4.0, 5.0],
            "y": [2.0, 4.0, 6.0, 8.0, 10.0],
            "z": [10.0, 8.0, 6.0, 4.0, 2.0],
            "region": ["north", "north", "south", "east", "west"],
            "event_date": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05"],
        }
    )
    eda = compute_eda_payload(df, histogram_bins=4, top_k=2)

    assert eda["sampled"] is False
    assert eda["total_row_count"] == 5
    assert eda["analyzed_row_count"] == 5
    assert len(eda["histograms"]) == 3
    assert len(eda["box_plots"]) == 3

    cat_bars = eda["categorical_bars"][0]["bars"]
    assert cat_bars[0]["category"] == "north"
    assert cat_bars[-1]["category"] == "Other"

    corr = eda["correlation_matrix"]
    assert corr is not None
    assert corr["columns"] == ["x", "y", "z"]
    assert corr["matrix"][0][1] == pytest.approx(1.0)
    assert corr["matrix"][0][2] == pytest.approx(-1.0)
    assert "does not imply causation" in corr["note"].lower()

    assert len(eda["scatter_plots"]) == 1
    assert eda["scatter_plots"][0]["total_valid_points"] == 5
    assert len(eda["time_trends"]) == 1
    json.dumps(eda, allow_nan=False)


def test_eda_deterministic_sampling_for_large_datasets() -> None:
    """Datasets exceeding max_rows are deterministically sampled and scatter-capped."""
    n = 250
    df = pd.DataFrame(
        {
            "a": list(range(n)),
            "b": [i * 2 for i in range(n)],
        }
    )
    eda_1 = compute_eda_payload(df, max_rows=100, scatter_sample_size=25, random_seed=42)
    eda_2 = compute_eda_payload(df, max_rows=100, scatter_sample_size=25, random_seed=42)

    assert eda_1["sampled"] is True
    assert eda_1["total_row_count"] == 250
    assert eda_1["analyzed_row_count"] == 100
    assert eda_1["scatter_plots"][0]["sampled_points"] == 25
    assert eda_1 == eda_2
    json.dumps(eda_1, allow_nan=False)
