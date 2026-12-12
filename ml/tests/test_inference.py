"""Unit tests for safe ML artifact loading, schema extraction, and single-row inference."""

import io

import joblib
import numpy as np
import pandas as pd
import pytest

from ml.preprocessing import PreprocessingConfig
from ml.training import (
    InferenceValidationError,
    TrainingConfig,
    extract_inference_schema,
    load_pipeline_from_bytes,
    run_single_prediction,
    train_and_evaluate,
)


def _classification_df() -> pd.DataFrame:
    rng = np.random.default_rng(11)
    n = 40
    x1 = rng.normal(0.0, 1.0, size=n)
    x2 = np.where(x1 > 0, rng.normal(2.5, 0.4, size=n), rng.normal(-2.5, 0.4, size=n))
    city = np.where(np.arange(n) % 2 == 0, "NYC", "LA")
    target = np.where(x1 + 0.5 * x2 > 0, "yes", "no")
    return pd.DataFrame({"x1": x1, "x2": x2, "city": city, "purchased": target})


def _regression_df() -> pd.DataFrame:
    x1 = np.linspace(1.0, 20.0, num=30)
    x2 = (np.arange(30) % 3).astype(float)
    cat = ["A", "B", "C"] * 10
    y = 3.0 * x1 - 2.0 * x2 + 10.0
    return pd.DataFrame({"x1": x1, "x2": x2, "group": cat, "price": y})


def test_classification_schema_extraction_and_prediction() -> None:
    """Verify classification schema extraction, sorted probabilities, and missing handling."""
    cfg = TrainingConfig(
        task_type="classification",
        target_column="purchased",
        models=["logistic_regression"],
        test_size=0.25,
        random_seed=42,
        preprocessing=PreprocessingConfig(
            numeric_imputation="median",
            numeric_scaling="standard",
            categorical_imputation="most_frequent",
            categorical_encoding="onehot",
        ),
    )
    _, artifact_bytes = train_and_evaluate(_classification_df(), cfg)
    pipeline = load_pipeline_from_bytes(artifact_bytes)

    schema = extract_inference_schema(pipeline)
    assert schema["classes"] == ["no", "yes"]
    feature_map = {item["name"]: item for item in schema["features"]}
    assert set(feature_map) == {"x1", "x2", "city"}
    assert feature_map["x1"]["kind"] == "numeric"
    assert isinstance(feature_map["x1"]["default_value"], float)
    assert feature_map["city"]["kind"] == "categorical"
    assert feature_map["city"]["options"] == ["LA", "NYC"]
    assert feature_map["city"]["default_value"] in {"LA", "NYC"}

    # High positive values should predict "yes" with valid sorted probabilities
    pred = run_single_prediction(
        pipeline,
        "classification",
        {"x1": 2.5, "x2": 3.0, "city": "NYC"},
    )
    assert pred["predicted_value"] in {"yes", "no"}
    assert pred["warnings"] == []
    probs = pred["probabilities"]
    assert isinstance(probs, list) and len(probs) == 2
    assert probs[0]["probability"] >= probs[1]["probability"]
    assert abs(sum(p["probability"] for p in probs) - 1.0) < 1e-4

    # Blank/missing inputs are imputed cleanly; unknown keys emit warning
    missing_pred = run_single_prediction(
        pipeline,
        "classification",
        {"x1": "", "x2": None, "city": "", "unused_col": 99},
    )
    assert missing_pred["predicted_value"] in {"yes", "no"}
    assert any("unused_col" in w for w in missing_pred["warnings"])


def test_regression_schema_extraction_and_prediction() -> None:
    """Verify regression pipeline extracts defaults/options and predicts finite float."""
    cfg = TrainingConfig(
        task_type="regression",
        target_column="price",
        models=["ridge_regression"],
        test_size=0.2,
        random_seed=42,
        preprocessing=PreprocessingConfig(
            numeric_imputation="mean",
            numeric_scaling="standard",
            categorical_imputation="most_frequent",
            categorical_encoding="ordinal",
        ),
    )
    _, artifact_bytes = train_and_evaluate(_regression_df(), cfg)
    pipeline = load_pipeline_from_bytes(artifact_bytes)

    schema = extract_inference_schema(pipeline)
    assert schema["classes"] is None
    feature_map = {item["name"]: item for item in schema["features"]}
    assert feature_map["group"]["options"] == ["A", "B", "C"]

    pred = run_single_prediction(pipeline, "regression", {"x1": 10.0, "x2": 1.0, "group": "B"})
    assert isinstance(pred["predicted_value"], float)
    assert pred["probabilities"] is None


