"""Background worker execution for profiling and EDA jobs."""

import gc
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from ml.datasets.io import DatasetValidationError, load_dataset_dataframe
from ml.eda.charts import compute_eda_payload
from ml.preprocessing.pipeline import PreprocessingValidationError
from ml.profiling.profiler import compute_dataset_profile
from ml.training.config import TrainingConfig
from ml.training.trainer import TrainingValidationError, train_and_evaluate
from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings
from services.api.app.repositories.experiments import ExperimentRepository
from services.api.app.repositories.jobs import AnalysisJobRepository
from services.api.app.schemas import DatasetResponse
from services.api.app.storage import ArtifactObjectStorage, DatasetObjectStorage

logger = logging.getLogger("zelphi.worker")


class AnalysisJobRunner(Protocol):
    """Contract for dispatching profiling and EDA background jobs."""

    def submit_profile(
        self,
        *,
        user: AuthenticatedUser,
        job_id: UUID,
        dataset: DatasetResponse,
        job_repo: AnalysisJobRepository,
        storage: DatasetObjectStorage,
        settings: Settings,
        iqr_multiplier: float,
    ) -> None:
        """Schedule or run a dataset profiling job."""

    def submit_eda(
        self,
        *,
        user: AuthenticatedUser,
        job_id: UUID,
        dataset: DatasetResponse,
        job_repo: AnalysisJobRepository,
        storage: DatasetObjectStorage,
        settings: Settings,
        selected_x: str | None,
        selected_y: str | None,
    ) -> None:
        """Schedule or run a dataset EDA computation job."""

    def submit_training(
        self,
        *,
        user: AuthenticatedUser,
        experiment_id: UUID,
        job_id: UUID,
        dataset: DatasetResponse,
        training_config: TrainingConfig,
        job_repo: AnalysisJobRepository,
        experiment_repo: ExperimentRepository,
        dataset_storage: DatasetObjectStorage,
        artifact_storage: ArtifactObjectStorage,
        settings: Settings,
    ) -> None:
        """Schedule or run an ML experiment training & evaluation job."""


def _execute_analysis_job(
    *,
    mode: str,
    user: AuthenticatedUser,
    job_id: UUID,
    dataset: DatasetResponse,
    job_repo: AnalysisJobRepository,
    storage: DatasetObjectStorage,
    settings: Settings,
    iqr_multiplier: float = 1.5,
    selected_x: str | None = None,
    selected_y: str | None = None,
) -> None:
    started = datetime.now(UTC)
    try:
        job_repo.update_job(
            user,
            job_id,
            status_value="running",
            progress=15,
            started_at=started,
        )

        raw_bytes = storage.download_bytes(user, dataset.storage_path)
        job_repo.update_job(user, job_id, progress=40)

        max_bytes = settings.max_upload_mb * 1024 * 1024
        df = load_dataset_dataframe(raw_bytes, dataset.file_type, max_bytes=max_bytes)
        job_repo.update_job(user, job_id, progress=65)

        schema_cols: list[dict[str, Any]] | None = None
        if dataset.schema_info is not None:
            schema_cols = [col.model_dump(mode="json") for col in dataset.schema_info.columns]

        if mode == "profile":
            result_json = compute_dataset_profile(
                df,
                schema_columns=schema_cols,
                iqr_multiplier=iqr_multiplier,
            )
        else:
            result_json = compute_eda_payload(
                df,
                schema_columns=schema_cols,
                max_rows=settings.max_rows_for_interactive_eda,
                random_seed=settings.random_seed,
                selected_x=selected_x,
                selected_y=selected_y,
            )

        job_repo.update_job(
            user,
            job_id,
            status_value="succeeded",
            progress=100,
            result_json=result_json,
            finished_at=datetime.now(UTC),
        )
    except DatasetValidationError as exc:
        logger.warning(
            "Dataset validation error in job_id=%s code=%s",
            job_id,
            exc.code,
        )
        _mark_job_failed(
            user=user,
            job_id=job_id,
            job_repo=job_repo,
            error_code=exc.code,
            safe_message=exc.message,
        )
    except HTTPException as exc:
        logger.warning(
            "Service error in job_id=%s status=%s",
            job_id,
            exc.status_code,
        )
        safe_detail = (
            exc.detail if isinstance(exc.detail, str) else "Unable to complete analysis job."
        )
        _mark_job_failed(
            user=user,
            job_id=job_id,
            job_repo=job_repo,
            error_code=f"HTTP_{exc.status_code}",
            safe_message=safe_detail,
        )
    except Exception as exc:
        logger.exception("Unhandled error in analysis job_id=%s", job_id, exc_info=exc)
        _mark_job_failed(
            user=user,
            job_id=job_id,
            job_repo=job_repo,
            error_code="ANALYSIS_FAILED",
            safe_message="Analysis failed due to an unexpected processing error.",
        )
    finally:
        gc.collect()


