"""API tests for Milestone 4 preprocessing preview, persistence CRUD, and isolation."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from ml.preprocessing.config import PreprocessingConfig
from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings
from services.api.app.main import create_app
from services.api.app.schemas import PreprocessingConfigResponse
from services.api.tests.test_datasets_api import (
    InMemoryDatasetRepository,
    InMemoryDatasetStorage,
    InMemoryProjectRepository,
    StubTokenVerifier,
)


class InMemoryPreprocessingConfigRepository:
    """Owner-scoped in-memory preprocessing config store mirroring PostgreSQL RLS."""

    def __init__(self) -> None:
        self._rows: dict[UUID, PreprocessingConfigResponse] = {}

    def create(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        name: str,
        config: PreprocessingConfig,
        summary_json: dict[str, Any] | None = None,
        is_default: bool = False,
    ) -> PreprocessingConfigResponse:
        dataset_rows = [
            r for r in self._rows.values() if r.dataset_id == dataset_id and r.owner_id == user.id
        ]
        next_version = max((r.version for r in dataset_rows), default=0) + 1
        if is_default:
            for r in dataset_rows:
                self._rows[r.id] = r.model_copy(update={"is_default": False})
        now = datetime.now(UTC)
        created = PreprocessingConfigResponse(
            id=uuid4(),
            dataset_id=dataset_id,
            owner_id=user.id,
            name=name,
            version=next_version,
            config_json=config,
            summary_json=summary_json,
            is_default=is_default,
            created_at=now,
            updated_at=now,
        )
        self._rows[created.id] = created
        return created

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[PreprocessingConfigResponse]:
        items = [
            r for r in self._rows.values() if r.owner_id == user.id and r.dataset_id == dataset_id
        ]
        items.sort(key=lambda r: (r.is_default, r.created_at), reverse=True)
        return items[offset : offset + limit]

    def get_for_user(
        self,
        user: AuthenticatedUser,
        config_id: UUID,
    ) -> PreprocessingConfigResponse | None:
        item = self._rows.get(config_id)
        if item is None or item.owner_id != user.id:
            return None
        return item

    def update(
        self,
        user: AuthenticatedUser,
        config_id: UUID,
        *,
        name: str | None = None,
        config: PreprocessingConfig | None = None,
        summary_json: dict[str, Any] | None = None,
        is_default: bool | None = None,
    ) -> PreprocessingConfigResponse | None:
        existing = self.get_for_user(user, config_id)
        if existing is None:
            return None
        if is_default is True:
            for r in list(self._rows.values()):
                if r.dataset_id == existing.dataset_id and r.owner_id == user.id:
                    self._rows[r.id] = r.model_copy(update={"is_default": False})
        updates: dict[str, Any] = {"updated_at": datetime.now(UTC)}
        if name is not None:
            updates["name"] = name
        if config is not None:
            updates["config_json"] = config
        if summary_json is not None:
            updates["summary_json"] = summary_json
        if is_default is not None:
            updates["is_default"] = is_default
        updated = existing.model_copy(update=updates)
        self._rows[config_id] = updated
        return updated

    def delete(self, user: AuthenticatedUser, config_id: UUID) -> bool:
        existing = self.get_for_user(user, config_id)
        if existing is None:
            return False
        del self._rows[config_id]
        return True


def _build_test_client() -> tuple[
    TestClient, dict[str, str], dict[str, str], InMemoryDatasetStorage
]:
    app = create_app(
        Settings(
            _env_file=None, supabase_url="https://example.supabase.co", supabase_anon_key="anon"
        )
    )
    storage = InMemoryDatasetStorage()
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    app.state.dataset_repository = InMemoryDatasetRepository()
    app.state.dataset_storage = storage
    app.state.preprocessing_config_repository = InMemoryPreprocessingConfigRepository()
    return (
        TestClient(app),
        {"Authorization": "Bearer token-user-a"},
        {"Authorization": "Bearer token-user-b"},
        storage,
    )


def _upload_sample_dataset(client: TestClient, headers: dict[str, str]) -> str:
    proj = client.post("/api/v1/projects", headers=headers, json={"name": "Prep Proj"}).json()
    csv_bytes = (
        b"id,age,salary,city,target\n"
        b"1,22,50000,NYC,0\n"
        b"2,25,55000,LA,1\n"
        b"3,,60000,NYC,0\n"
        b"4,30,65000,SF,1\n"
        b"5,35,70000,,0\n"
        b"6,40,75000,LA,1\n"
        b"7,45,80000,NYC,0\n"
        b"8,50,250000,Boston,1\n"
        b"8,50,250000,Boston,1\n"
        b"9,28,62000,SF,0\n"
    )
    ds = client.post(
        f"/api/v1/projects/{proj['id']}/datasets",
        headers=headers,
        files={"file": ("clean_me.csv", csv_bytes, "text/csv")},
    )
    assert ds.status_code == 201
    return str(ds.json()["id"])


def test_preview_save_update_delete_and_immutable_original_storage() -> None:
    """Verify full Milestone 4 preview, CRUD persistence, and original storage immutability."""
    client, headers_a, _, storage = _build_test_client()
    dataset_id = _upload_sample_dataset(client, headers_a)
    original_snapshot = dict(storage.objects)

    preview_payload = {
        "config": {
            "target_column": "target",
            "drop_columns": ["id"],
            "drop_duplicates": True,
            "missing_row_policy": "keep",
            "numeric_imputation": "median",
            "numeric_scaling": "standard",
            "categorical_imputation": "most_frequent",
            "categorical_encoding": "onehot",
            "outlier_method": "iqr_clip",
            "outlier_iqr_multiplier": 1.5,
            "test_size": 0.2,
            "random_seed": 42,
        },
        "preview_limit": 20,
    }
    preview_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing/preview",
        headers=headers_a,
        json=preview_payload,
    )
    assert preview_resp.status_code == 200
    body = preview_resp.json()
    assert body["summary"]["fitted_on_train_only"] is True
    assert body["summary"]["duplicates_removed"] == 1
    assert len(body["output_columns"]) >= 3
    assert len(body["train_preview_rows"]) == body["summary"]["train_rows"]
    assert len(body["test_preview_rows"]) == body["summary"]["test_rows"]

    save_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing",
        headers=headers_a,
        json={
            "name": "Baseline Clean & OneHot",
            "config": preview_payload["config"],
            "is_default": True,
        },
    )
    assert save_resp.status_code == 201
    saved = save_resp.json()
    config_id = saved["id"]
    assert saved["version"] == 1
    assert saved["is_default"] is True
    assert saved["summary_json"]["fitted_on_train_only"] is True

    list_resp = client.get(f"/api/v1/datasets/{dataset_id}/preprocessing", headers=headers_a)
    assert list_resp.status_code == 200
    assert list_resp.json()["count"] == 1

    patch_resp = client.patch(
        f"/api/v1/preprocessing/{config_id}",
        headers=headers_a,
        json={"name": "Renamed Clean Config"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Renamed Clean Config"

    del_resp = client.delete(f"/api/v1/preprocessing/{config_id}", headers=headers_a)
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/preprocessing/{config_id}", headers=headers_a).status_code == 404
    # Original dataset file in storage must remain byte-for-byte untouched
    assert storage.objects == original_snapshot


def test_cross_user_isolation_and_validation_errors() -> None:
    """Verify User B cannot preview/read/create/update/delete User A configs and 422 on bad cols."""
    client, headers_a, headers_b, _ = _build_test_client()
    dataset_id = _upload_sample_dataset(client, headers_a)

    bad_preview = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing/preview",
        headers=headers_a,
        json={"config": {"target_column": "nonexistent_col"}},
    )
    assert bad_preview.status_code == 422

    saved = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing",
        headers=headers_a,
        json={"name": "Alice Config", "config": {"target_column": "target"}},
    )
    assert saved.status_code == 201
    config_id = saved.json()["id"]

    # Unauthenticated check
    assert client.get(f"/api/v1/datasets/{dataset_id}/preprocessing").status_code == 401

    # Cross-user checks must return 404
    assert (
        client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/preview",
            headers=headers_b,
            json={"config": {"target_column": "target"}},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing",
            headers=headers_b,
            json={"name": "Intrude", "config": {"target_column": "target"}},
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/datasets/{dataset_id}/preprocessing", headers=headers_b).status_code
        == 404
    )
    assert client.get(f"/api/v1/preprocessing/{config_id}", headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/api/v1/preprocessing/{config_id}",
            headers=headers_b,
            json={"name": "Hijacked"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/preprocessing/{config_id}", headers=headers_b).status_code == 404


def test_export_cleaned_csv_get_and_post_security_and_content() -> None:
    """Verify GET and POST cleaned CSV export routes enforce auth/ownership and stream CSV."""
    client, headers_a, headers_b, _ = _build_test_client()
    dataset_id = _upload_sample_dataset(client, headers_a)
    other_dataset_id = _upload_sample_dataset(client, headers_a)

    cfg = {
        "target_column": "target",
        "drop_columns": ["id"],
        "drop_duplicates": True,
        "missing_row_policy": "keep",
        "numeric_imputation": "median",
        "numeric_scaling": "standard",
        "categorical_imputation": "most_frequent",
        "categorical_encoding": "onehot",
        "outlier_method": "iqr_clip",
        "outlier_iqr_multiplier": 1.5,
    }
    saved = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing",
        headers=headers_a,
        json={"name": "Exportable Config", "config": cfg},
    )
    assert saved.status_code == 201
    config_id = saved.json()["id"]

    # Unauthenticated returns 401
    assert (
        client.get(
            f"/api/v1/datasets/{dataset_id}/preprocessing/{config_id}/export-csv"
        ).status_code
        == 401
    )
    assert (
        client.post(f"/api/v1/datasets/{dataset_id}/preprocessing/export-csv", json=cfg).status_code
        == 401
    )

    # Cross-user returns 404
    assert (
        client.get(
            f"/api/v1/datasets/{dataset_id}/preprocessing/{config_id}/export-csv",
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/export-csv",
            headers=headers_b,
            json=cfg,
        ).status_code
        == 404
    )

    # Mismatched dataset_id / config_id returns 404
    assert (
        client.get(
            f"/api/v1/datasets/{other_dataset_id}/preprocessing/{config_id}/export-csv",
            headers=headers_a,
        ).status_code
        == 404
    )

    # Valid GET export
    get_export = client.get(
        f"/api/v1/datasets/{dataset_id}/preprocessing/{config_id}/export-csv",
        headers=headers_a,
    )
    assert get_export.status_code == 200
    assert get_export.headers["content-type"].startswith("text/csv")
    assert (
        get_export.headers["content-disposition"] == 'attachment; filename="clean_me_cleaned.csv"'
    )
    lines = [line for line in get_export.text.strip().splitlines() if line]
    assert lines[0] == "age,salary,city,target"
    assert len(lines) == 10  # header + 9 deduplicated rows (down from 10)
    assert "city_NYC" not in lines[0]

    # Valid POST export
    post_export = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing/export-csv",
        headers=headers_a,
        json=cfg,
    )
    assert post_export.status_code == 200
    assert post_export.headers["content-type"].startswith("text/csv")
    assert (
        post_export.headers["content-disposition"] == 'attachment; filename="clean_me_cleaned.csv"'
    )
    assert post_export.text == get_export.text