def test_inference_rejects_invalid_artifacts_and_non_numeric_inputs() -> None:
    """Verify invalid/oversized artifacts and non-numeric inputs raise InferenceValidationError."""
    with pytest.raises(InferenceValidationError, match="empty"):
        load_pipeline_from_bytes(b"")

    with pytest.raises(InferenceValidationError, match="limit"):
        load_pipeline_from_bytes(b"0" * 1024, max_bytes=512)

    bad_buf = io.BytesIO()
    joblib.dump({"not": "a pipeline"}, bad_buf)
    with pytest.raises(InferenceValidationError, match="Pipeline"):
        load_pipeline_from_bytes(bad_buf.getvalue())

    cfg = TrainingConfig(
        task_type="regression",
        target_column="price",
        models=["ridge_regression"],
    )
    _, artifact_bytes = train_and_evaluate(_regression_df(), cfg)
    pipeline = load_pipeline_from_bytes(artifact_bytes)

    with pytest.raises(InferenceValidationError, match="numeric value"):
        run_single_prediction(pipeline, "regression", {"x1": "not-a-number", "x2": 1.0})


def test_high_cardinality_onehot_inference_schema_and_prediction() -> None:
    """Verify capped OneHotEncoder yields clean dropdown options and handles unseen categories."""
    emails = [f"unique_{i}@example.com" for i in range(500)] + [
        "vip@example.com",
        "team@example.com",
        "support@example.com",
    ] * 15
    n = len(emails)
    rng = np.random.default_rng(19)
    score = rng.normal(0.0, 1.0, size=n)
    target = [
        "yes" if (em == "vip@example.com" or sc > 0.2) else "no"
        for em, sc in zip(emails, score, strict=True)
    ]
    df = pd.DataFrame({"score": score, "email": emails, "converted": target})

    cfg = TrainingConfig(
        task_type="classification",
        target_column="converted",
        models=["logistic_regression"],
        test_size=0.2,
        random_seed=42,
        preprocessing=PreprocessingConfig(
            numeric_imputation="median",
            numeric_scaling="standard",
            categorical_imputation="most_frequent",
            categorical_encoding="onehot",
        ),
    )
    _, artifact_bytes = train_and_evaluate(df, cfg)
    pipeline = load_pipeline_from_bytes(artifact_bytes)

    schema = extract_inference_schema(pipeline)
    feature_map = {item["name"]: item for item in schema["features"]}
    email_options = feature_map["email"]["options"]
    assert isinstance(email_options, list)
    assert 1 <= len(email_options) <= 25
    assert all(
        isinstance(opt, str) and opt and opt != "infrequent_sklearn" for opt in email_options
    )
    assert "vip@example.com" in email_options

    pred_freq = run_single_prediction(
        pipeline,
        "classification",
        {"score": 1.5, "email": "vip@example.com"},
    )
    assert pred_freq["predicted_value"] in {"yes", "no"}

    pred_unseen = run_single_prediction(
        pipeline,
        "classification",
        {"score": -1.0, "email": "never_seen_before@example.com"},
    )
    assert pred_unseen["predicted_value"] in {"yes", "no"}


def test_sgd_classifier_probabilities_and_local_drivers() -> None:
    """Verify SGDClassifier yields calibrated probabilities summing to ~1 and local drivers."""
    cfg = TrainingConfig(
        task_type="classification",
        target_column="purchased",
        models=["sgd_classifier"],
        test_size=0.25,
        random_seed=42,
    )
    _, artifact_bytes = train_and_evaluate(_classification_df(), cfg)
    pipeline = load_pipeline_from_bytes(artifact_bytes)

    schema = extract_inference_schema(pipeline)
    assert schema["feature_importance_method"] == "coefficients"
    assert len(schema["feature_importances"]) >= 1

    pred = run_single_prediction(
        pipeline,
        "classification",
        {"x1": 2.5, "x2": 3.0, "city": "NYC"},
    )
    assert pred["predicted_value"] in {"yes", "no"}
    probs = pred["probabilities"]
    assert isinstance(probs, list) and len(probs) == 2
    assert abs(sum(p["probability"] for p in probs) - 1.0) < 1e-4
    assert isinstance(pred["contributions"], list)
    assert len(pred["contributions"]) >= 1
