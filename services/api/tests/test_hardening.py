"""Security hardening tests: pluggable rate limiting, security headers, CORS, and prod docs."""

import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import Request
from fastapi.testclient import TestClient

from services.api.app.config import DEFAULT_CORS_ORIGINS, Settings
from services.api.app.main import create_app
from services.api.app.rate_limit import (
    InMemorySlidingWindowRateLimiter,
    RateLimitDecision,
    _client_ip_key,
)
from services.api.tests.test_analysis_api import InMemoryAnalysisJobRepository
from services.api.tests.test_datasets_api import (
    InMemoryDatasetRepository,
    InMemoryDatasetStorage,
    InMemoryProjectRepository,
    StubTokenVerifier,
)
from services.api.tests.test_experiments_api import InMemoryExperimentRepository
from services.api.tests.test_explanations_and_reports_api import InMemoryReportRepository
from services.worker.jobs import InlineJobRunner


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
                cors_origins="https://zelphi-workspace.vercel.app",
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


def _build_request(*, client_host: str | None, xff: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode("latin-1")))
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/health",
        "headers": headers,
        "client": (client_host, 12345) if client_host is not None else None,
    }
    return Request(scope)


def test_public_rate_limit_resists_xff_spoofing_and_honors_trusted_proxy_hops() -> None:
    """Verify rightmost trusted proxy hop extraction blocks leftmost XFF spoofing."""
    assert (
        _client_ip_key(
            _build_request(client_host="10.0.0.2", xff="1.2.3.4, 203.0.113.9"),
            trusted_proxy_hops=1,
        )
        == "203.0.113.9"
    )
    assert (
        _client_ip_key(
            _build_request(client_host="10.0.0.2", xff="1.2.3.4, 198.51.100.7, 10.0.0.1"),
            trusted_proxy_hops=2,
        )
        == "198.51.100.7"
    )
    assert (
        _client_ip_key(
            _build_request(client_host="192.0.2.50", xff="1.2.3.4, 203.0.113.9"),
            trusted_proxy_hops=0,
        )
        == "192.0.2.50"
    )
    assert (
        _client_ip_key(
            _build_request(client_host="192.0.2.51", xff="   "),
            trusted_proxy_hops=1,
        )
        == "192.0.2.51"
    )
    assert (
        _client_ip_key(
            _build_request(client_host=None, xff=None),
            trusted_proxy_hops=0,
        )
        == "unknown"
    )
    assert (
        _client_ip_key(
            _build_request(client_host=None, xff=None),
            trusted_proxy_hops=1,
        )
        == "unknown"
    )
    assert (
        _client_ip_key(
            _build_request(client_host="10.0.0.2", xff="198.51.100.7"),
            trusted_proxy_hops=2,
        )
        == "198.51.100.7"
    )

    # Default trusted_proxy_hops=0 ignores spoofed X-Forwarded-For headers when directly exposed
    direct_client = TestClient(
        create_app(
            Settings(
                _env_file=None,
                app_env="production",
                rate_limit_enabled=True,
                rate_limit_window_seconds=60,
                rate_limit_public_per_minute=2,
            )
        )
    )
    assert (
        direct_client.get("/health", headers={"X-Forwarded-For": "198.51.100.1"}).status_code == 200
    )
    assert (
        direct_client.get("/health", headers={"X-Forwarded-For": "198.51.100.2"}).status_code == 200
    )
    direct_blocked = direct_client.get("/health", headers={"X-Forwarded-For": "198.51.100.3"})
    assert direct_blocked.status_code == 429

    client = TestClient(
        create_app(
            Settings(
                _env_file=None,
                app_env="production",
                rate_limit_enabled=True,
                rate_limit_window_seconds=60,
                rate_limit_public_per_minute=2,
                trusted_proxy_hops=1,
            )
        )
    )
    for spoofed in ("198.51.100.1", "198.51.100.2"):
        resp = client.get("/health", headers={"X-Forwarded-For": f"{spoofed}, 203.0.113.42"})
        assert resp.status_code == 200

    blocked = client.get("/health", headers={"X-Forwarded-For": "198.51.100.3, 203.0.113.42"})
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "HTTP_429"


