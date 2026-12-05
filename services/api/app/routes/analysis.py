"""Protected routes for profiling jobs, EDA generation, and job status polling."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query, Request, status

from services.api.app.auth import CurrentUser
from services.api.app.config import Settings, get_settings
from services.api.app.rate_limit import enforce_user_rate_limit
from services.api.app.repositories.datasets import DatasetRepo
from services.api.app.repositories.jobs import AnalysisJobRepo
from services.api.app.schemas import (
    AnalysisJobListResponse,
    AnalysisJobResponse,
    DatasetEdaResultResponse,
    DatasetProfileResultResponse,
    EdaJobRequest,
    ProfileJobRequest,
)
from services.api.app.storage import DatasetStorageDep
from services.worker.jobs import JobRunnerDep

router = APIRouter(prefix="/api/v1", tags=["analysis"])


@router.post(
    "/datasets/{dataset_id}/profile",
    response_model=AnalysisJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_dataset_profile(
    dataset_id: UUID,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    job_repo: AnalysisJobRepo,
    storage: DatasetStorageDep,
    runner: JobRunnerDep,
    payload: Annotated[ProfileJobRequest | None, Body()] = None,
) -> AnalysisJobResponse:
    """Enqueue an asynchronous dataset profiling job."""
    enforce_user_rate_limit(request, user, bucket="compute")
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    job = job_repo.create_job(user, dataset_id=dataset.id, job_type="profile")
    iqr_multiplier = payload.iqr_multiplier if payload is not None else 1.5
    runner.submit_profile(
        user=user,
        job_id=job.id,
        dataset=dataset,
        job_repo=job_repo,
        storage=storage,
        settings=settings,
        iqr_multiplier=iqr_multiplier,
    )
    return AnalysisJobResponse.model_validate(job.model_dump())


@router.get("/datasets/{dataset_id}/profile", response_model=DatasetProfileResultResponse)
def get_dataset_profile(
    dataset_id: UUID,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    job_repo: AnalysisJobRepo,
) -> DatasetProfileResultResponse:
    """Retrieve the latest completed profiling result for an owned dataset."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    latest = job_repo.get_latest_succeeded(user, dataset.id, "profile")
    if latest is None or latest.result_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No completed profile found for this dataset.",
        )
    return DatasetProfileResultResponse(
        dataset_id=dataset.id,
        job_id=latest.id,
        computed_at=latest.finished_at or latest.created_at,
        profile=latest.result_json,
    )


@router.post(
    "/datasets/{dataset_id}/eda",
    response_model=AnalysisJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_dataset_eda(
    dataset_id: UUID,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    job_repo: AnalysisJobRepo,
    storage: DatasetStorageDep,
    runner: JobRunnerDep,
    payload: Annotated[EdaJobRequest | None, Body()] = None,
) -> AnalysisJobResponse:
    """Enqueue an asynchronous EDA computation job."""
    enforce_user_rate_limit(request, user, bucket="compute")
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    job = job_repo.create_job(user, dataset_id=dataset.id, job_type="eda")
    runner.submit_eda(
        user=user,
        job_id=job.id,
        dataset=dataset,
        job_repo=job_repo,
        storage=storage,
        settings=settings,
        selected_x=payload.selected_x if payload is not None else None,
        selected_y=payload.selected_y if payload is not None else None,
    )
    return AnalysisJobResponse.model_validate(job.model_dump())


@router.get("/datasets/{dataset_id}/eda", response_model=DatasetEdaResultResponse)
def get_dataset_eda(
    dataset_id: UUID,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    job_repo: AnalysisJobRepo,
) -> DatasetEdaResultResponse:
    """Retrieve the latest completed EDA payload for an owned dataset."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    latest = job_repo.get_latest_succeeded(user, dataset.id, "eda")
    if latest is None or latest.result_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No completed EDA results found for this dataset.",
        )
    return DatasetEdaResultResponse(
        dataset_id=dataset.id,
        job_id=latest.id,
        computed_at=latest.finished_at or latest.created_at,
        eda=latest.result_json,
    )


@router.get("/datasets/{dataset_id}/jobs", response_model=AnalysisJobListResponse)
def list_dataset_jobs(
    dataset_id: UUID,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    job_repo: AnalysisJobRepo,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AnalysisJobListResponse:
    """List recent analysis jobs for an owned dataset."""
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    stored_jobs = job_repo.list_for_dataset(user, dataset.id, limit=limit, offset=offset)
    items = [AnalysisJobResponse.model_validate(job.model_dump()) for job in stored_jobs]
    return AnalysisJobListResponse(items=items, limit=limit, offset=offset, count=len(items))


@router.get("/jobs/{job_id}", response_model=AnalysisJobResponse)
def get_analysis_job(
    job_id: UUID,
    user: CurrentUser,
    job_repo: AnalysisJobRepo,
) -> AnalysisJobResponse:
    """Fetch status and progress for an owned background job."""
    job = job_repo.get_job(user, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found.",
        )
    return AnalysisJobResponse.model_validate(job.model_dump())
