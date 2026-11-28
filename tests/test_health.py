"""Stage 0: the app boots and /health answers. Offline, no network, no model calls."""

from fastapi.testclient import TestClient

from forge_resume.main import app

client = TestClient(app)


def test_health_ok():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
