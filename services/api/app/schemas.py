"""Shared Pydantic response and error schemas for the API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Health-check payload returned by system probe endpoints."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class ErrorEnvelope(BaseModel):
    """Standard error payload returned for HTTP, validation, and server errors."""

    code: str
    message: str
    details: dict[str, Any] | list[dict[str, Any]] | None = None
    request_id: str
