"""Protected API routes for data cleaning & leak-free preprocessing pipelines."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from ml.datasets.io import DatasetValidationError, load_dataset_dataframe
from ml.preprocessing.config import PreprocessingConfig
from ml.preprocessing.pipeline import PreprocessingValidationError, preview_preprocessing_pipeline
from services.api.app.auth import AuthenticatedUser, CurrentUser
from services.api.app.config import Settings, get_settings
from services.api.app.repositories.datasets import DatasetRepo
from services.api.app.repositories.preprocessing import PreprocessingConfigRepo
from services.api.app.schemas import (
    DatasetResponse,
    PreprocessingConfigCreateRequest,
    PreprocessingConfigListResponse,
    PreprocessingConfigResponse,
    PreprocessingConfigUpdateRequest,
    PreprocessingPreviewRequest,
    PreprocessingPreviewResponse,
)
from services.api.app.storage import DatasetObjectStorage, DatasetStorageDep

router = APIRouter(prefix="/api/v1", tags=["preprocessing"])


def _run_preview_for_dataset(
    *,
    user: AuthenticatedUser,
    dataset: DatasetResponse,
    config: PreprocessingConfig,
    storage: DatasetObjectStorage,
    settings: Settings,
    preview_limit: int,
) -> dict[str, Any]:
    raw_bytes = storage.download_bytes(user, dataset.storage_path)
    max_bytes = settings.max_upload_mb * 1024 * 1024
    try:
        df = load_dataset_dataframe(raw_bytes, dataset.file_type, max_bytes=max_bytes)
        schema_cols: list[dict[str, Any]] | None = None
        if dataset.schema_info is not None:
            schema_cols = [col.model_dump(mode="json") for col in dataset.schema_info.columns]
        return preview_preprocessing_pipeline(
            df,
            config,
            schema_columns=schema_cols,
            preview_limit=preview_limit,
        )
    except (DatasetValidationError, PreprocessingValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.message,
        ) from exc


@router.post(
    "/datasets/{dataset_id}/preprocessing/preview",
    response_model=PreprocessingPreviewResponse,
)
def preview_dataset_preprocessing(
    dataset_id: UUID,
    payload: PreprocessingPreviewRequest,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    storage: DatasetStorageDep,
) -> PreprocessingPreviewResponse:
    """Preview a leak-free scikit-learn preprocessing pipeline on train/test splits."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    result = _run_preview_for_dataset(
        user=user,
        dataset=dataset,
        config=payload.config,
        storage=storage,
        settings=settings,
        preview_limit=payload.preview_limit,
    )
    return PreprocessingPreviewResponse(dataset_id=dataset.id, **result)


@router.post(
    "/datasets/{dataset_id}/preprocessing",
    response_model=PreprocessingConfigResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_preprocessing_config(
    dataset_id: UUID,
    payload: PreprocessingConfigCreateRequest,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    preprocessing_repo: PreprocessingConfigRepo,
    storage: DatasetStorageDep,
) -> PreprocessingConfigResponse:
    """Validate and save a reproducible preprocessing pipeline configuration."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    preview = _run_preview_for_dataset(
        user=user,
        dataset=dataset,
        config=payload.config,
        storage=storage,
        settings=settings,
        preview_limit=10,
    )
    summary_payload = {
        **preview["summary"],
        "output_columns": preview["output_columns"],
        "pipeline_steps": preview["pipeline_steps"],
    }
    return preprocessing_repo.create(
        user,
        dataset_id=dataset.id,
        name=payload.name,
        config=payload.config,
        summary_json=summary_payload,
        is_default=payload.is_default,
    )


@router.get(
    "/datasets/{dataset_id}/preprocessing",
    response_model=PreprocessingConfigListResponse,
)
def list_dataset_preprocessing_configs(
    dataset_id: UUID,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    preprocessing_repo: PreprocessingConfigRepo,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PreprocessingConfigListResponse:
    """List saved preprocessing configurations for an owned dataset."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    items = preprocessing_repo.list_for_dataset(user, dataset.id, limit=limit, offset=offset)
    return PreprocessingConfigListResponse(
        items=items,
        limit=limit,
        offset=offset,
        count=len(items),
    )


@router.get("/preprocessing/{config_id}", response_model=PreprocessingConfigResponse)
def get_preprocessing_config(
    config_id: UUID,
    user: CurrentUser,
    preprocessing_repo: PreprocessingConfigRepo,
) -> PreprocessingConfigResponse:
    """Fetch a saved preprocessing configuration owned by the caller."""
    item = preprocessing_repo.get_for_user(user, config_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Preprocessing configuration not found.",
        )
    return item


@router.patch("/preprocessing/{config_id}", response_model=PreprocessingConfigResponse)
def update_preprocessing_config(
    config_id: UUID,
    payload: PreprocessingConfigUpdateRequest,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    preprocessing_repo: PreprocessingConfigRepo,
    storage: DatasetStorageDep,
) -> PreprocessingConfigResponse:
    """Update an owned preprocessing configuration, re-validating if pipeline rules changed."""
    existing = preprocessing_repo.get_for_user(user, config_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Preprocessing configuration not found.",
        )

    summary_payload: dict[str, Any] | None = None
    if payload.config is not None:
        dataset = dataset_repo.get_for_user(user, existing.dataset_id)
        if dataset is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dataset not found.",
            )
        settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
        preview = _run_preview_for_dataset(
            user=user,
            dataset=dataset,
            config=payload.config,
            storage=storage,
            settings=settings,
            preview_limit=10,
        )
        summary_payload = {
            **preview["summary"],
            "output_columns": preview["output_columns"],
            "pipeline_steps": preview["pipeline_steps"],
        }

    updated = preprocessing_repo.update(
        user,
        config_id,
        name=payload.name,
        config=payload.config,
        summary_json=summary_payload,
        is_default=payload.is_default,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Preprocessing configuration not found.",
        )
    return updated


@router.delete("/preprocessing/{config_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preprocessing_config(
    config_id: UUID,
    user: CurrentUser,
    preprocessing_repo: PreprocessingConfigRepo,
) -> Response:
    """Delete a saved preprocessing configuration owned by the caller."""
    deleted = preprocessing_repo.delete(user, config_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Preprocessing configuration not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
