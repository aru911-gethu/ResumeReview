"""M1 auth: password hashing, users, sessions, and the auth routes. Offline, temp data dir."""

from fastapi.testclient import TestClient
import pytest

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
    admin = auth.bootstrap_owner("arun", "a-strong-pass")
    friend = auth.create_user("sam", "another-pass")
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

    # Public signup cannot claim admin; provision owner locally then log in.
    assert client.post("/api/auth/signup", json={"username": "intruder", "password": "a-strong-pass"}).status_code == 403
    user = auth.bootstrap_owner("arun", "a-strong-pass")
    assert user.role == "admin"
    resp = client.post("/api/auth/login", json={"username": "arun", "password": "a-strong-pass"})
    assert resp.status_code == 200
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
    auth.bootstrap_owner("arun", "a-strong-pass")
    resp = client.post("/api/auth/login", json={"username": "arun", "password": "nope"})
    assert resp.status_code == 401


def test_public_signup_disabled_before_and_after_owner():
    client = TestClient(app)
    data = {"username": "arun", "password": "a-strong-pass"}
    assert client.post("/api/auth/signup", json=data).status_code == 403
    auth.bootstrap_owner("arun", "a-strong-pass")
    assert client.post("/api/auth/signup", json=data).status_code == 403
    assert auth.count_users() == 1


def test_bootstrap_rejects_second_owner():
    auth.bootstrap_owner("first", "a-strong-pass")
    with pytest.raises(ValueError, match="already exists"):
        auth.bootstrap_owner("second", "a-strong-pass")
    assert auth.count_users() == 1


def COOKIE_SET(resp) -> bool:
    return any(c.lower().startswith("forge_session=") for c in resp.headers.get_list("set-cookie"))
