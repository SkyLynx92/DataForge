"""Protected dataset upload, metadata, preview, and schema-override routes."""

import contextlib
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status

from ml.datasets.io import (
    DatasetValidationError,
    apply_schema_overrides,
    parse_and_validate_dataset,
    read_preview_slice,
)
from services.api.app.auth import CurrentUser
from services.api.app.config import Settings, get_settings
from services.api.app.rate_limit import enforce_user_rate_limit
from services.api.app.repositories.datasets import DatasetRepo
from services.api.app.repositories.projects import ProjectRepo
from services.api.app.schemas import (
    DatasetListResponse,
    DatasetPreviewResponse,
    DatasetResponse,
    DatasetSchemaUpdateRequest,
)
from services.api.app.storage import DatasetStorageDep

router = APIRouter(prefix="/api/v1", tags=["datasets"])

_CONTENT_TYPES = {
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


async def _read_bounded_upload(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            limit_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded file exceeds the maximum allowed size of {limit_mb} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/projects/{project_id}/datasets",
    response_model=DatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_dataset(
    project_id: UUID,
    request: Request,
    user: CurrentUser,
    project_repo: ProjectRepo,
    dataset_repo: DatasetRepo,
    storage: DatasetStorageDep,
    file: Annotated[UploadFile, File(...)],
) -> DatasetResponse:
    """Validate, privately store, and register a CSV or XLSX dataset under a project."""
    enforce_user_rate_limit(request, user, bucket="upload")
    project = project_repo.get_for_user(user, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    raw_bytes = await _read_bounded_upload(file, max_bytes=max_bytes)

    try:
        parsed = parse_and_validate_dataset(
            filename=file.filename or "",
            raw_bytes=raw_bytes,
            max_bytes=max_bytes,
            max_rows=settings.max_dataset_rows,
            max_columns=settings.max_dataset_columns,
        )
    except DatasetValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    dataset_id = uuid4()
    storage_path = f"{user.id}/{project_id}/{dataset_id}/original.{parsed.file_type}"
    content_type = _CONTENT_TYPES[parsed.file_type]

    storage.upload_bytes(user, storage_path, raw_bytes, content_type)
    try:
        return dataset_repo.create(
            user,
            dataset_id=dataset_id,
            project_id=project_id,
            name=parsed.name,
            storage_path=storage_path,
            file_type=parsed.file_type,
            file_size_bytes=parsed.file_size_bytes,
            row_count=parsed.row_count,
            column_count=parsed.column_count,
            schema_json=parsed.schema_json,
        )
    except Exception:
        with contextlib.suppress(Exception):
            storage.delete_object(user, storage_path)
        raise


@router.get("/projects/{project_id}/datasets", response_model=DatasetListResponse)
def list_project_datasets(
    project_id: UUID,
    user: CurrentUser,
    project_repo: ProjectRepo,
    dataset_repo: DatasetRepo,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DatasetListResponse:
    """List datasets belonging to an owned project."""
    project = project_repo.get_for_user(user, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    items = dataset_repo.list_for_user(
        user,
        project_id=project_id,
        limit=limit,
        offset=offset,
    )
    return DatasetListResponse(items=items, limit=limit, offset=offset, count=len(items))


@router.get("/datasets", response_model=DatasetListResponse)
def list_datasets(
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    project_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DatasetListResponse:
    """List datasets owned by the current user."""
    items = dataset_repo.list_for_user(
        user,
        project_id=project_id,
        limit=limit,
        offset=offset,
    )
    return DatasetListResponse(items=items, limit=limit, offset=offset, count=len(items))


@router.get("/datasets/{dataset_id}", response_model=DatasetResponse)
def get_dataset(
    dataset_id: UUID,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
) -> DatasetResponse:
    """Fetch metadata for an owned dataset."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )
    return dataset


@router.get("/datasets/{dataset_id}/preview", response_model=DatasetPreviewResponse)
def preview_dataset(
    dataset_id: UUID,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    storage: DatasetStorageDep,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> DatasetPreviewResponse:
    """Return a paginated preview slice from the immutable stored dataset."""
    enforce_user_rate_limit(request, user, bucket="read_heavy")
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    raw_bytes = storage.download_bytes(user, dataset.storage_path)

    try:
        rows = read_preview_slice(
            raw_bytes,
            dataset.file_type,
            offset=offset,
            limit=limit,
            max_bytes=max_bytes,
        )
    except DatasetValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    columns = dataset.schema_info.columns if dataset.schema_info is not None else []
    return DatasetPreviewResponse(
        dataset_id=dataset.id,
        name=dataset.name,
        file_type=dataset.file_type,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        offset=offset,
        limit=limit,
        columns=columns,
        rows=rows,
    )


@router.patch("/datasets/{dataset_id}/schema", response_model=DatasetResponse)
def update_dataset_schema(
    dataset_id: UUID,
    payload: DatasetSchemaUpdateRequest,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
) -> DatasetResponse:
    """Apply user type overrides to dataset schema metadata without mutating storage."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )
    if dataset.schema_info is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Dataset schema is not available.",
        )

    try:
        updated_schema = apply_schema_overrides(
            dataset.schema_info.model_dump(mode="json"),
            payload.overrides,
        )
    except DatasetValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    updated = dataset_repo.update_schema_for_user(user, dataset_id, updated_schema)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )
    return updated