def _mark_job_failed(
    *,
    user: AuthenticatedUser,
    job_id: UUID,
    job_repo: AnalysisJobRepository,
    error_code: str,
    safe_message: str,
) -> None:
    try:
        job_repo.update_job(
            user,
            job_id,
            status_value="failed",
            progress=100,
            error_code=error_code,
            error_message_safe=safe_message,
            finished_at=datetime.now(UTC),
        )
    except Exception:
        logger.exception("Failed to persist failure status for job_id=%s", job_id)


def _execute_training_job(
    *,
    user: AuthenticatedUser,
    experiment_id: UUID,
    job_id: UUID,
    dataset: DatasetResponse,
    training_config: TrainingConfig,
    job_repo: AnalysisJobRepository,
    experiment_repo: ExperimentRepository,
    dataset_storage: DatasetObjectStorage,
    artifact_storage: ArtifactObjectStorage,
    settings: Settings,
) -> None:
    started = datetime.now(UTC)
    try:
        job_repo.update_job(
            user,
            job_id,
            status_value="running",
            progress=15,
            started_at=started,
        )
        experiment_repo.update_experiment(
            user,
            experiment_id,
            status_value="running",
            started_at=started,
        )

        raw_bytes = dataset_storage.download_bytes(user, dataset.storage_path)
        job_repo.update_job(user, job_id, progress=35)

        max_bytes = settings.max_upload_mb * 1024 * 1024
        df = load_dataset_dataframe(raw_bytes, dataset.file_type, max_bytes=max_bytes)
        del raw_bytes
        job_repo.update_job(user, job_id, progress=50)

        schema_cols: list[dict[str, Any]] | None = None
        if dataset.schema_info is not None:
            schema_cols = [col.model_dump(mode="json") for col in dataset.schema_info.columns]

        metrics_payload, artifact_bytes = train_and_evaluate(
            df,
            training_config,
            schema_columns=schema_cols,
            max_training_rows=settings.max_training_rows,
        )
        del df
        job_repo.update_job(user, job_id, progress=80)

        artifact_path = f"{user.id}/experiments/{experiment_id}/best_model.joblib"
        artifact_storage.upload_bytes(
            user,
            artifact_path,
            artifact_bytes,
            "application/octet-stream",
        )
        del artifact_bytes

        finished = datetime.now(UTC)
        best_model_name = str(metrics_payload["best_model_name"])
        experiment_repo.update_experiment(
            user,
            experiment_id,
            status_value="succeeded",
            metrics_json=metrics_payload,
            best_model_name=best_model_name,
            artifact_path=artifact_path,
            finished_at=finished,
        )
        job_repo.update_job(
            user,
            job_id,
            status_value="succeeded",
            progress=100,
            result_json={
                "experiment_id": str(experiment_id),
                "best_model_name": best_model_name,
            },
            finished_at=finished,
        )
    except (DatasetValidationError, PreprocessingValidationError, TrainingValidationError) as exc:
        logger.warning(
            "Validation error in training experiment_id=%s code=%s",
            experiment_id,
            exc.code,
        )
        _mark_training_failed(
            user=user,
            experiment_id=experiment_id,
            job_id=job_id,
            job_repo=job_repo,
            experiment_repo=experiment_repo,
            error_code=exc.code,
            safe_message=exc.message,
        )
    except HTTPException as exc:
        logger.warning(
            "Service error in training experiment_id=%s status=%s",
            experiment_id,
            exc.status_code,
        )
        safe_detail = (
            exc.detail if isinstance(exc.detail, str) else "Unable to complete training job."
        )
        _mark_training_failed(
            user=user,
            experiment_id=experiment_id,
            job_id=job_id,
            job_repo=job_repo,
            experiment_repo=experiment_repo,
            error_code=f"HTTP_{exc.status_code}",
            safe_message=safe_detail,
        )
    except Exception as exc:
        logger.exception(
            "Unhandled error in training experiment_id=%s", experiment_id, exc_info=exc
        )
        _mark_training_failed(
            user=user,
            experiment_id=experiment_id,
            job_id=job_id,
            job_repo=job_repo,
            experiment_repo=experiment_repo,
            error_code="TRAINING_FAILED",
            safe_message="Model training failed due to an unexpected processing error.",
        )
    finally:
        gc.collect()


def _mark_training_failed(
    *,
    user: AuthenticatedUser,
    experiment_id: UUID,
    job_id: UUID,
    job_repo: AnalysisJobRepository,
    experiment_repo: ExperimentRepository,
    error_code: str,
    safe_message: str,
) -> None:
    finished = datetime.now(UTC)
    try:
        experiment_repo.update_experiment(
            user,
            experiment_id,
            status_value="failed",
            error_code=error_code,
            error_message_safe=safe_message,
            finished_at=finished,
        )
    except Exception:
        logger.exception("Failed to persist failure status for experiment_id=%s", experiment_id)
    _mark_job_failed(
        user=user,
        job_id=job_id,
        job_repo=job_repo,
        error_code=error_code,
        safe_message=safe_message,
    )


