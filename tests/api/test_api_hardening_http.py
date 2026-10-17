"""HTTP hardening tests. Requires the api extra; executed on the target machine/gate.

Covers: bearer-token auth (401/403), health as the only public route,
artifact download gating on verified completion, and profile enforcement.
"""
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from sam.api.app import create_app
from sam.api.settings import get_settings

CSV = b"category,amount\nHardware,24.95\nSoftware,19.99\n"
TOKEN = "test-token-do-not-use-in-production"


@pytest.fixture
def make_client(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    def factory(token=None, profile=None):
        if token is not None:
            monkeypatch.setenv("SAM_AUTH_TOKEN", token)
        else:
            monkeypatch.delenv("SAM_AUTH_TOKEN", raising=False)
        if profile is not None:
            monkeypatch.setenv("SAM_PROFILE", profile)
        else:
            monkeypatch.delenv("SAM_PROFILE", raising=False)
        get_settings.cache_clear()
        return TestClient(create_app())
    yield factory
    get_settings.cache_clear()


def _header(token):
    return {"Authorization": f"Bearer {token}"}


def test_requests_without_token_rejected(make_client):
    with make_client(token=TOKEN) as client:
        assert client.get("/api/v1/tasks/missing").status_code == 401
        assert client.post("/api/v1/tasks", json={}).status_code == 401
        assert client.post("/api/v1/inference/generate",
                            json={"prompt": "x"}).status_code == 401


def test_wrong_token_rejected(make_client):
    with make_client(token=TOKEN) as client:
        assert client.get("/api/v1/capabilities",
                          headers=_header("wrong")).status_code == 401


def test_valid_token_accepted(make_client):
    with make_client(token=TOKEN) as client:
        assert client.get("/api/v1/capabilities",
                          headers=_header(TOKEN)).status_code == 200
        assert client.post("/api/v1/tasks", headers=_header(TOKEN),
                           json={"operation": "os.system", "input_id": "0" * 64,
                                 "idempotency_key": "x"}).status_code == 422


def test_health_is_public(make_client):
    with make_client(token=TOKEN) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


def test_local_profile_allows_unauthenticated(make_client):
    with make_client() as client:  # no token, profile=local
        assert client.get("/api/v1/capabilities").status_code == 200


def test_hybrid_worker_requires_token(make_client, monkeypatch):
    monkeypatch.delenv("SAM_AUTH_TOKEN", raising=False)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="SAM_AUTH_TOKEN"):
        create_app()


def test_artifact_download_gated_on_verified_task(make_client):
    with make_client(token=TOKEN) as client:
        headers = _header(TOKEN)
        upload = client.post("/api/v1/uploads", headers=headers,
                             files={"file": ("x.csv", CSV, "text/csv")})
        assert upload.status_code == 201
        input_id = upload.json()["input_id"]
        submitted = client.post("/api/v1/tasks", headers=headers, json={
            "operation": "csv_report", "input_id": input_id, "idempotency_key": "gate-1"})
        assert submitted.status_code == 202
        task_id = submitted.json()["task_id"]

        deadline = time.monotonic() + 30
        final = None
        while time.monotonic() < deadline:
            final = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()
            if final["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.1)
        assert final["state"] == "completed"
        artifact_id = final["result"]["candidate"]["artifact_id"]

        # Verified artifact from a completed task: servable.
        ok = client.get(f"/api/v1/artifacts/{artifact_id}/download",
                        params={"name": "report.pdf"}, headers=headers)
        assert ok.status_code == 200

        # Unregistered artifact with a file on disk: must be rejected (fail closed).
        from sam.tools.csv_report import folder
        rogue_dir = folder(str(uuid.uuid4()))
        rogue_dir.mkdir(parents=True)
        (rogue_dir / "report.pdf").write_bytes(b"%PDF-fake")
        rogue = client.get(f"/api/v1/artifacts/{rogue_dir.name}/download",
                            params={"name": "report.pdf"}, headers=headers)
        assert rogue.status_code == 404
