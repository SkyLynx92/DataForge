"""API tests for interactive inference schema extraction and single-row prediction."""

from services.api.tests.test_experiments_api import _build_client, _upload_training_csv


def test_inference_schema_and_predict_classification_and_regression() -> None:
    """Verify inference schema, predictions, auth (401), isolation (404), and status guards."""
    client, headers_a, headers_b, _ = _build_client()
    _, dataset_id = _upload_training_csv(client, headers_a)

    # Train classification experiment
    cls_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Churn Classifier",
            "task_type": "classification",
            "target_column": "churn",
            "models": ["logistic_regression"],
        },
    )
    assert cls_resp.status_code == 202
    cls_id = cls_resp.json()["id"]

    # Train regression experiment
    reg_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Score Regressor",
            "task_type": "regression",
            "target_column": "score",
            "models": ["ridge_regression"],
        },
    )
    assert reg_resp.status_code == 202
    reg_id = reg_resp.json()["id"]

    # Train failed experiment to test non-succeeded guard
    fail_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Invalid Target Run",
            "task_type": "regression",
            "target_column": "churn",
            "models": ["ridge_regression"],
        },
    )
    assert fail_resp.status_code == 202
    fail_id = fail_resp.json()["id"]

    # Unauthenticated requests return 401
    assert client.get(f"/api/v1/experiments/{cls_id}/inference-schema").status_code == 401
    assert (
        client.post(f"/api/v1/experiments/{cls_id}/predict", json={"inputs": {}}).status_code == 401
    )

    # Cross-user isolation returns 404
    assert (
        client.get(f"/api/v1/experiments/{cls_id}/inference-schema", headers=headers_b).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/experiments/{cls_id}/predict",
            headers=headers_b,
            json={"inputs": {}},
        ).status_code
        == 404
    )

    # Non-succeeded experiment returns 422
    assert (
        client.get(f"/api/v1/experiments/{fail_id}/inference-schema", headers=headers_a).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/experiments/{fail_id}/predict",
            headers=headers_a,
            json={"inputs": {}},
        ).status_code
        == 422
    )

    # Classification inference schema
    schema_resp = client.get(f"/api/v1/experiments/{cls_id}/inference-schema", headers=headers_a)
    assert schema_resp.status_code == 200
    schema_body = schema_resp.json()
    assert schema_body["experiment_id"] == cls_id
    assert schema_body["task_type"] == "classification"
    assert schema_body["target_column"] == "churn"
    assert schema_body["classes"] == ["no", "yes"]
    assert schema_body["feature_importance_method"] == "coefficients"
    assert isinstance(schema_body["feature_importances"], list)
    assert len(schema_body["feature_importances"]) >= 1
    feature_map = {f["name"]: f for f in schema_body["features"]}
    assert set(feature_map) == {"age", "salary", "city", "score"}
    assert feature_map["city"]["kind"] == "categorical"
    assert set(feature_map["city"]["options"]) == {"LA", "NYC"}

    # Classification prediction
    pred_resp = client.post(
        f"/api/v1/experiments/{cls_id}/predict",
        headers=headers_a,
        json={"inputs": {"age": 44, "salary": 95000, "city": "NYC", "score": 42.0}},
    )
    assert pred_resp.status_code == 200
    pred_body = pred_resp.json()
    assert pred_body["predicted_value"] in {"yes", "no"}
    assert isinstance(pred_body["probabilities"], list)
    assert abs(sum(p["probability"] for p in pred_body["probabilities"]) - 1.0) < 1e-4
    assert isinstance(pred_body["contributions"], list)
    assert len(pred_body["contributions"]) >= 1
    assert {"feature", "value", "baseline_value", "impact", "direction"} <= set(
        pred_body["contributions"][0]
    )

    # Invalid numeric value returns 422
    bad_input_resp = client.post(
        f"/api/v1/experiments/{cls_id}/predict",
        headers=headers_a,
        json={"inputs": {"age": "abc", "salary": 50000}},
    )
    assert bad_input_resp.status_code == 422

    # Regression inference schema + prediction
    reg_schema = client.get(f"/api/v1/experiments/{reg_id}/inference-schema", headers=headers_a)
    assert reg_schema.status_code == 200
    assert reg_schema.json()["classes"] is None
    assert reg_schema.json()["feature_importance_method"] == "coefficients"
    assert len(reg_schema.json()["feature_importances"]) >= 1

    reg_pred = client.post(
        f"/api/v1/experiments/{reg_id}/predict",
        headers=headers_a,
        json={"inputs": {"age": 30, "salary": 60000, "city": "LA", "churn": "no"}},
    )
    assert reg_pred.status_code == 200
    reg_body = reg_pred.json()
    assert isinstance(reg_body["predicted_value"], (int, float))
    assert reg_body["probabilities"] is None
    assert isinstance(reg_body["contributions"], list)

    # SGDClassifier inference schema + calibrated probabilities + local drivers
    sgd_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "SGD Classifier",
            "task_type": "classification",
            "target_column": "churn",
            "models": ["sgd_classifier"],
        },
    )
    assert sgd_resp.status_code == 202
    sgd_id = sgd_resp.json()["id"]

    sgd_schema = client.get(f"/api/v1/experiments/{sgd_id}/inference-schema", headers=headers_a)
    assert sgd_schema.status_code == 200
    assert sgd_schema.json()["feature_importance_method"] == "coefficients"
    assert len(sgd_schema.json()["feature_importances"]) >= 1

    sgd_pred = client.post(
        f"/api/v1/experiments/{sgd_id}/predict",
        headers=headers_a,
        json={"inputs": {"age": 48, "salary": 98000, "city": "NYC", "score": 45.0}},
    )
    assert sgd_pred.status_code == 200
    sgd_body = sgd_pred.json()
    assert isinstance(sgd_body["probabilities"], list)
    assert abs(sum(p["probability"] for p in sgd_body["probabilities"]) - 1.0) < 1e-4
    assert isinstance(sgd_body["contributions"], list)
