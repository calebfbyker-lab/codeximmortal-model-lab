"""HTTP integration tests. Requires the api extra; executed on the target machine/gate.

Covers the full loop: upload -> submit -> background execution -> verified artifacts.
"""
import io
import time

from fastapi.testclient import TestClient

from sam.api.app import create_app

CSV = b"category,amount\nHardware,24.95\nSoftware,19.99\n"


def submit_csv(client, key):
    upload = client.post("/api/v1/uploads",
                         files={"file": ("expenses.csv", io.BytesIO(CSV), "text/csv")})
    assert upload.status_code == 201, upload.text
    input_id = upload.json()["input_id"]
    response = client.post("/api/v1/tasks", json={
        "operation": "csv_report", "input_id": input_id, "idempotency_key": key})
    assert response.status_code == 202, response.text
    body = response.json()
    assert "lease_token" not in body and "lease_owner" not in body
    return body["task_id"]


def wait_terminal(client, task_id, timeout=30):
    deadline = time.monotonic() + timeout
    body = None
    while time.monotonic() < deadline:
        body = client.get(f"/api/v1/tasks/{task_id}").json()
        if body["state"] in ("completed", "failed", "cancelled"):
            return body
        time.sleep(0.1)
    raise AssertionError(f"task did not finish: {body}")


def test_full_http_loop():
    with TestClient(create_app()) as client:
        task_id = submit_csv(client, "loop-1")
        final = wait_terminal(client, task_id)
        assert final["state"] == "completed"
        assert final["result"]["verification"]["passed"] is True
        artifact = final["result"]["candidate"]["artifact_id"]
        download = client.get(f"/api/v1/artifacts/{artifact}/download",
                              params={"name": "report.pdf"})
        assert download.status_code == 200
        assert download.content[:4] == b"%PDF"


def test_unknown_operation_is_422():
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/tasks", json={
            "operation": "os.system", "input_id": "0" * 64, "idempotency_key": "x"})
        assert response.status_code == 422


def test_unknown_task_is_404():
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/tasks/missing").status_code == 404


def test_rejects_invalid_upload():
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/uploads",
                               files={"file": ("x.csv", io.BytesIO(b"nope,nope\n"), "text/csv")})
        assert response.status_code == 422


def test_artifact_download_rejects_unknown_file():
    with TestClient(create_app()) as client:
        task_id = submit_csv(client, "dl-1")
        final = wait_terminal(client, task_id)
        artifact = final["result"]["candidate"]["artifact_id"]
        response = client.get(f"/api/v1/artifacts/{artifact}/download",
                              params={"name": "../tasks.sqlite3"})
        assert response.status_code == 404


def test_sse_endpoint_streams_to_done():
    with TestClient(create_app()) as client:
        task_id = submit_csv(client, "sse-1")
        wait_terminal(client, task_id)
        with client.stream("GET", f"/api/v1/tasks/{task_id}/events") as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
            assert b"task.done" in body
            assert b"task.claimed" in body