def test_in_memory_rate_limiter_bounds_memory_evicts_expired_and_is_thread_safe() -> None:
    """Verify bounded key capacity, expired-key eviction, and concurrent accuracy."""
    limiter = InMemorySlidingWindowRateLimiter(max_keys=5, sweep_interval=10)
    for idx in range(20):
        decision = limiter.check_and_increment(f"flood:{idx}", limit=5, window_seconds=60)
        assert decision.allowed is True
    assert limiter.active_key_count <= 5

    expiring_limiter = InMemorySlidingWindowRateLimiter(max_keys=10, sweep_interval=2)
    assert (
        expiring_limiter.check_and_increment("short:1", limit=1, window_seconds=1).allowed is True
    )
    assert (
        expiring_limiter.check_and_increment("short:2", limit=1, window_seconds=1).allowed is True
    )
    time.sleep(1.05)
    assert (
        expiring_limiter.check_and_increment("short:3", limit=1, window_seconds=60).allowed is True
    )
    assert (
        expiring_limiter.check_and_increment("short:4", limit=1, window_seconds=60).allowed is True
    )
    assert expiring_limiter.active_key_count == 2

    concurrent_limiter = InMemorySlidingWindowRateLimiter(max_keys=100)
    with ThreadPoolExecutor(max_workers=8) as pool:
        decisions = list(
            pool.map(
                lambda _: concurrent_limiter.check_and_increment(
                    "shared:user", limit=5, window_seconds=60
                ),
                range(20),
            )
        )
    assert sum(1 for d in decisions if d.allowed) == 5
    assert sum(1 for d in decisions if not d.allowed) == 15

    # Public-IP flood must not evict an active authenticated user bucket
    protected_limiter = InMemorySlidingWindowRateLimiter(max_keys=5, sweep_interval=100)
    assert protected_limiter.check_and_increment(
        "user:u1:upload", limit=2, window_seconds=60
    ).allowed
    assert protected_limiter.check_and_increment(
        "user:u1:upload", limit=2, window_seconds=60
    ).allowed
    assert not protected_limiter.check_and_increment(
        "user:u1:upload", limit=2, window_seconds=60
    ).allowed
    for idx in range(20):
        assert protected_limiter.check_and_increment(
            f"public:203.0.113.{idx}", limit=5, window_seconds=60
        ).allowed
    assert protected_limiter.active_key_count <= 5
    assert not protected_limiter.check_and_increment(
        "user:u1:upload", limit=2, window_seconds=60
    ).allowed

    # If all slots hold active user buckets, new public IP fails closed without eviction
    full_user_limiter = InMemorySlidingWindowRateLimiter(max_keys=3, sweep_interval=100)
    for idx in range(3):
        assert full_user_limiter.check_and_increment(
            f"user:u{idx}:upload", limit=1, window_seconds=60
        ).allowed
    pub_denied = full_user_limiter.check_and_increment(
        "public:198.51.100.9", limit=5, window_seconds=60
    )
    assert not pub_denied.allowed
    assert full_user_limiter.active_key_count == 3
    for idx in range(3):
        assert not full_user_limiter.check_and_increment(
            f"user:u{idx}:upload", limit=1, window_seconds=60
        ).allowed


def test_expensive_read_and_inspect_endpoints_enforce_rate_limits() -> None:
    """Verify every newly rate-limited preview, inspect, and export route enforces HTTP 429."""
    settings = Settings(
        _env_file=None,
        app_env="test",
        rate_limit_enabled=True,
        rate_limit_window_seconds=60,
        rate_limit_read_heavy_per_minute=2,
        rate_limit_compute_per_minute=3,
        rate_limit_report_per_minute=5,
        rate_limit_upload_per_minute=5,
    )
    app = create_app(settings)
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    app.state.dataset_repository = InMemoryDatasetRepository()
    app.state.dataset_storage = InMemoryDatasetStorage()
    app.state.artifact_storage = InMemoryDatasetStorage()
    app.state.analysis_job_repository = InMemoryAnalysisJobRepository()
    app.state.experiment_repository = InMemoryExperimentRepository()
    app.state.report_repository = InMemoryReportRepository()
    app.state.job_runner = InlineJobRunner()
    client = TestClient(app)

    headers = {"Authorization": "Bearer token-user-a"}
    proj_id = client.post("/api/v1/projects", headers=headers, json={"name": "RL Read"}).json()[
        "id"
    ]
    rows = "\n".join(f"{i},{i * 2},{'yes' if i % 2 == 0 else 'no'}" for i in range(1, 21))
    csv_bytes = f"x,y,label\n{rows}\n".encode()
    dataset_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        headers=headers,
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
    ).json()["id"]

    # Run profiling (compute #1) and a quick training experiment (compute #2)
    assert client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers).status_code == 202
    exp_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers,
        json={
            "name": "RL Exp",
            "task_type": "classification",
            "target_column": "label",
            "models": ["dummy_classifier"],
        },
    )
    assert exp_resp.status_code == 202
    experiment_id = exp_resp.json()["id"]

    report_resp = client.post(
        f"/api/v1/projects/{proj_id}/reports",
        headers=headers,
        json={"dataset_id": dataset_id, "report_type": "profile_eda", "include_ai_summary": False},
    )
    assert report_resp.status_code == 201
    report_id = report_resp.json()["id"]

    # Exhaust read_heavy quota (2 calls), then verify EVERY read_heavy route returns 429
    assert client.get(f"/api/v1/datasets/{dataset_id}/preview", headers=headers).status_code == 200
    assert client.get(f"/api/v1/reports/{report_id}/download", headers=headers).status_code == 200

    for path in (
        f"/api/v1/datasets/{dataset_id}/preview",
        f"/api/v1/reports/{report_id}/preview",
        f"/api/v1/reports/{report_id}/download",
        f"/api/v1/datasets/{dataset_id}/exports/analysis?format=json",
        f"/api/v1/experiments/{experiment_id}/exports/metrics?format=json",
        f"/api/v1/experiments/{experiment_id}/exports/model?acknowledge_security_warning=true",
    ):
        limited = client.get(path, headers=headers)
        assert limited.status_code == 429, f"Expected 429 for {path}, got {limited.status_code}"
        assert int(limited.headers["Retry-After"]) >= 1

    # target-inspect uses compute bucket (#3 passes, #4 returns 429)
    inspect_ok = client.post(
        f"/api/v1/datasets/{dataset_id}/target-inspect",
        headers=headers,
        json={"target_column": "label"},
    )
    assert inspect_ok.status_code == 200
    inspect_limited = client.post(
        f"/api/v1/datasets/{dataset_id}/target-inspect",
        headers=headers,
        json={"target_column": "label"},
    )
    assert inspect_limited.status_code == 429
    assert int(inspect_limited.headers["Retry-After"]) >= 1
