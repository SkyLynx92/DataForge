"""Security hardening tests: pluggable rate limiting, security headers, CORS, and prod docs."""

from fastapi.testclient import TestClient

from services.api.app.config import DEFAULT_CORS_ORIGINS, Settings
from services.api.app.main import create_app
from services.api.app.rate_limit import RateLimitDecision
from services.api.tests.test_datasets_api import (
    InMemoryDatasetRepository,
    InMemoryDatasetStorage,
    InMemoryProjectRepository,
    StubTokenVerifier,
)


class CountingCustomRateLimiter:
    """Custom RateLimitBackend demonstrating pluggability (e.g., Redis replacement)."""

    def __init__(self, *, allow: bool = True) -> None:
        self.calls: list[tuple[str, int, int]] = []
        self._allow = allow

    def check_and_increment(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitDecision:
        self.calls.append((key, limit, window_seconds))
        return RateLimitDecision(
            allowed=self._allow,
            limit=limit,
            remaining=limit - 1 if self._allow else 0,
            retry_after_seconds=0 if self._allow else 30,
        )


def test_security_headers_and_production_docs_disabled() -> None:
    """Verify security headers on responses and disabled API docs in production."""
    dev_client = TestClient(create_app(Settings(_env_file=None, app_env="development")))
    assert dev_client.get("/docs").status_code == 200
    assert dev_client.get("/openapi.json").status_code == 200

    prod_client = TestClient(
        create_app(
            Settings(
                _env_file=None,
                app_env="production",
                cors_origins="https://dataforge.vercel.app",
            )
        )
    )
    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/redoc").status_code == 404
    assert prod_client.get("/openapi.json").status_code == 404

    health = prod_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert health.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in health.headers["Permissions-Policy"]
    assert health.headers["Cache-Control"] == "no-store"


def test_cors_allows_default_origins_and_preflight_on_health_and_api() -> None:
    """Verify default Zelphi Vercel/local origins receive CORS headers on GET and OPTIONS."""
    client = TestClient(create_app(Settings(_env_file=None, app_env="production")))

    for origin in DEFAULT_CORS_ORIGINS:
        for path in ("/health", "/api/v1/health"):
            response = client.get(path, headers={"Origin": origin})
            assert response.status_code == 200
            assert response.headers.get("access-control-allow-origin") == origin
            assert response.headers.get("access-control-allow-credentials") == "true"

    for path in ("/health", "/api/v1/health", "/api/v1/projects"):
        for method in ("GET", "POST", "PATCH", "DELETE"):
            preflight = client.options(
                path,
                headers={
                    "Origin": "https://zelphi-workspace.vercel.app",
                    "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "Authorization, Content-Type",
                },
            )
            assert preflight.status_code == 200
            assert (
                preflight.headers.get("access-control-allow-origin")
                == "https://zelphi-workspace.vercel.app"
            )
            assert preflight.headers.get("access-control-allow-credentials") == "true"
            allowed_methods = preflight.headers.get("access-control-allow-methods", "")
            assert method in allowed_methods
            allowed_headers = preflight.headers.get("access-control-allow-headers", "").lower()
            assert "authorization" in allowed_headers
            assert "content-type" in allowed_headers


def test_cors_blocks_disallowed_origins_and_normalizes_settings() -> None:
    """Verify disallowed origins are rejected, wildcards ignored, and trailing slashes stripped."""
    settings = Settings(
        _env_file=None,
        app_env="production",
        cors_origins="*, https://custom-preview.vercel.app/ , https://zelphi-workspace.vercel.app/",
    )
    assert "*" not in settings.cors_origin_list
    assert "https://custom-preview.vercel.app" in settings.cors_origin_list
    assert settings.cors_origin_list.count("https://zelphi-workspace.vercel.app") == 1

    client = TestClient(create_app(settings))
    custom_get = client.get(
        "/api/v1/health",
        headers={"Origin": "https://custom-preview.vercel.app"},
    )
    assert custom_get.status_code == 200
    assert (
        custom_get.headers.get("access-control-allow-origin") == "https://custom-preview.vercel.app"
    )

    for disallowed_origin in ("https://evil.example.com", "https://other-app.vercel.app"):
        blocked_get = client.get(
            "/api/v1/health",
            headers={"Origin": disallowed_origin},
        )
        assert blocked_get.status_code == 200
        assert blocked_get.headers.get("access-control-allow-origin") is None

        blocked_options = client.options(
            "/api/v1/projects",
            headers={
                "Origin": disallowed_origin,
                "Access-Control-Request-Method": "POST",
            },
        )
        assert blocked_options.headers.get("access-control-allow-origin") is None


def test_cors_headers_preserved_on_rate_limit_response() -> None:
    """Verify CORSMiddleware is outermost and attaches headers even on early 429 responses."""
    client = TestClient(
        create_app(
            Settings(
                _env_file=None,
                app_env="production",
                rate_limit_enabled=True,
                rate_limit_window_seconds=60,
                rate_limit_public_per_minute=1,
            )
        )
    )
    origin = "https://zelphi-23aldnx9i-sklylnx92s-projects.vercel.app"
    first = client.get("/api/v1/health", headers={"Origin": origin})
    assert first.status_code == 200
    assert first.headers.get("access-control-allow-origin") == origin

    limited = client.get("/api/v1/health", headers={"Origin": origin})
    assert limited.status_code == 429
    assert limited.headers.get("access-control-allow-origin") == origin
    assert limited.headers.get("access-control-allow-credentials") == "true"


def test_per_user_and_public_rate_limiting_and_custom_backend() -> None:
    """Verify per-user isolation, unauthenticated IP rate limiting, and pluggable backend."""
    settings = Settings(
        _env_file=None,
        app_env="test",
        rate_limit_enabled=True,
        rate_limit_window_seconds=60,
        rate_limit_upload_per_minute=2,
        rate_limit_public_per_minute=3,
    )
    app = create_app(settings)
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    app.state.dataset_repository = InMemoryDatasetRepository()
    app.state.dataset_storage = InMemoryDatasetStorage()
    client = TestClient(app)

    # Public endpoint rate limit (3 per window)
    for _ in range(3):
        assert client.get("/health").status_code == 200
    limited_pub = client.get("/health")
    assert limited_pub.status_code == 429
    assert int(limited_pub.headers["Retry-After"]) >= 1
    assert limited_pub.json()["code"] == "HTTP_429"

    # Per-user upload rate limit (User A hits 429 on 3rd attempt; User B still allowed)
    headers_a = {"Authorization": "Bearer token-user-a"}
    headers_b = {"Authorization": "Bearer token-user-b"}
    proj_a = client.post("/api/v1/projects", headers=headers_a, json={"name": "RL A"}).json()["id"]
    proj_b = client.post("/api/v1/projects", headers=headers_b, json={"name": "RL B"}).json()["id"]

    csv_payload = b"a,b\n1,2\n3,4\n"
    for idx in range(2):
        res = client.post(
            f"/api/v1/projects/{proj_a}/datasets",
            headers=headers_a,
            files={"file": (f"ok_{idx}.csv", csv_payload, "text/csv")},
        )
        assert res.status_code == 201

    throttled_a = client.post(
        f"/api/v1/projects/{proj_a}/datasets",
        headers=headers_a,
        files={"file": ("blocked.csv", csv_payload, "text/csv")},
    )
    assert throttled_a.status_code == 429
    assert int(throttled_a.headers["Retry-After"]) >= 1

    ok_b = client.post(
        f"/api/v1/projects/{proj_b}/datasets",
        headers=headers_b,
        files={"file": ("user_b.csv", csv_payload, "text/csv")},
    )
    assert ok_b.status_code == 201

    # Pluggable custom RateLimitBackend (simulating Redis backend injection)
    custom_limiter = CountingCustomRateLimiter(allow=False)
    app.state.rate_limiter = custom_limiter
    custom_blocked = client.post(
        f"/api/v1/projects/{proj_b}/datasets",
        headers=headers_b,
        files={"file": ("custom.csv", csv_payload, "text/csv")},
    )
    assert custom_blocked.status_code == 429
    assert custom_blocked.headers["Retry-After"] == "30"
    assert len(custom_limiter.calls) == 1
    assert custom_limiter.calls[0][0].endswith(":upload")
