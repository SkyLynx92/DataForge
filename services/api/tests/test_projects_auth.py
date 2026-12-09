"""Authorization, isolation, validation, and repository tests for Milestone 1."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from services.api.app.auth import AuthenticatedUser, SupabaseTokenVerifier
from services.api.app.config import Settings
from services.api.app.main import create_app
from services.api.app.repositories.projects import SupabaseProjectRepository
from services.api.app.schemas import (
    ProjectCreateRequest,
    ProjectResponse,
    ProjectUpdateRequest,
)

USER_A_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_B_ID = UUID("22222222-2222-2222-2222-222222222222")


class StubTokenVerifier:
    """In-memory bearer token verifier for isolated API tests."""

    def __init__(self) -> None:
        self._users: dict[str, AuthenticatedUser] = {
            "token-user-a": AuthenticatedUser(
                id=USER_A_ID,
                email="alice@example.com",
                display_name="Alice",
                access_token="token-user-a",
            ),
            "token-user-b": AuthenticatedUser(
                id=USER_B_ID,
                email="bob@example.com",
                display_name="Bob",
                access_token="token-user-b",
            ),
        }

    def verify_token(self, token: str) -> AuthenticatedUser:
        user = self._users.get(token)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user


class InMemoryProjectRepository:
    """Owner-scoped in-memory project store mirroring PostgreSQL RLS rules."""

    def __init__(self) -> None:
        self._rows: dict[UUID, ProjectResponse] = {}

    def create(self, user: AuthenticatedUser, payload: ProjectCreateRequest) -> ProjectResponse:
        now = datetime.now(UTC)
        project = ProjectResponse(
            id=uuid4(),
            owner_id=user.id,
            name=payload.name,
            description=payload.description,
            created_at=now,
            updated_at=now,
            archived_at=None,
        )
        self._rows[project.id] = project
        return project

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ProjectResponse]:
        owned = [
            row
            for row in self._rows.values()
            if row.owner_id == user.id and (include_archived or row.archived_at is None)
        ]
        owned.sort(key=lambda row: row.created_at, reverse=True)
        return owned[offset : offset + limit]

    def get_for_user(self, user: AuthenticatedUser, project_id: UUID) -> ProjectResponse | None:
        project = self._rows.get(project_id)
        if project is None or project.owner_id != user.id:
            return None
        return project

    def update_for_user(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        payload: ProjectUpdateRequest,
    ) -> ProjectResponse | None:
        existing = self.get_for_user(user, project_id)
        if existing is None:
            return None

        now = datetime.now(UTC)
        archived_at = existing.archived_at
        if "archived" in payload.model_fields_set:
            archived_at = now if payload.archived else None

        updated = existing.model_copy(
            update={
                "name": (
                    payload.name
                    if "name" in payload.model_fields_set and payload.name is not None
                    else existing.name
                ),
                "description": (
                    payload.description
                    if "description" in payload.model_fields_set
                    else existing.description
                ),
                "archived_at": archived_at,
                "updated_at": now,
            }
        )
        self._rows[project_id] = updated
        return updated

    def delete_for_user(self, user: AuthenticatedUser, project_id: UUID) -> bool:
        existing = self.get_for_user(user, project_id)
        if existing is None:
            return False
        del self._rows[project_id]
        return True


def _make_client() -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="test"))
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    return TestClient(app)


def test_unauthenticated_requests_are_rejected() -> None:
    """Auth and project routes require a valid Bearer token."""
    client = _make_client()
    project_id = uuid4()

    for method, path, body in [
        ("GET", "/api/v1/auth/me", None),
        ("GET", "/api/v1/projects", None),
        ("POST", "/api/v1/projects", {"name": "Churn Analysis"}),
        ("GET", f"/api/v1/projects/{project_id}", None),
        ("PATCH", f"/api/v1/projects/{project_id}", {"name": "Renamed"}),
        ("DELETE", f"/api/v1/projects/{project_id}", None),
    ]:
        response = client.request(method, path, json=body)
        assert response.status_code == 401
        assert response.headers.get("WWW-Authenticate") == "Bearer"
        payload = response.json()
        assert payload["code"] == "HTTP_401"
        assert payload["request_id"]

    bad_scheme = client.get("/api/v1/projects", headers={"Authorization": "Basic abc"})
    assert bad_scheme.status_code == 401
    assert bad_scheme.headers.get("WWW-Authenticate") == "Bearer"

    bad_token = client.get("/api/v1/projects", headers={"Authorization": "Bearer expired"})
    assert bad_token.status_code == 401
    assert bad_token.headers.get("WWW-Authenticate") == "Bearer"


def test_auth_me_returns_current_user() -> None:
    """GET /api/v1/auth/me returns the verified user's profile fields."""
    client = _make_client()
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer token-user-a"})
    assert response.status_code == 200
    assert response.json() == {
        "id": str(USER_A_ID),
        "email": "alice@example.com",
        "display_name": "Alice",
    }


