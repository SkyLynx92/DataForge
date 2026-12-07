"""Unit tests for Milestone 5 ML training, evaluation, leakage, and reproducibility."""

import io

import joblib
import numpy as np
import pandas as pd
import pytest

from ml.evaluation import evaluate_classification, evaluate_regression
from ml.preprocessing import PreprocessingConfig
from ml.training import (
    TrainingConfig,
    TrainingValidationError,
    inspect_target_column,
    train_and_evaluate,
)


def _classification_df() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    n = 40
    x1 = rng.normal(0.0, 1.0, size=n)
    x2 = np.where(x1 > 0, rng.normal(2.0, 0.5, size=n), rng.normal(-2.0, 0.5, size=n))
    city = np.where(np.arange(n) % 2 == 0, "NYC", "LA")
    target = np.where(x1 + 0.5 * x2 > 0, "yes", "no")
    df = pd.DataFrame({"x1": x1, "x2": x2, "city": city, "purchased": target})
    df.loc[3, "x1"] = np.nan
    df.loc[5, "city"] = None
    df.loc[7, "purchased"] = None
    return df


def _regression_df() -> pd.DataFrame:
    x1 = np.linspace(1.0, 20.0, num=30)
    x2 = (np.arange(30) % 3).astype(float)
    cat = ["A", "B", "C"] * 10
    y = 3.0 * x1 - 2.0 * x2 + 10.0
    return pd.DataFrame({"x1": x1, "x2": x2, "group": cat, "price": y})


def test_classification_training_reproducibility_immutability_and_artifact() -> None:
    """Verify leak-free classification training, baseline inclusion, and joblib artifact."""
    df = _classification_df()
    snapshot = df.copy(deep=True)
    cfg = TrainingConfig(
        task_type="classification",
        target_column="purchased",
        models=["logistic_regression", "random_forest_classifier"],
        test_size=0.25,
        random_seed=42,
        stratify=True,
        preprocessing=PreprocessingConfig(
            numeric_imputation="median",
            numeric_scaling="standard",
            categorical_imputation="most_frequent",
            categorical_encoding="onehot",
        ),
    )

    metrics_1, artifact_1 = train_and_evaluate(df, cfg)
    metrics_2, _ = train_and_evaluate(df, cfg)

    pd.testing.assert_frame_equal(df, snapshot)
    assert metrics_1 == metrics_2
    assert metrics_1["split"]["fitted_on_train_only"] is True
    assert metrics_1["baseline_model_name"] == "dummy_classifier"
    model_names = [m["model_name"] for m in metrics_1["models"]]
    assert "dummy_classifier" in model_names
    assert "logistic_regression" in model_names
    assert "random_forest_classifier" in model_names

    best = metrics_1["models"][0]["metrics"]
    assert best["accuracy"] is not None
    assert best["f1_weighted"] is not None
    assert best["confusion_matrix"]["labels"] == ["no", "yes"]

    loaded_pipe = joblib.load(io.BytesIO(artifact_1))
    preds = loaded_pipe.predict(df.dropna().drop(columns=["purchased"]).iloc[:3])
    assert len(preds) == 3


def test_regression_training_and_safe_unavailable_metrics() -> None:
    """Verify regression metrics and ensure invalid/degenerate metrics return None safely."""
    df = _regression_df()
    cfg = TrainingConfig(
        task_type="regression",
        target_column="price",
        models=["ridge_regression", "hist_gradient_boosting_regressor"],
        test_size=0.2,
        random_seed=42,
    )
    metrics, _ = train_and_evaluate(df, cfg)
    assert metrics["primary_metric"] == "rmse"
    assert metrics["baseline_model_name"] == "dummy_regressor"
    best = metrics["models"][0]["metrics"]
    assert best["rmse"] is not None
    assert best["mae"] is not None
    assert best["r2"] is not None
    assert len(best["actual_vs_predicted"]) == metrics["split"]["test_rows"]

    # Degenerate single-class y_true -> ROC-AUC must be None (never fabricated)
    cls_deg = evaluate_classification(
        ["yes", "yes"], ["yes", "yes"], [[0.2, 0.8], [0.1, 0.9]], labels=["no", "yes"]
    )
    assert cls_deg["roc_auc"] is None
    assert "fewer than 2 classes" in str(cls_deg["roc_auc_note"])

    # Constant regression target -> R2 must be None
    reg_deg = evaluate_regression([5.0, 5.0, 5.0], [4.9, 5.0, 5.1])
    assert reg_deg["r2"] is None


def test_target_inspection_leakage_warnings_and_invalid_targets() -> None:
    """Verify target inspection detects leakage columns and rejects invalid/constant targets."""
    df = pd.DataFrame(
        {
            "f1": np.linspace(1.0, 15.0, 15),
            "leaky_copy": np.linspace(1.0, 15.0, 15) * 2.0,
            "target": np.linspace(1.0, 15.0, 15) * 2.0,
            "const_col": ["same"] * 15,
        }
    )
    info = inspect_target_column(df, "target")
    assert info["suggested_task"] == "regression"
    assert any("leaky_copy" in w for w in info["leakage_warnings"])

    with pytest.raises(TrainingValidationError) as exc_const:
        inspect_target_column(df, "const_col")
    assert exc_const.value.code == "INVALID_TARGET"

    with pytest.raises(TrainingValidationError) as exc_missing:
        inspect_target_column(df, "missing_col")
    assert exc_missing.value.code == "TARGET_NOT_FOUND"


def test_training_deterministically_caps_rows_when_exceeding_max_training_rows() -> None:
    """Deterministic seed sampling bounds training rows without mutating input DataFrame."""
    df = _regression_df()
    cfg = TrainingConfig(
        task_type="regression",
        target_column="price",
        models=["ridge_regression"],
        test_size=0.2,
        random_seed=42,
    )
    metrics_1, _ = train_and_evaluate(df, cfg, max_training_rows=20)
    metrics_2, _ = train_and_evaluate(df, cfg, max_training_rows=20)

    assert metrics_1 == metrics_2
    assert metrics_1["split"]["training_sampled"] is True
    assert metrics_1["split"]["train_rows"] + metrics_1["split"]["test_rows"] == 20
    assert any("Deterministically sampled 20 of 30 rows" in w for w in metrics_1["warnings"])
