"""Unit tests for Milestone 4 leak-free scikit-learn preprocessing pipelines."""

import numpy as np
import pandas as pd
import pytest

from ml.preprocessing import (
    IQRClipper,
    PreprocessingConfig,
    PreprocessingValidationError,
    build_cleaned_dataframe,
    build_preprocessing_pipeline,
    preview_preprocessing_pipeline,
)


def _sample_dataframe() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10],
            "age": [20.0, 22.0, 24.0, 26.0, 28.0, 30.0, 32.0, 34.0, np.nan, 1000.0, 1000.0],
            "income": [100.0, 110.0, 120.0, 130.0, 140.0, 150.0, 160.0, 170.0, 180.0, 190.0, 190.0],
            "city": ["NYC", "LA", "NYC", "SF", "LA", None, "NYC", "LA", "SF", "Austin", "Austin"],
            "const_col": [1.0] * 11,
            "purchased": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 1],
        }
    )


def test_preview_never_mutates_input_and_is_reproducible() -> None:
    """Ensure preview leaves input dataframe unchanged and reproduces identically."""
    original = _sample_dataframe()
    snapshot = original.copy(deep=True)
    config = PreprocessingConfig(
        target_column="purchased",
        drop_columns=["id"],
        drop_duplicates=True,
        numeric_imputation="median",
        numeric_scaling="standard",
        categorical_imputation="most_frequent",
        categorical_encoding="onehot",
        outlier_method="iqr_clip",
        outlier_iqr_multiplier=1.5,
        variance_threshold=0.0,
        test_size=0.2,
        random_seed=42,
    )

    first = preview_preprocessing_pipeline(original, config)
    second = preview_preprocessing_pipeline(original, config)

    pd.testing.assert_frame_equal(original, snapshot)
    assert first == second
    assert first["summary"]["fitted_on_train_only"] is True
    assert first["summary"]["duplicates_removed"] == 1
    assert "const_col" not in first["output_columns"]
    assert len(first["train_preview_rows"]) == first["summary"]["train_rows"]
    assert len(first["test_preview_rows"]) == first["summary"]["test_rows"]


def test_leakage_prevention_extreme_test_values_and_unseen_categories() -> None:
    """Confirm scalers, imputers, encoders, and clippers fit solely on training rows."""
    config = PreprocessingConfig(
        target_column="y",
        numeric_imputation="median",
        numeric_scaling="standard",
        categorical_imputation="most_frequent",
        categorical_encoding="onehot",
        outlier_method="iqr_clip",
        outlier_iqr_multiplier=1.5,
    )
    pipe = build_preprocessing_pipeline(["x"], ["cat"], config)
    train_df = pd.DataFrame({"x": [10.0, 12.0, 14.0, 16.0], "cat": ["A", "B", "A", "B"]})
    test_clean = pd.DataFrame({"x": [13.0, 15.0], "cat": ["A", "UNSEEN_CAT"]})
    test_extreme = pd.DataFrame({"x": [13.0, 1_000_000.0], "cat": ["A", "UNSEEN_CAT"]})

    train_out_1 = pipe.fit_transform(train_df)
    test_out_1 = pipe.transform(test_clean)

    pipe2 = build_preprocessing_pipeline(["x"], ["cat"], config)
    train_out_2 = pipe2.fit_transform(train_df)
    test_out_2 = pipe2.transform(test_extreme)

    # Row 0 of test and all training rows must match bit-for-bit regardless of row 1 extreme outlier
    np.testing.assert_allclose(train_out_1, train_out_2)
    np.testing.assert_allclose(test_out_1[0], test_out_2[0])
    # Unseen category in one-hot encoding yields all-zero indicator columns without raising
    assert np.all(test_out_1[1, 1:] == 0.0)


def test_iqr_clipper_and_train_only_outlier_drop() -> None:
    """Verify IQRClipper clips out-of-range values and iqr_drop_train spares test rows."""
    clipper = IQRClipper(multiplier=1.5)
    train_arr = np.array([[10.0], [11.0], [12.0], [13.0]])
    clipper.fit(train_arr)
    clipped = clipper.transform(np.array([[11.5], [500.0], [-200.0]]))
    assert clipped[0, 0] == pytest.approx(11.5)
    assert clipped[1, 0] == pytest.approx(clipper.upper_bounds_[0])
    assert clipped[2, 0] == pytest.approx(clipper.lower_bounds_[0])

    df = pd.DataFrame(
        {
            "val": [10.0, 10.5, 11.0, 11.5, 12.0, 12.5, 13.0, 13.5, 1000.0, 2000.0],
            "grp": ["g1", "g2"] * 5,
            "target": [0, 1] * 5,
        }
    )
    config = PreprocessingConfig(
        target_column="target",
        outlier_method="iqr_drop_train",
        outlier_iqr_multiplier=1.5,
        test_size=0.2,
        random_seed=42,
    )
    res = preview_preprocessing_pipeline(df, config)
    # Test split stays at 20% of 10 = 2 rows even when train outliers are removed.
    assert res["summary"]["test_rows"] == 2
    assert res["summary"]["train_outliers_removed"] >= 1