def test_project_crud_and_archive_flow() -> None:
    """Authenticated user can create, list, fetch, rename, archive, and restore a project."""
    client = _make_client()
    headers = {"Authorization": "Bearer token-user-a"}

    created = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "  Customer Churn  ", "description": "  Quarterly baseline  "},
    )
    assert created.status_code == 201
    project = created.json()
    project_id = project["id"]
    assert project["owner_id"] == str(USER_A_ID)
    assert project["name"] == "Customer Churn"
    assert project["description"] == "Quarterly baseline"
    assert project["archived_at"] is None

    listed = client.get("/api/v1/projects", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["items"][0]["id"] == project_id

    fetched = client.get(f"/api/v1/projects/{project_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Customer Churn"

    renamed = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=headers,
        json={"name": "Customer Churn v2", "archived": True},
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Customer Churn v2"
    assert renamed.json()["archived_at"] is not None

    active_only = client.get("/api/v1/projects", headers=headers)
    assert active_only.json()["count"] == 0

    with_archived = client.get("/api/v1/projects?include_archived=true", headers=headers)
    assert with_archived.json()["count"] == 1

    restored = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=headers,
        json={"archived": False},
    )
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None


def test_cross_user_project_isolation() -> None:
    """User B cannot list, read, or modify User A's project."""
    client = _make_client()
    headers_a = {"Authorization": "Bearer token-user-a"}
    headers_b = {"Authorization": "Bearer token-user-b"}

    created = client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"name": "Private Research"},
    )
    assert created.status_code == 201
    project_id = created.json()["id"]

    list_b = client.get("/api/v1/projects?include_archived=true", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json()["items"] == []

    get_b = client.get(f"/api/v1/projects/{project_id}", headers=headers_b)
    assert get_b.status_code == 404

    patch_b = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=headers_b,
        json={"name": "Hijacked Name"},
    )
    assert patch_b.status_code == 404

    verify_a = client.get(f"/api/v1/projects/{project_id}", headers=headers_a)
    assert verify_a.status_code == 200
    assert verify_a.json()["name"] == "Private Research"


def test_project_validation_errors() -> None:
    """Blank names, empty updates, invalid UUIDs, and bad pagination return 422."""
    client = _make_client()
    headers = {"Authorization": "Bearer token-user-a"}

    blank_name = client.post("/api/v1/projects", headers=headers, json={"name": "   "})
    assert blank_name.status_code == 422
    assert blank_name.json()["code"] == "VALIDATION_ERROR"

    empty_patch = client.patch(f"/api/v1/projects/{uuid4()}", headers=headers, json={})
    assert empty_patch.status_code == 422

    bad_uuid = client.get("/api/v1/projects/not-a-uuid", headers=headers)
    assert bad_uuid.status_code == 422

    bad_limit = client.get("/api/v1/projects?limit=0", headers=headers)
    assert bad_limit.status_code == 422


