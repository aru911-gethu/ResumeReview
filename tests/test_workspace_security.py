"""Request-boundary negative tests against the real middleware stack."""
from fastapi.testclient import TestClient
from forge_resume.main import app
from forge_resume import auth


def test_cross_origin_login_and_mutations_rejected():
    client = TestClient(app)
    auth.bootstrap_owner("owner", "a-strong-pass")
    body = {"username": "owner", "password": "a-strong-pass"}
    assert client.post("/api/auth/login", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/auth/login", json=body, headers={"Origin": "http://testserver"}).status_code == 200
    assert client.post("/api/settings", json={"backend": "api"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/settings", json={"backend": "api"}, headers={"Sec-Fetch-Site": "same-site", "X-Forge-Request": "same-origin"}).status_code == 403


def test_untrusted_host_rejected_before_authenticated_read():
    client = TestClient(app)
    response = client.get("/api/workspace/summary", headers={"Host": "evil.example"})
    assert response.status_code == 403


def test_public_signup_never_changes_user_count():
    client = TestClient(app)
    response = client.post("/api/auth/signup", json={"username": "visitor", "password": "a-strong-pass"})
    assert response.status_code == 403
    assert auth.count_users() == 0



def test_no_origin_and_no_request_header_rejected_even_with_session():
    client = TestClient(app)
    auth.bootstrap_owner("owner", "a-strong-pass")
    login = client.post("/api/auth/login", json={"username": "owner", "password": "a-strong-pass"})
    assert login.status_code == 200
    del client.headers["X-Forge-Request"]
    assert client.post("/api/settings", json={"backend": "api"}).status_code == 403
    assert client.get("/api/settings").status_code == 200


def test_untrusted_host_rejected_even_with_valid_origin():
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"username": "owner", "password": "a-strong-pass"},
                           headers={"Host": "evil.example", "Origin": "http://testserver"})
    assert response.status_code == 403
    assert response.json()["detail"] == "untrusted host"
