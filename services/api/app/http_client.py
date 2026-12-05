"""Shared HTTP request helper with bounded retries for transient transport failures."""

import time
from typing import Any

import httpx


def request_with_retry(
    method: str,
    url: str,
    *,
    client: httpx.Client | None = None,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    json: dict[str, Any] | None = None,
    content: bytes | None = None,
    timeout: float = 20.0,
    max_attempts: int = 3,
    retry_read: bool = False,
) -> httpx.Response:
    """Execute an HTTP request, retrying transient Windows/TLS socket failures.

    When an explicit `client` is injected (e.g., unit-test `MockTransport`),
    executes a single direct request without extra sleeps or transport wrapping.
    """
    if client is not None:
        return client.request(
            method,
            url,
            headers=headers,
            params=params,
            json=json,
            content=content,
        )

    is_read_method = method.upper() in {"GET", "HEAD"}
    retryable_exceptions: tuple[type[httpx.HTTPError], ...]
    if is_read_method or retry_read:
        retryable_exceptions = (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.RemoteProtocolError,
            httpx.ReadError,
        )
    else:
        retryable_exceptions = (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.RemoteProtocolError,
        )

    last_exc: httpx.HTTPError | None = None
    attempts = max(1, max_attempts)
    for attempt in range(1, attempts + 1):
        try:
            transport = httpx.HTTPTransport(retries=2)
            with httpx.Client(timeout=timeout, transport=transport) as transient_client:
                return transient_client.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    json=json,
                    content=content,
                )
        except retryable_exceptions as exc:
            last_exc = exc
            if attempt >= attempts:
                raise
            time.sleep(0.25 * attempt)

    if last_exc is not None:  # pragma: no cover
        raise last_exc
    raise RuntimeError("Unreachable state in request_with_retry")  # pragma: no cover
