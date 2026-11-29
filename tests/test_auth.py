"""M1 auth: password hashing, users, sessions, and the auth routes. Offline, temp data dir."""

from fastapi.testclient import TestClient

from forge_resume import auth
from forge_resume.main import app


# --- password hashing -------------------------------------------------------

def test_hash_is_salted_and_verifies():
    h1 = auth.hash_password("correct horse battery")
    h2 = auth.hash_password("correct horse battery")
    assert h1 != h2  # random salt -> different hashes for the same password
    assert h1.startswith("pbkdf2_sha256$")
    assert auth.verify_password("correct horse battery", h1)
    assert not auth.verify_password("wrong", h1)


def test_verify_rejects_garbage_hash():
    assert not auth.verify_password("x", "not-a-real-hash")
    assert not auth.verify_password("x", "")


# --- users ------------------------------------------------------------------

def test_first_user_is_admin_rest_are_users():
    admin = auth.register("arun", "a-strong-pass")
    friend = auth.register("sam", "another-pass")
    assert admin.role == "admin"
    assert friend.role == "user"


def test_duplicate_username_rejected_case_insensitively():
    auth.create_user("Arun", "a-strong-pass")
    try:
        auth.create_user("arun", "different-pass")
        assert False, "expected a ValueError"
    except ValueError as err:
        assert "taken" in str(err)


def test_short_password_rejected():
    try:
        auth.create_user("arun", "short")
        assert False, "expected a ValueError"
    except ValueError as err:
        assert "at least" in str(err)


def test_authenticate():
    auth.create_user("arun", "a-strong-pass")
    assert auth.authenticate("arun", "a-strong-pass").username == "arun"
    assert auth.authenticate("arun", "wrong") is None
    assert auth.authenticate("nobody", "a-strong-pass") is None


# --- sessions ---------------------------------------------------------------

def test_session_round_trip_and_logout():
    user = auth.create_user("arun", "a-strong-pass")
    token = auth.create_session(user.id)
    assert auth.user_for_session(token).id == user.id
    auth.delete_session(token)
    assert auth.user_for_session(token) is None


def test_session_none_or_unknown():
    assert auth.user_for_session(None) is None
    assert auth.user_for_session("made-up-token") is None


# --- routes -----------------------------------------------------------------

def test_signup_login_me_logout_flow():
    client = TestClient(app)

    # sign up -> admin, cookie set, /me works
    resp = client.post("/api/auth/signup", json={"username": "arun", "password": "a-strong-pass"})
    assert resp.status_code == 200
    assert resp.json()["role"] == "admin"
    assert COOKIE_SET(resp)

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "arun"

    # logout -> /me now 401
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # log back in
    resp = client.post("/api/auth/login", json={"username": "arun", "password": "a-strong-pass"})
    assert resp.status_code == 200
    assert client.get("/api/auth/me").json()["username"] == "arun"


def test_me_requires_auth():
    assert TestClient(app).get("/api/auth/me").status_code == 401


def test_login_bad_password_401():
    client = TestClient(app)
    client.post("/api/auth/signup", json={"username": "arun", "password": "a-strong-pass"})
    resp = client.post("/api/auth/login", json={"username": "arun", "password": "nope"})
    assert resp.status_code == 401


def test_duplicate_signup_400():
    client = TestClient(app)
    client.post("/api/auth/signup", json={"username": "arun", "password": "a-strong-pass"})
    resp = client.post("/api/auth/signup", json={"username": "arun", "password": "x-strong-pass"})
    assert resp.status_code == 400


def COOKIE_SET(resp) -> bool:
    return any(c.lower().startswith("forge_session=") for c in resp.headers.get_list("set-cookie"))
