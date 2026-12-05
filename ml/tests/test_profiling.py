"""Unit tests for deterministic Python dataset profiling."""

import json

import pandas as pd
import pytest

from ml.profiling.profiler import compute_dataset_profile


def test_compute_dataset_profile_matches_known_fixture() -> None:
    """Profile summary and per-column statistics match hand-calculated values."""
    df = pd.DataFrame(
        {
            "id": [1, 2, 3, 4, 5, 6, 7, 8, 9, 1],
            "amount": [10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 100.0, None, 10.0],
            "segment": ["A", "A", "B", "B", "B", "C", "A", "B", None, "A"],
            "constant_col": ["x"] * 10,
            "created_at": [
                "2026-01-01",
                "2026-01-02",
                "2026-01-03",
                "2026-01-04",
                "2026-01-05",
                "2026-01-06",
                "2026-01-07",
                "2026-01-08",
                "2026-01-09",
                "2026-01-01",
            ],
        }
    )

    profile = compute_dataset_profile(df, iqr_multiplier=1.5, histogram_bins=5)
    summary = profile["summary"]
    assert summary["row_count"] == 10
    assert summary["column_count"] == 5
    # Row 0 and Row 9 are exact duplicates across all 5 columns
    assert summary["duplicate_row_count"] == 1
    assert summary["duplicate_row_pct"] == 10.0
    assert summary["total_missing_cells"] == 2
    assert summary["constant_columns"] == ["constant_col"]

    cols = {col["name"]: col for col in profile["columns"]}
    amount = cols["amount"]["numeric_stats"]
    assert cols["amount"]["missing_count"] == 1
    assert cols["amount"]["missing_pct"] == 10.0
    # Valid amounts sorted: [10, 10, 12, 14, 16, 18, 20, 22, 100] -> mean = 222/9 = 24.666667
    assert amount["mean"] == pytest.approx(222.0 / 9.0, rel=1e-5)
    assert amount["median"] == 16.0
    assert amount["min"] == 10.0
    assert amount["max"] == 100.0
    assert amount["q25"] == 12.0
    assert amount["q75"] == 20.0
    assert amount["iqr"] == 8.0
    # Upper fence = 20 + 1.5 * 8 = 32.0 -> 100.0 is 1 outlier
    assert amount["outlier_count"] == 1
    assert sum(b["count"] for b in amount["histogram"]) == 9

    seg = cols["segment"]["categorical_stats"]
    assert cols["segment"]["unique_count"] == 3
    assert seg["top_values"][0] == {"value": "A", "count": 4, "pct": 44.44}

    dt = cols["created_at"]["datetime_stats"]
    assert dt["span_days"] == 8.0
    json.dumps(profile, allow_nan=False)


def test_profile_handles_all_null_zero_variance_and_potential_id() -> None:
    """Edge cases (all-null numeric, zero-variance, unique ID) produce valid JSON."""
    df = pd.DataFrame(
        {
            "user_id": [f"U-{i}" for i in range(12)],
            "empty_num": [float("nan")] * 12,
            "flat_num": [5.0] * 12,
            "mostly_missing": [
                1.0,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ],
        }
    )
    schema_cols = [
        {"name": "empty_num", "safe_name": "empty_num", "effective_type": "numeric"},
    ]
    profile = compute_dataset_profile(df, schema_columns=schema_cols)
    assert profile["summary"]["potential_id_columns"] == ["user_id"]
    assert "empty_num" in profile["summary"]["high_missing_columns"]
    assert "mostly_missing" in profile["summary"]["high_missing_columns"]

    cols = {c["name"]: c for c in profile["columns"]}
    assert cols["empty_num"]["numeric_stats"]["mean"] is None
    assert cols["flat_num"]["numeric_stats"]["std"] == 0.0
    assert len(cols["flat_num"]["numeric_stats"]["histogram"]) == 1
    json.dumps(profile, allow_nan=False)
