def test_health_and_model_metadata(client):
    live = client.get("/health/live")
    ready = client.get("/health/ready")
    model = client.get("/api/v1/models")
    assert live.status_code == 200
    assert ready.status_code == 200
    assert ready.json()["model_loaded"] is True
    assert model.status_code == 200
    assert model.json()["format"] == "ONNX"
    assert len(model.json()["feature_names"]) == 12


def test_predict_contract(client, application):
    response = client.post(
        "/api/v1/predict", json=application, headers={"X-Request-ID": "pytest-request"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert response.headers["X-Request-ID"] == "pytest-request"
    assert body["request_id"] == "pytest-request"
    assert 0 <= body["default_probability"] <= 1
    assert 0 <= body["default_score"] <= 1000
    assert body["decision"] in {"approve", "manual_review", "reject"}
    assert body["variant"] in {"active", "candidate"}
    assert body["model_version"]


def test_batch_prediction(client, application):
    response = client.post("/api/v1/predict/batch", json={"applications": [application] * 3})
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 3
    assert len(body["predictions"]) == 3
    assert len({item["request_id"] for item in body["predictions"]}) == 3


def test_domain_validation(client, application):
    application["age"] = 16
    response = client.post("/api/v1/predict", json=application)
    assert response.status_code == 422


def test_history_validation(client, application):
    application["age"] = 25
    application["employment_years"] = 20
    response = client.post("/api/v1/predict", json=application)
    assert response.status_code == 422


def test_extra_feature_rejected(client, application):
    application["passport_number"] = "not-allowed"
    response = client.post("/api/v1/predict", json=application)
    assert response.status_code == 422


def test_metrics_and_drift_status(client, application):
    client.post("/api/v1/predict", json=application)
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "credit_scoring_predictions_total" in metrics.text
    assert "credit_scoring_model_performance_decay" in metrics.text
    drift = client.get("/api/v1/drift/status")
    assert drift.status_code == 200
    assert drift.json()["status"] == "computed"
    assert drift.json()["drift_detected"] is True
