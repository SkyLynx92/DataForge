"""Zelphi Milestone 5 supervised ML training & target inspection engine."""

from ml.training.config import CLASSIFICATION_MODELS, REGRESSION_MODELS, TaskType, TrainingConfig
from ml.training.explainability import extract_feature_importances
from ml.training.inference import (
    MAX_MODEL_ARTIFACT_BYTES,
    InferenceValidationError,
    extract_inference_schema,
    load_pipeline_from_bytes,
    run_single_prediction,
)
from ml.training.trainer import (
    TrainingValidationError,
    inspect_target_column,
    train_and_evaluate,
)

__all__ = [
    "CLASSIFICATION_MODELS",
    "InferenceValidationError",
    "MAX_MODEL_ARTIFACT_BYTES",
    "REGRESSION_MODELS",
    "TaskType",
    "TrainingConfig",
    "TrainingValidationError",
    "extract_feature_importances",
    "extract_inference_schema",
    "inspect_target_column",
    "load_pipeline_from_bytes",
    "run_single_prediction",
    "train_and_evaluate",
]