def test_supabase_verifier_and_repository_forward_user_jwt_only() -> None:
    """Supabase HTTP adapter forwards user Bearer token + anon key, never service-role key."""
    captured_requests: list[httpx.Request] = []
    sample_project_id = str(uuid4())
    now_iso = "2026-12-04T05:00:00Z"

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        if request.url.path == "/auth/v1/user":
            return httpx.Response(
                200,
                json={
                    "id": str(USER_A_ID),
                    "email": "alice@example.com",
                    "user_metadata": {"display_name": "Alice"},
                },
            )
        if request.url.path == "/rest/v1/profiles" and request.method == "POST":
            return httpx.Response(201)
        if request.url.path == "/rest/v1/projects" and request.method == "POST":
            body: dict[str, Any] = json.loads(request.content.decode("utf-8"))
            assert body["owner_id"] == str(USER_A_ID)
            return httpx.Response(
                201,
                json=[
                    {
                        "id": sample_project_id,
                        "owner_id": str(USER_A_ID),
                        "name": body["name"],
                        "description": body["description"],
                        "created_at": now_iso,
                        "updated_at": now_iso,
                        "archived_at": None,
                    }
                ],
            )
        if request.url.path == "/rest/v1/projects" and request.method == "GET":
            assert request.url.params.get("owner_id") == f"eq.{USER_A_ID}"
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    settings = Settings(
        _env_file=None,
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_anon_key="public-anon-key",
        supabase_service_role_key="top-secret-service-role-key",
    )
    mock_client = httpx.Client(transport=httpx.MockTransport(handler))

    verifier = SupabaseTokenVerifier(settings=settings, client=mock_client)
    user = verifier.verify_token("user-jwt-token")
    assert user.id == USER_A_ID

    repo = SupabaseProjectRepository(settings=settings, client=mock_client)
    created = repo.create(user, ProjectCreateRequest(name="RLS Verified"))
    assert str(created.id) == sample_project_id

    listed = repo.list_for_user(user)
    assert listed == []

    for req in captured_requests:
        assert req.headers["apikey"] == "public-anon-key"
        assert req.headers["authorization"] == "Bearer user-jwt-token"
        assert "top-secret-service-role-key" not in str(req.headers)


def test_client_supplied_owner_id_is_ignored_on_create_and_update() -> None:
    """Backend ignores client-supplied owner_id and derives ownership strictly from verified JWT."""
    client = _make_client()
    headers_b = {"Authorization": "Bearer token-user-b"}

    created = client.post(
        "/api/v1/projects",
        headers=headers_b,
        json={"name": "Spoof Attempt", "owner_id": str(USER_A_ID)},
    )
    assert created.status_code == 201
    project = created.json()
    assert project["owner_id"] == str(USER_B_ID)

    updated = client.patch(
        f"/api/v1/projects/{project['id']}",
        headers=headers_b,
        json={"name": "Still Owned By B", "owner_id": str(USER_A_ID)},
    )
    assert updated.status_code == 200
    assert updated.json()["owner_id"] == str(USER_B_ID)
    assert updated.json()["name"] == "Still Owned By B"


def test_supabase_repository_maps_4xx_status_codes() -> None:
    """PostgREST 4xx client errors map to 4xx HTTP errors rather than 502."""
    settings = Settings(
        _env_file=None,
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_anon_key="public-anon-key",
    )
    user = AuthenticatedUser(id=USER_A_ID, email="alice@example.com", access_token="user-jwt")

    cases = [
        (400, 422),
        (409, 409),
        (422, 422),
        (406, 400),
        (500, 502),
    ]
    for upstream_status, expected_status in cases:

        def make_handler(code: int) -> httpx.MockTransport:
            def _handle(_request: httpx.Request) -> httpx.Response:
                return httpx.Response(code, json={"message": "upstream failure"})

            return httpx.MockTransport(_handle)

        client = httpx.Client(transport=make_handler(upstream_status))
        repo = SupabaseProjectRepository(settings=settings, client=client)
        with pytest.raises(HTTPException) as exc_info:
            repo.list_for_user(user)
        assert exc_info.value.status_code == expected_status


def test_unconfigured_supabase_fails_closed_with_503() -> None:
    """Missing Supabase config returns HTTP 503 rather than bypassing auth."""
    client = TestClient(
        create_app(Settings(_env_file=None, app_env="test", supabase_url="", supabase_anon_key=""))
    )
    response = client.get("/api/v1/projects", headers={"Authorization": "Bearer some-token"})
    assert response.status_code == 503
    assert response.json()["code"] == "HTTP_503"


