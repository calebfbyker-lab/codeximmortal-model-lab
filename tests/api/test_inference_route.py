"""HTTP inference-route tests. Requires the api extra; executed on the target machine/gate."""
from fastapi.testclient import TestClient

from sam.api.app import create_app


def test_generate_unconfigured_is_503():
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/inference/generate",
                               json={"prompt": "def ", "max_new_tokens": 4})
        assert response.status_code == 503
        assert "SAM_INFERENCE_CHECKPOINT" in response.json()["detail"]


def test_capabilities_reports_unconfigured_inference():
    with TestClient(create_app()) as client:
        body = client.get("/api/v1/capabilities").json()
        assert body["inference"]["available"] is False


def test_generate_validates_body():
    with TestClient(create_app()) as client:
        assert client.post("/api/v1/inference/generate",
                           json={"prompt": "", "max_new_tokens": 4}).status_code == 422
        assert client.post("/api/v1/inference/generate",
                           json={"prompt": "def ", "max_new_tokens": 999}).status_code == 422