def test_ordinal_encoding_missing_policy_and_validation_errors() -> None:
    """Verify ordinal encoding unknown handling, missing row policy, and error codes."""
    df = pd.DataFrame(
        {
            "num": [1.0, 2.0, np.nan, 4.0, 5.0, 6.0, 7.0, 8.0],
            "cat": ["a", "b", "a", None, "b", "a", "b", "a"],
            "y": [1, 0, np.nan, 1, 0, 1, 0, 1],
        }
    )
    cfg = PreprocessingConfig(
        target_column="y",
        missing_row_policy="drop_target_only",
        categorical_encoding="ordinal",
        categorical_imputation="constant",
        categorical_fill_value="unknown",
        numeric_scaling="robust",
    )
    out = preview_preprocessing_pipeline(df, cfg)
    assert out["summary"]["missing_rows_removed"] == 1
    assert out["summary"]["rows_after_cleaning"] == 7

    with pytest.raises(PreprocessingValidationError) as exc_info:
        preview_preprocessing_pipeline(df, PreprocessingConfig(target_column="does_not_exist"))
    assert exc_info.value.code == "COLUMN_NOT_FOUND"

    with pytest.raises(ValueError):
        PreprocessingConfig(target_column="y", drop_columns=["y"])


def test_high_cardinality_onehot_caps_features_and_previews_sparse() -> None:
    """High-cardinality categorical columns are capped to at most 25 one-hot features."""
    emails = [f"user_{i}@example.com" for i in range(500)] + [
        "vip@example.com",
        "team@example.com",
        "support@example.com",
    ] * 10
    n = len(emails)
    df = pd.DataFrame(
        {
            "age": np.linspace(20.0, 65.0, n),
            "email": emails,
            "purchased": [i % 2 for i in range(n)],
        }
    )
    cfg = PreprocessingConfig(
        target_column="purchased",
        numeric_imputation="median",
        numeric_scaling="standard",
        categorical_imputation="most_frequent",
        categorical_encoding="onehot",
        test_size=0.2,
        random_seed=42,
    )

    pipe = build_preprocessing_pipeline(["age"], ["email"], cfg)
    transformed = pipe.fit_transform(df[["age", "email"]])
    # 1 numeric column + at most 25 one-hot columns
    assert transformed.shape[1] <= 26

    preview = preview_preprocessing_pipeline(df, cfg)
    assert preview["summary"]["output_feature_count"] <= 26
    assert len(preview["output_columns"]) == preview["summary"]["output_feature_count"]
    assert len(preview["train_preview_rows"]) == 25


def test_build_cleaned_dataframe_preserves_columns_and_cleans_in_place() -> None:
    """Cleaned DataFrame preserves human-readable column names without scaling/encoding."""
    df = pd.DataFrame(
        {
            "id": [1, 2, 3, 4, 5, 5, 6],
            "age": [20.0, 22.0, np.nan, 24.0, 26.0, 26.0, 500.0],
            "city": ["NYC", "LA", "NYC", None, "SF", "SF", "LA"],
            "joined_at": [
                "2026-01-01",
                "2026-01-02",
                "2026-01-03",
                "2026-01-04",
                "2026-01-05",
                "2026-01-05",
                "2026-01-06",
            ],
            "target": [0, 1, 0, 1, 0, 0, 1],
        }
    )

    clip_cfg = PreprocessingConfig(
        target_column="target",
        drop_columns=["id"],
        drop_duplicates=True,
        numeric_imputation="median",
        numeric_scaling="standard",
        categorical_imputation="most_frequent",
        categorical_encoding="onehot",
        outlier_method="iqr_clip",
        outlier_iqr_multiplier=1.5,
    )
    cleaned = build_cleaned_dataframe(df, clip_cfg)
    assert list(cleaned.columns) == ["age", "city", "joined_at", "target"]
    assert len(cleaned) == 6
    assert cleaned["age"].isna().sum() == 0
    assert cleaned["city"].isna().sum() == 0
    # Preserves raw-scale values (not z-scored) and clips outlier below 500.0
    assert float(cleaned["age"].max()) < 500.0
    assert float(cleaned["age"].min()) == pytest.approx(20.0)
    assert "city_NYC" not in cleaned.columns

    drop_cfg = PreprocessingConfig(
        target_column="target",
        selected_features=["age", "city"],
        drop_duplicates=True,
        numeric_imputation="constant",
        numeric_fill_value=-1.0,
        categorical_imputation="constant",
        categorical_fill_value="unknown",
        outlier_method="iqr_drop_train",
        outlier_iqr_multiplier=1.5,
    )
    dropped = build_cleaned_dataframe(df, drop_cfg)
    assert list(dropped.columns) == ["age", "city", "target"]
    assert len(dropped) == 5
    assert -1.0 in dropped["age"].tolist()
    assert "unknown" in dropped["city"].tolist()
