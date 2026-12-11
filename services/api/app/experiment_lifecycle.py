"""Lifecycle helpers for recovering stale background ML experiments."""

import logging
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException

from services.api.app.auth import AuthenticatedUser
from services.api.app.repositories.experiments import ExperimentRepository
from services.api.app.schemas import ExperimentResponse

logger = logging.getLogger("zelphi.experiments")

STALE_EXPERIMENT_TIMEOUT_MINUTES = 15
STALE_EXPERIMENT_ERROR_CODE = "WORKER_INTERRUPTED"
STALE_EXPERIMENT_ERROR_MESSAGE = (
    "Training was interrupted or timed out before completion. Please run the experiment again."
)


def parse_utc_timestamp(value: datetime | str | None) -> datetime | None:
    """Parse Supabase ISO strings (including 'Z' and '+00:00') or datetimes into UTC."""
    if value is None:
        return None
    dt: datetime
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if raw.endswith(("Z", "z")):
            raw = f"{raw[:-1]}+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
    else:
        dt = value

    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def is_experiment_stale(
    experiment: ExperimentResponse,
    *,
    now: datetime | None = None,
    timeout_minutes: int = STALE_EXPERIMENT_TIMEOUT_MINUTES,
) -> bool:
    """Return True when a queued or running experiment exceeds the stale timeout."""
    if experiment.status not in ("queued", "running"):
        return False
    ref_time = parse_utc_timestamp(experiment.started_at) or parse_utc_timestamp(
        experiment.created_at
    )
    if ref_time is None:
        return False
    current_utc = parse_utc_timestamp(now) or datetime.now(UTC)
    return current_utc - ref_time > timedelta(minutes=timeout_minutes)


def recover_if_stale(
    user: AuthenticatedUser,
    experiment: ExperimentResponse,
    experiment_repo: ExperimentRepository,
    *,
    now: datetime | None = None,
) -> ExperimentResponse:
    """Persist FAILED/WORKER_INTERRUPTED when a queued/running experiment exceeds timeout."""
    current_utc = parse_utc_timestamp(now) or datetime.now(UTC)
    if not is_experiment_stale(experiment, now=current_utc):
        return experiment

    try:
        updated = experiment_repo.update_experiment(
            user,
            experiment.id,
            status_value="failed",
            error_code=STALE_EXPERIMENT_ERROR_CODE,
            error_message_safe=STALE_EXPERIMENT_ERROR_MESSAGE,
            finished_at=current_utc,
        )
    except HTTPException as exc:
        logger.warning(
            "Failed to persist stale experiment recovery experiment_id=%s status=%s detail=%s",
            experiment.id,
            exc.status_code,
            exc.detail,
        )
        return experiment

    if updated is None:
        logger.warning(
            "Stale experiment recovery update returned no row experiment_id=%s",
            experiment.id,
        )
        return experiment
    return updated
