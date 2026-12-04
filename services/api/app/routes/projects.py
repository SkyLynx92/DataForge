"""Protected project CRUD routes."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from services.api.app.auth import CurrentUser
from services.api.app.repositories.projects import ProjectRepo
from services.api.app.schemas import (
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdateRequest,
)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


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
