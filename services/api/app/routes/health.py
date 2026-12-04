"""System health-check routes."""

from datetime import UTC, datetime

from fastapi import APIRouter, Request

from services.api.app.config import Settings, get_settings
from services.api.app.schemas import HealthResponse

router = APIRouter(tags=["system"])


def _build_health_response(settings: Settings) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
    )


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request) -> HealthResponse:
    """Return service health status for infrastructure and local probes."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return _build_health_response(settings)


@router.get("/api/v1/health", response_model=HealthResponse)
def get_v1_health(request: Request) -> HealthResponse:
    """Return versioned service health status for web and API clients."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return _build_health_response(settings)
