"""HTTP shell tests. Requires the api extra (fastapi + httpx) to run."""
from fastapi.testclient import TestClient

from sam.api.app import create_app
from sam.api.settings import get_settings


def make_client() -> TestClient:
    return TestClient(create_app())


def test_health():
    response = make_client().get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["network_mode"] == "offline"
    assert isinstance(body["version"], str) and body["version"]


def test_capabilities_report_registered_operation():
    body = make_client().get("/api/v1/capabilities").json()
    assert body["operations"] == [
        {"name": "csv_report", "retry_safe": True, "execution": "local_worker"}
    ]
    assert body["network_modes"] == ["offline"]
    assert body["event_streaming"] is True
    assert body["inference"]["available"] is False


def test_openapi_schema_is_client_generatable():
    response = make_client().get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/capabilities" in paths
    assert "/api/v1/tasks" in paths
    assert "/api/v1/uploads" in paths


def test_cors_preflight_allows_configured_dev_origin():
    origin = get_settings().allowed_origins[0]
    response = make_client().options(
        "/api/v1/health",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_cors_preflight_rejects_unknown_origin():
    response = make_client().options(
        "/api/v1/health",
        headers={"Origin": "http://attacker.example", "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 400


def test_unknown_route_is_404():
    assert make_client().get("/api/v1/does-not-exist").status_code == 404
