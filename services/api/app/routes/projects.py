"""Protected project CRUD routes."""

import contextlib
from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status

from services.api.app.auth import CurrentUser
from services.api.app.repositories.datasets import DatasetRepo
from services.api.app.repositories.experiments import ExperimentRepo
from services.api.app.repositories.projects import ProjectRepo
from services.api.app.repositories.reports import ReportRepo
from services.api.app.schemas import (
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdateRequest,
)
from services.api.app.storage import ArtifactStorageDep, DatasetStorageDep

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


def _collect_paginated_items[T](
    fetch_page: Callable[[int, int], list[T]], page_size: int = 100
) -> list[T]:
    items: list[T] = []
    offset = 0
    while True:
        page = fetch_page(page_size, offset)
        items.extend(page)
        if len(page) < page_size:
            break
        offset += page_size
    return items


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    user: CurrentUser,
    repo: ProjectRepo,
) -> ProjectResponse:
    """Create a project owned by the authenticated user."""
    return repo.create(user, payload)


@router.get("", response_model=ProjectListResponse)
def list_projects(
    user: CurrentUser,
    repo: ProjectRepo,
    include_archived: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ProjectListResponse:
    """List projects owned by the authenticated user."""
    items = repo.list_for_user(
        user,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return ProjectListResponse(
        items=items,
        limit=limit,
        offset=offset,
        count=len(items),
    )


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: UUID,
    user: CurrentUser,
    repo: ProjectRepo,
) -> ProjectResponse:
    """Fetch project details if owned by the authenticated user."""
    project = repo.get_for_user(user, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )
    return project


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: UUID,
    payload: ProjectUpdateRequest,
    user: CurrentUser,
    repo: ProjectRepo,
) -> ProjectResponse:
    """Rename, update description, or archive/restore a project owned by the user."""
    project = repo.update_for_user(user, project_id, payload)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    user: CurrentUser,
    repo: ProjectRepo,
    dataset_repo: DatasetRepo,
    experiment_repo: ExperimentRepo,
    report_repo: ReportRepo,
    dataset_storage: DatasetStorageDep,
    artifact_storage: ArtifactStorageDep,
) -> Response:
    """Delete an owned project and best-effort clean up all associated Storage objects."""
    existing = repo.get_for_user(user, project_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    # Collect storage paths before ON DELETE CASCADE removes child DB metadata.
    datasets = _collect_paginated_items(
        lambda limit, offset: dataset_repo.list_for_user(
            user, project_id=project_id, limit=limit, offset=offset
        )
    )
    experiments = _collect_paginated_items(
        lambda limit, offset: experiment_repo.list_for_project(
            user, project_id, limit=limit, offset=offset
        )
    )
    reports = _collect_paginated_items(
        lambda limit, offset: report_repo.list_for_project(
            user, project_id, limit=limit, offset=offset
        )
    )

    dataset_paths = [ds.storage_path for ds in datasets if ds.storage_path]
    artifact_paths = [exp.artifact_path for exp in experiments if exp.artifact_path] + [
        rpt.storage_path for rpt in reports if rpt.storage_path
    ]

    deleted = repo.delete_for_user(user, project_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    for path in dataset_paths:
        with contextlib.suppress(HTTPException):
            dataset_storage.delete_object(user, path)

    for path in artifact_paths:
        with contextlib.suppress(HTTPException):
            artifact_storage.delete_object(user, path)

    return Response(status_code=status.HTTP_204_NO_CONTENT)
