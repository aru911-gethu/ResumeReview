"""Discovery routes in the real app honor authentication, owner boundary and origin gate."""
import pytest
from fastapi.testclient import TestClient

from forge_resume import auth
from forge_resume.main import app


@pytest.mark.no_auth_override
def test_mounted_discovery_requires_login_and_trusted_origin():
    client = TestClient(app)
    assert client.get("/api/workspace/discovery/coverage").status_code == 401
    assert client.get("/api/workspace/discovery/reminders").status_code == 401
    assert client.post("/api/workspace/discovery/sources", json={"name": "A", "capability": "manual_import"}).status_code == 401
    auth.bootstrap_owner("owner", "strong-passphrase")
    assert client.post("/api/auth/login", json={"username": "owner", "password": "strong-passphrase"}).status_code == 200
    denied = client.post("/api/workspace/discovery/sources", json={"name": "A", "capability": "manual_import"},
                         headers={"Origin": "https://evil.example"})
    assert denied.status_code == 403
    created = client.post("/api/workspace/discovery/sources", json={"name": "Manual list", "capability": "manual_import", "enabled": True})
    assert created.status_code == 201, created.text
    assert client.get("/api/workspace/discovery/coverage").json()["sources"][0]["name"] == "Manual list"


@pytest.mark.no_auth_override
def test_mounted_discovery_is_private_to_owner():
    client = TestClient(app)
    owner = auth.bootstrap_owner("owner", "strong-passphrase")
    second = auth.create_user("other", "strong-passphrase")
    assert client.post("/api/auth/login", json={"username": owner.username, "password": "strong-passphrase"}).status_code == 200
    source = client.post("/api/workspace/discovery/sources", json={"name": "Private source", "capability": "manual_import"}).json()
    assert client.post("/api/auth/login", json={"username": second.username, "password": "strong-passphrase"}).status_code == 200
    assert client.get("/api/workspace/discovery/sources").json() == []
    assert client.get("/api/workspace/discovery/reminders").json() == []
    response = client.patch(f"/api/workspace/discovery/sources/{source['id']}", headers={"If-Match": '"1"'}, json={"name": "Stolen"})
    assert response.status_code == 404
