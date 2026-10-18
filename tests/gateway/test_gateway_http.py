"""Gateway HTTP tests: requires fastapi/httpx; executed on the gate machine.

Covers: token-only access, submit validation, full submit -> claim -> result
-> download flow, lease-token enforcement, and fail-closed artifact gating.
"""
import base64

import pytest
from fastapi.testclient import TestClient

from gateway.app import create_app

TOKEN = "test-token-do-not-use-in-production"
CSV = base64.b64encode(b"category,amount\nHardware,24.95\n").decode()


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SAM_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("GATEWAY_DB_PATH", str(tmp_path / "gateway.sqlite3"))
    with TestClient(create_app()) as test_client:
        yield test_client


def auth(**extra):
    return {"Authorization": f"Bearer {TOKEN}", **extra}


def test_health_public(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_unauthenticated_rejected(client):
    assert client.get("/api/v1/tasks/anything").status_code == 401
    assert client.post("/api/v1/tasks", json={}).status_code == 401
    assert client.post("/worker/claim", json={"worker_id": "w"}).status_code == 401


def test_wrong_token_rejected(client):
    assert client.get("/api/v1/tasks/" + "0" * 36,
                       headers=auth(Authorization="Bearer wrong")).status_code == 401


def test_submit_validation(client):
    assert client.post("/api/v1/tasks", headers=auth(), json={
        "operation": "os.system", "csv_base64": CSV,
        "idempotency_key": "x"}).status_code == 422
    assert client.post("/api/v1/tasks", headers=auth(), json={
        "operation": "csv_report", "csv_base64": "not-base64!!",
        "idempotency_key": "x"}).status_code == 422
    huge = base64.b64encode(b"x" * (1_048_577)).decode()
    assert client.post("/api/v1/tasks", headers=auth(), json={
        "operation": "csv_report", "csv_base64": huge,
        "idempotency_key": "x"}).status_code == 422


def test_idempotent_submit(client):
    body = {"operation": "csv_report", "csv_base64": CSV, "idempotency_key": "same"}
    first = client.post("/api/v1/tasks", headers=auth(), json=body).json()
    second = client.post("/api/v1/tasks", headers=auth(), json=body).json()
    assert first["task_id"] == second["task_id"]
    assert first["created"] is True and second["created"] is False


def test_full_flow_submit_claim_result_download(client):
    submitted = client.post("/api/v1/tasks", headers=auth(), json={
        "operation": "csv_report", "csv_base64": CSV,
        "idempotency_key": "flow-1"}).json()
    task_id = submitted["task_id"]

    claimed = client.post("/worker/claim", headers=auth(),
                          json={"worker_id": "home-worker"}).json()
    assert claimed["claimed"] is True
    assert claimed["task_id"] == task_id
    assert claimed["attempt"] == 1

    # Artifact download before completion: fail closed.
    assert client.get(f"/api/v1/tasks/{task_id}/artifacts/report.pdf",
                      headers=auth()).status_code == 404

    result = client.post(f"/worker/result/{task_id}", headers=auth(), json={
        "lease_token": claimed["lease_token"],
        "result": {"verification": {"passed": True}},
        "artifacts_base64": {"report.pdf": base64.b64encode(b"%PDF-1.4").decode()}})
    assert result.status_code == 200

    # A second result for the same task: rejected (lease consumed).
    again = client.post(f"/worker/result/{task_id}", headers=auth(), json={
        "lease_token": claimed["lease_token"], "result": {}})
    assert again.status_code == 409

    status = client.get(f"/api/v1/tasks/{task_id}", headers=auth()).json()
    assert status["state"] == "completed"

    download = client.get(f"/api/v1/tasks/{task_id}/artifacts/report.pdf",
                           headers=auth())
    assert download.status_code == 200
    assert download.content == b"%PDF-1.4"


def test_worker_fail_path(client):
    submitted = client.post("/api/v1/tasks", headers=auth(), json={
        "operation": "csv_report", "csv_base64": CSV,
        "idempotency_key": "fail-1"}).json()
    claimed = client.post("/worker/claim", headers=auth(),
                          json={"worker_id": "home-worker"}).json()
    failed = client.post(f"/worker/fail/{submitted['task_id']}", headers=auth(), json={
        "lease_token": claimed["lease_token"], "error": {"code": "worker_crash"}})
    assert failed.status_code == 200
    status = client.get(f"/api/v1/tasks/{submitted['task_id']}",
                        headers=auth()).json()
    assert status["state"] == "failed"
    assert status["error"]["code"] == "worker_crash"