def test_delete_project_cleans_up_storage_and_enforces_isolation() -> None:
    """Owner delete returns 204 and cleans dataset/model/report storage; User B gets 404."""
    from services.api.tests.test_analysis_api import InMemoryAnalysisJobRepository
    from services.api.tests.test_datasets_api import (
        InMemoryDatasetRepository,
        InMemoryDatasetStorage,
    )
    from services.api.tests.test_experiments_api import InMemoryExperimentRepository
    from services.api.tests.test_explanations_and_reports_api import InMemoryReportRepository
    from services.worker.jobs import InlineJobRunner

    app = create_app(Settings(_env_file=None, app_env="test"))
    dataset_storage = InMemoryDatasetStorage()
    artifact_storage = InMemoryDatasetStorage()
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    app.state.dataset_repository = InMemoryDatasetRepository()
    app.state.analysis_job_repository = InMemoryAnalysisJobRepository()
    app.state.experiment_repository = InMemoryExperimentRepository()
    app.state.report_repository = InMemoryReportRepository()
    app.state.dataset_storage = dataset_storage
    app.state.artifact_storage = artifact_storage
    app.state.job_runner = InlineJobRunner()
    client = TestClient(app)

    headers_a = {"Authorization": "Bearer token-user-a"}
    headers_b = {"Authorization": "Bearer token-user-b"}

    project_id = client.post(
        "/api/v1/projects", headers=headers_a, json={"name": "Disposable Project"}
    ).json()["id"]

    rows = "\n".join(f"{i},{i * 2},{'yes' if i % 2 == 0 else 'no'}" for i in range(1, 21))
    csv_bytes = f"x,y,label\n{rows}\n".encode()
    dataset = client.post(
        f"/api/v1/projects/{project_id}/datasets",
        headers=headers_a,
        files={"file": ("churn.csv", csv_bytes, "text/csv")},
    ).json()
    dataset_id = dataset["id"]
    dataset_path = dataset["storage_path"]

    assert (
        client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a).status_code == 202
    )
    exp_created = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Baseline",
            "task_type": "classification",
            "target_column": "label",
            "models": ["dummy_classifier"],
        },
    )
    assert exp_created.status_code == 202
    exp = client.get(f"/api/v1/experiments/{exp_created.json()['id']}", headers=headers_a).json()
    model_path = exp["artifact_path"]
    assert model_path is not None

    report = client.post(
        f"/api/v1/projects/{project_id}/reports",
        headers=headers_a,
        json={
            "dataset_id": dataset_id,
            "experiment_id": exp["id"],
            "report_type": "full",
            "include_ai_summary": False,
        },
    ).json()
    report_path = report["storage_path"]

    assert dataset_path in dataset_storage.objects
    assert model_path in artifact_storage.objects
    assert report_path in artifact_storage.objects

    # User B cannot delete User A's project and cannot disturb storage objects
    forbidden_del = client.delete(f"/api/v1/projects/{project_id}", headers=headers_b)
    assert forbidden_del.status_code == 404
    assert dataset_path in dataset_storage.objects
    assert model_path in artifact_storage.objects
    assert report_path in artifact_storage.objects

    # Owner deletes project -> 204 and storage artifacts are removed
    deleted = client.delete(f"/api/v1/projects/{project_id}", headers=headers_a)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/projects/{project_id}", headers=headers_a).status_code == 404
    assert dataset_path not in dataset_storage.objects
    assert model_path not in artifact_storage.objects
    assert report_path not in artifact_storage.objects

    # Deleting a missing/already-deleted project returns 404
    assert client.delete(f"/api/v1/projects/{project_id}", headers=headers_a).status_code == 404


def test_supabase_project_repository_delete_for_user() -> None:
    """SupabaseProjectRepository.delete_for_user sends owner-filtered DELETE and handles rows."""
    sample_id = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    user = AuthenticatedUser(id=USER_A_ID, email="alice@example.com", access_token="user-jwt")
    settings = Settings(
        _env_file=None,
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_anon_key="public-anon-key",
    )

    def handler_found(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.path == "/rest/v1/projects"
        assert request.url.params.get("id") == f"eq.{sample_id}"
        assert request.url.params.get("owner_id") == f"eq.{USER_A_ID}"
        assert request.headers.get("prefer") == "return=representation"
        return httpx.Response(200, json=[{"id": str(sample_id)}])

    repo_found = SupabaseProjectRepository(
        settings=settings, client=httpx.Client(transport=httpx.MockTransport(handler_found))
    )
    assert repo_found.delete_for_user(user, sample_id) is True

    repo_missing = SupabaseProjectRepository(
        settings=settings,
        client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=[]))),
    )
    assert repo_missing.delete_for_user(user, sample_id) is False
