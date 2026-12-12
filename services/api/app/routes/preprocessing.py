"""Protected API routes for data cleaning & leak-free preprocessing pipelines."""

import gc
import re
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from ml.datasets.io import DatasetValidationError, load_dataset_dataframe
from ml.preprocessing.config import PreprocessingConfig
from ml.preprocessing.pipeline import (
    PreprocessingValidationError,
    build_cleaned_dataframe,
    preview_preprocessing_pipeline,
)
from services.api.app.auth import AuthenticatedUser, CurrentUser
from services.api.app.config import Settings, get_settings
from services.api.app.rate_limit import enforce_user_rate_limit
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

_CSV_EXPORT_BATCH_ROWS = 2000


def _sanitize_export_filename(dataset_name: str) -> str:
    stem = re.sub(r"\.(csv|xlsx)$", "", dataset_name.strip(), flags=re.IGNORECASE)
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "dataset"
    return f"{safe_stem}_cleaned.csv"


def _stream_cleaned_csv_response(
    *,
    user: AuthenticatedUser,
    dataset: DatasetResponse,
    config: PreprocessingConfig,
    storage: DatasetObjectStorage,
    settings: Settings,
) -> StreamingResponse:
    raw_bytes = storage.download_bytes(user, dataset.storage_path)
    max_bytes = settings.max_upload_mb * 1024 * 1024
    try:
        df = load_dataset_dataframe(raw_bytes, dataset.file_type, max_bytes=max_bytes)
        del raw_bytes
        schema_cols: list[dict[str, Any]] | None = None
        if dataset.schema_info is not None:
            schema_cols = [col.model_dump(mode="json") for col in dataset.schema_info.columns]
        cleaned_df = build_cleaned_dataframe(df, config, schema_columns=schema_cols)
        del df
    except (DatasetValidationError, PreprocessingValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.message,
        ) from exc

    filename = _sanitize_export_filename(dataset.name)

    def _csv_chunks(frame_ref: list[pd.DataFrame | None]) -> Iterator[str]:
        try:
            frame = frame_ref[0]
            if frame is None:
                return
            total_rows = len(frame)
            if total_rows == 0:
                yield frame.to_csv(index=False)
                return
            for start in range(0, total_rows, _CSV_EXPORT_BATCH_ROWS):
                yield frame.iloc[start : start + _CSV_EXPORT_BATCH_ROWS].to_csv(
                    index=False,
                    header=(start == 0),
                )
        finally:
            frame_ref[0] = None
            gc.collect()

    return StreamingResponse(
        _csv_chunks([cleaned_df]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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


@router.get("/datasets/{dataset_id}/preprocessing/{config_id}/export-csv")
def export_cleaned_dataset_csv_by_config(
    dataset_id: UUID,
    config_id: UUID,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    preprocessing_repo: PreprocessingConfigRepo,
    storage: DatasetStorageDep,
) -> StreamingResponse:
    """Stream an on-demand cleaned CSV export using a saved preprocessing configuration."""
    enforce_user_rate_limit(request, user, bucket="compute")
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    saved_config = preprocessing_repo.get_for_user(user, config_id)
    if saved_config is None or saved_config.dataset_id != dataset.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Preprocessing configuration not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return _stream_cleaned_csv_response(
        user=user,
        dataset=dataset,
        config=saved_config.config_json,
        storage=storage,
        settings=settings,
    )


@router.post("/datasets/{dataset_id}/preprocessing/export-csv")
def export_cleaned_dataset_csv_from_body(
    dataset_id: UUID,
    config: PreprocessingConfig,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    storage: DatasetStorageDep,
) -> StreamingResponse:
    """Stream an on-demand cleaned CSV export from the submitted preprocessing configuration."""
    enforce_user_rate_limit(request, user, bucket="compute")
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return _stream_cleaned_csv_response(
        user=user,
        dataset=dataset,
        config=config,
        storage=storage,
        settings=settings,
    )