class BackgroundThreadJobRunner:
    """Thread-pool worker executing profiling and EDA off the API request thread."""

    def __init__(self, max_workers: int = 2) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="zelphi-worker",
        )

    def submit_profile(
        self,
        *,
        user: AuthenticatedUser,
        job_id: UUID,
        dataset: DatasetResponse,
        job_repo: AnalysisJobRepository,
        storage: DatasetObjectStorage,
        settings: Settings,
        iqr_multiplier: float,
    ) -> None:
        """Submit profiling task to the background thread pool."""
        self._executor.submit(
            _execute_analysis_job,
            mode="profile",
            user=user,
            job_id=job_id,
            dataset=dataset,
            job_repo=job_repo,
            storage=storage,
            settings=settings,
            iqr_multiplier=iqr_multiplier,
        )

    def submit_eda(
        self,
        *,
        user: AuthenticatedUser,
        job_id: UUID,
        dataset: DatasetResponse,
        job_repo: AnalysisJobRepository,
        storage: DatasetObjectStorage,
        settings: Settings,
        selected_x: str | None,
        selected_y: str | None,
    ) -> None:
        """Submit EDA task to the background thread pool."""
        self._executor.submit(
            _execute_analysis_job,
            mode="eda",
            user=user,
            job_id=job_id,
            dataset=dataset,
            job_repo=job_repo,
            storage=storage,
            settings=settings,
            selected_x=selected_x,
            selected_y=selected_y,
        )

    def submit_training(
        self,
        *,
        user: AuthenticatedUser,
        experiment_id: UUID,
        job_id: UUID,
        dataset: DatasetResponse,
        training_config: TrainingConfig,
        job_repo: AnalysisJobRepository,
        experiment_repo: ExperimentRepository,
        dataset_storage: DatasetObjectStorage,
        artifact_storage: ArtifactObjectStorage,
        settings: Settings,
    ) -> None:
        """Submit ML experiment training to the background thread pool."""
        self._executor.submit(
            _execute_training_job,
            user=user,
            experiment_id=experiment_id,
            job_id=job_id,
            dataset=dataset,
            training_config=training_config,
            job_repo=job_repo,
            experiment_repo=experiment_repo,
            dataset_storage=dataset_storage,
            artifact_storage=artifact_storage,
            settings=settings,
        )


class InlineJobRunner:
    """Synchronous runner for deterministic unit testing."""

    def submit_profile(
        self,
        *,
        user: AuthenticatedUser,
        job_id: UUID,
        dataset: DatasetResponse,
        job_repo: AnalysisJobRepository,
        storage: DatasetObjectStorage,
        settings: Settings,
        iqr_multiplier: float,
    ) -> None:
        """Execute profiling inline."""
        _execute_analysis_job(
            mode="profile",
            user=user,
            job_id=job_id,
            dataset=dataset,
            job_repo=job_repo,
            storage=storage,
            settings=settings,
            iqr_multiplier=iqr_multiplier,
        )

    def submit_eda(
        self,
        *,
        user: AuthenticatedUser,
        job_id: UUID,
        dataset: DatasetResponse,
        job_repo: AnalysisJobRepository,
        storage: DatasetObjectStorage,
        settings: Settings,
        selected_x: str | None,
        selected_y: str | None,
    ) -> None:
        """Execute EDA inline."""
        _execute_analysis_job(
            mode="eda",
            user=user,
            job_id=job_id,
            dataset=dataset,
            job_repo=job_repo,
            storage=storage,
            settings=settings,
            selected_x=selected_x,
            selected_y=selected_y,
        )

    def submit_training(
        self,
        *,
        user: AuthenticatedUser,
        experiment_id: UUID,
        job_id: UUID,
        dataset: DatasetResponse,
        training_config: TrainingConfig,
        job_repo: AnalysisJobRepository,
        experiment_repo: ExperimentRepository,
        dataset_storage: DatasetObjectStorage,
        artifact_storage: ArtifactObjectStorage,
        settings: Settings,
    ) -> None:
        """Execute ML experiment training inline."""
        _execute_training_job(
            user=user,
            experiment_id=experiment_id,
            job_id=job_id,
            dataset=dataset,
            training_config=training_config,
            job_repo=job_repo,
            experiment_repo=experiment_repo,
            dataset_storage=dataset_storage,
            artifact_storage=artifact_storage,
            settings=settings,
        )


_DEFAULT_RUNNER = BackgroundThreadJobRunner()


def get_job_runner(request: Request) -> AnalysisJobRunner:
    """Resolve the active AnalysisJobRunner from app state or default worker."""
    custom = getattr(request.app.state, "job_runner", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    return _DEFAULT_RUNNER


JobRunnerDep = Annotated[AnalysisJobRunner, Depends(get_job_runner)]
