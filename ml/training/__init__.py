"""DataForge Milestone 5 supervised ML training & target inspection engine."""

from ml.training.config import CLASSIFICATION_MODELS, REGRESSION_MODELS, TaskType, TrainingConfig
from ml.training.trainer import (
    TrainingValidationError,
    inspect_target_column,
    train_and_evaluate,
)

__all__ = [
    "CLASSIFICATION_MODELS",
    "REGRESSION_MODELS",
    "TaskType",
    "TrainingConfig",
    "TrainingValidationError",
    "inspect_target_column",
    "train_and_evaluate",
]
