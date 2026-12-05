"""Pluggable sliding-window rate limiting for authenticated and public endpoints.

Note on deployment topology:
    The default ``InMemorySlidingWindowRateLimiter`` stores counters in local process
    memory and is suitable **only for single-instance deployments** (or local/test runs).
    For multi-instance production deployments, replace it by implementing
    ``RateLimitBackend`` (for example, backed by Redis) and assigning the instance to
    ``app.state.rate_limiter``.
"""

import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Literal, Protocol

from fastapi import HTTPException, Request, status

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings

RateLimitBucket = Literal["upload", "compute", "explain", "report"]


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Outcome of checking a rate-limit key against a configured quota."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class RateLimitBackend(Protocol):
    """Contract for rate-limit storage backends (in-memory single-instance or Redis)."""

    def check_and_increment(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitDecision:
        """Record one attempt for `key` and return whether it is within `limit`."""


class InMemorySlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for single-instance APIs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = {}

    def check_and_increment(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitDecision:
        now = time.monotonic()
        cutoff = now - float(window_seconds)
        with self._lock:
            bucket = self._events.get(key)
            if bucket is None:
                bucket = deque()
                self._events[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, math.ceil(float(window_seconds) - (now - oldest)))
                return RateLimitDecision(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    retry_after_seconds=retry_after,
                )

            bucket.append(now)
            remaining = max(0, limit - len(bucket))
            return RateLimitDecision(
                allowed=True,
                limit=limit,
                remaining=remaining,
                retry_after_seconds=0,
            )


def get_rate_limiter(request: Request) -> RateLimitBackend:
    """Resolve the active RateLimitBackend from app state (initializing a default if missing)."""
    limiter: RateLimitBackend | None = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        limiter = InMemorySlidingWindowRateLimiter()
        request.app.state.rate_limiter = limiter
    return limiter


def _resolve_settings(request: Request) -> Settings:
    settings: Settings | None = getattr(request.app.state, "settings", None)
    return settings or get_settings()


def _bucket_limit(settings: Settings, bucket: RateLimitBucket) -> int:
    mapping: dict[RateLimitBucket, int] = {
        "upload": settings.rate_limit_upload_per_minute,
        "compute": settings.rate_limit_compute_per_minute,
        "explain": settings.rate_limit_explain_per_minute,
        "report": settings.rate_limit_report_per_minute,
    }
    return mapping[bucket]


def enforce_user_rate_limit(
    request: Request,
    user: AuthenticatedUser,
    *,
    bucket: RateLimitBucket,
) -> None:
    """Enforce per-user rate limit for expensive endpoints; raises HTTP 429 on breach."""
    settings = _resolve_settings(request)
    if not settings.rate_limit_enabled:
        return

    limit = _bucket_limit(settings, bucket)
    decision = get_rate_limiter(request).check_and_increment(
        f"user:{user.id}:{bucket}",
        limit=limit,
        window_seconds=settings.rate_limit_window_seconds,
    )
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Rate limit exceeded for {bucket} operations. "
                f"Try again in {decision.retry_after_seconds} seconds."
            ),
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


def _client_ip_key(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded:
        first_hop = forwarded.split(",", 1)[0].strip()
        if first_hop:
            return first_hop[:64]
    if request.client is not None and request.client.host:
        return str(request.client.host)[:64]
    return "unknown"


def check_public_rate_limit(request: Request) -> RateLimitDecision | None:
    """Check public/unauthenticated IP quota when rate limiting is enabled."""
    settings = _resolve_settings(request)
    if not settings.rate_limit_enabled:
        return None

    client_key = _client_ip_key(request)
    return get_rate_limiter(request).check_and_increment(
        f"public:{client_key}",
        limit=settings.rate_limit_public_per_minute,
        window_seconds=settings.rate_limit_window_seconds,
    )
