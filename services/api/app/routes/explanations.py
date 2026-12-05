"""Protected API route for grounded AI/fallback dataset and experiment explanations."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status

from ml.reporting.builder import build_grounded_summary
from services.api.app.ai_explanations import ExplanationServiceDep
from services.api.app.auth import CurrentUser
from services.api.app.rate_limit import enforce_user_rate_limit
from services.api.app.repositories.datasets import DatasetRepo
from services.api.app.repositories.experiments import ExperimentRepo
from services.api.app.repositories.jobs import AnalysisJobRepo
from services.api.app.schemas import ExplanationRequest, ExplanationResponse

router = APIRouter(prefix="/api/v1", tags=["explanations"])


@router.post(
    "/datasets/{dataset_id}/explanations",
    response_model=ExplanationResponse,
)
def explain_dataset_results(
    dataset_id: UUID,
    payload: ExplanationRequest,
    request: Request,
    user: CurrentUser,
    dataset_repo: DatasetRepo,
    job_repo: AnalysisJobRepo,
    experiment_repo: ExperimentRepo,
    explanation_service: ExplanationServiceDep,
) -> ExplanationResponse:
    """Generate a grounded explanation from stored computed summaries (never raw rows)."""
    enforce_user_rate_limit(request, user, bucket="explain")
    dataset = dataset_repo.get_for_user(user, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    experiment_dict = None
    if payload.scope == "experiment" and payload.experiment_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Select a completed experiment to explain.",
        )

    if payload.experiment_id is not None:
        experiment = experiment_repo.get_for_user(user, payload.experiment_id)
        if experiment is None or experiment.dataset_id != dataset.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Experiment not found for this dataset.",
            )
        if experiment.status != "succeeded" or experiment.metrics_json is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Experiment has no completed evaluation metrics to explain.",
            )
        experiment_dict = experiment.model_dump(mode="json")

    profile_dict = None
    eda_dict = None
    if payload.scope in ("profile", "dataset_overview"):
        profile_job = job_repo.get_latest_succeeded(user, dataset.id, "profile")
        if profile_job is not None and profile_job.result_json is not None:
            profile_dict = profile_job.result_json
        elif payload.scope == "profile":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Run dataset profiling before requesting a profile explanation.",
            )

    if payload.scope in ("eda", "dataset_overview"):
        eda_job = job_repo.get_latest_succeeded(user, dataset.id, "eda")
        if eda_job is not None and eda_job.result_json is not None:
            eda_dict = eda_job.result_json
        elif payload.scope == "eda":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Run EDA before requesting an EDA explanation.",
            )

    grounded_summary = build_grounded_summary(
        dataset=dataset.model_dump(mode="json"),
        scope=payload.scope,
        profile=profile_dict,
        eda=eda_dict,
        experiment=experiment_dict,
        focus_columns=payload.focus_columns,
    )

    output = explanation_service.explain(
        scope=payload.scope,
        grounded_summary=grounded_summary,
        question=payload.question,
    )

    return ExplanationResponse(
        dataset_id=dataset.id,
        scope=payload.scope,
        experiment_id=payload.experiment_id,
        is_ai_assisted=output.is_ai_assisted,
        label=output.label,
        model_name=output.model_name,
        prompt_version=output.prompt_version,
        narrative=output.narrative,
        key_points=output.key_points,
        caveats=output.caveats,
        fallback_used=output.fallback_used,
        fallback_reason=output.fallback_reason,
        grounded_summary=grounded_summary,
        generated_at=datetime.now(UTC),
    )
