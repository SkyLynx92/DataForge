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
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Literal, Protocol

from fastapi import HTTPException, Request, status

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings

RateLimitBucket = Literal["upload", "compute", "explain", "report", "read_heavy"]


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
    """Thread-safe bounded in-memory sliding-window rate limiter for single-instance APIs."""

    def __init__(self, *, max_keys: int = 10_000, sweep_interval: int = 256) -> None:
        self._lock = threading.Lock()
        self._max_keys = max(1, max_keys)
        self._sweep_interval = max(1, sweep_interval)
        self._ops = 0
        self._events: OrderedDict[str, tuple[deque[float], float]] = OrderedDict()

    @property
    def active_key_count(self) -> int:
        """Return the number of currently tracked rate-limit keys."""
        with self._lock:
            return len(self._events)

    def _evict_expired_locked(self, now: float) -> None:
        expired_keys = [
            existing_key
            for existing_key, (bucket, key_window) in self._events.items()
            if not bucket or bucket[-1] <= now - key_window
        ]
        for existing_key in expired_keys:
            del self._events[existing_key]

    def check_and_increment(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitDecision:
        now = time.monotonic()
        window_float = float(window_seconds)
        cutoff = now - window_float
        with self._lock:
            self._ops += 1
            if self._ops % self._sweep_interval == 0:
                self._evict_expired_locked(now)

            entry = self._events.get(key)
            if entry is not None:
                bucket, _ = entry
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if not bucket:
                    del self._events[key]
                    entry = None

            if entry is None:
                if len(self._events) >= self._max_keys:
                    self._evict_expired_locked(now)
                    while len(self._events) >= self._max_keys:
                        public_key = next(
                            (k for k in self._events if k.startswith("public:")),
                            None,
                        )
                        if public_key is not None:
                            del self._events[public_key]
                            continue
                        if key.startswith("public:"):
                            return RateLimitDecision(
                                allowed=False,
                                limit=limit,
                                remaining=0,
                                retry_after_seconds=max(1, window_seconds),
                            )
                        self._events.popitem(last=False)
                bucket = deque()
                self._events[key] = (bucket, window_float)
            else:
                bucket = entry[0]
                self._events[key] = (bucket, window_float)

            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, math.ceil(window_float - (now - oldest)))
                self._events.move_to_end(key)
                return RateLimitDecision(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    retry_after_seconds=retry_after,
                )

            bucket.append(now)
            self._events.move_to_end(key)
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
        settings = _resolve_settings(request)
        limiter = InMemorySlidingWindowRateLimiter(max_keys=settings.rate_limit_max_keys)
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
        "read_heavy": settings.rate_limit_read_heavy_per_minute,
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


def _client_ip_key(request: Request, trusted_proxy_hops: int = 0) -> str:
    peer_ip = (
        request.client.host.strip() if request.client is not None and request.client.host else ""
    )
    if trusted_proxy_hops <= 0:
        return (peer_ip or "unknown")[:64]

    xff_raw = request.headers.get("X-Forwarded-For", "").strip()
    if not xff_raw:
        return (peer_ip or "unknown")[:64]

    xff_hops = [hop.strip() for hop in xff_raw.split(",") if hop.strip()]
    if not xff_hops:
        return (peer_ip or "unknown")[:64]

    if len(xff_hops) >= trusted_proxy_hops:
        return xff_hops[-trusted_proxy_hops][:64]
    return xff_hops[0][:64]


def check_public_rate_limit(request: Request) -> RateLimitDecision | None:
    """Check public/unauthenticated IP quota when rate limiting is enabled."""
    settings = _resolve_settings(request)
    if not settings.rate_limit_enabled:
        return None

    client_key = _client_ip_key(request, trusted_proxy_hops=settings.trusted_proxy_hops)
    return get_rate_limiter(request).check_and_increment(
        f"public:{client_key}",
        limit=settings.rate_limit_public_per_minute,
        window_seconds=settings.rate_limit_window_seconds,
    )
