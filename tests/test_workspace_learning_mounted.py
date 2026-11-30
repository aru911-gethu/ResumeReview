"""Exact historical Learning source read under real auth and host middleware."""
import pytest
from fastapi.testclient import TestClient
from forge_resume import auth
from forge_resume.main import app


@pytest.mark.no_auth_override
def test_mounted_cited_source_read_requires_owner_and_honors_revocation():
    client = TestClient(app)
    assert client.get("/api/workspace/sessions/no/sources/no").status_code == 401
    owner = auth.bootstrap_owner("owner", "strong-passphrase")
    other = auth.create_user("other", "strong-passphrase")
    assert client.post("/api/auth/login", json={"username": owner.username, "password": "strong-passphrase"}).status_code == 200
    session = client.post("/api/workspace/sessions", json={"title": "Lesson", "text": "cited line", "publication": "private"})
    assert session.status_code == 200, session.text
    sid = session.json()["id"]
    source_id = session.json()["data"]["versions"][0]["transcript"]["source_id"]
    path = f"/api/workspace/sessions/{sid}/sources/{source_id}"
    assert client.get(path).json()["data"]["text"] == "cited line"
    assert client.get(path, headers={"Host": "untrusted.example"}).status_code == 403
    assert client.post("/api/auth/login", json={"username": other.username, "password": "strong-passphrase"}).status_code == 200
    assert client.get(path).status_code == 404
    assert client.post("/api/auth/login", json={"username": owner.username, "password": "strong-passphrase"}).status_code == 200
    revision = session.json()["revision"]
    revoked = client.post(f"/api/workspace/sessions/{sid}/revoke", json={"reason": "withdraw text", "confirm": True},
                          headers={"If-Match": str(revision)})
    assert revoked.status_code == 200, revoked.text
    denied = client.get(path)
    assert denied.status_code == 403 and "cited line" not in denied.text
