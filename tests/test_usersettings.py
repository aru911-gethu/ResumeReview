"""Per-user settings: encrypted API key, backend choice, isolation (offline, temp data_dir)."""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from forge_resume import auth, llm, profile, usersettings
from forge_resume.config import settings
from forge_resume.main import app, current_user


def _raw(user_id):
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            "SELECT api_key_enc FROM user_settings WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row[0] if row else None


def test_api_key_round_trip_is_encrypted_at_rest():
    usersettings.set_api_key(1, "sk-ant-secret")
    assert usersettings.get_api_key(1) == "sk-ant-secret"
    raw = _raw(1)
    assert isinstance(raw, str)
    assert raw
    assert raw != "sk-ant-secret"
    assert "sk-ant-secret" not in raw


def test_get_api_key_none_for_unknown_and_after_clear():
    assert usersettings.get_api_key(99) is None
    usersettings.set_api_key(1, "sk-ant-secret")
    usersettings.clear_api_key(1)
    assert usersettings.get_api_key(1) is None
    assert usersettings.get_settings(1)["has_key"] is False


def test_model_default_set_and_invalid():
    assert usersettings.get_model(1) == usersettings.default_model()
    usersettings.set_model(1, "claude-opus-5-5")
    assert usersettings.get_model(1) == "claude-opus-5-5"
    with pytest.raises(ValueError):
        usersettings.set_model(1, "gpt-nope")
    assert usersettings.get_model(1) == "claude-opus-5-5"


def test_set_model_keeps_backend_and_key():
    usersettings.set_backend(1, "subscription")
    usersettings.set_api_key(1, "sk-ant-secret")
    usersettings.set_model(1, "claude-haiku-5-5")
    assert usersettings.get_backend(1) == "subscription"
    assert usersettings.get_api_key(1) == "sk-ant-secret"
    assert usersettings.get_model(1) == "claude-haiku-5-5"


def test_backend_default_set_and_invalid():
    assert usersettings.get_backend(1) == "api"
    usersettings.set_backend(1, "subscription")
    assert usersettings.get_backend(1) == "subscription"
    with pytest.raises(ValueError):
        usersettings.set_backend(1, "bogus")
    assert usersettings.get_backend(1) == "subscription"


def test_set_api_key_keeps_backend_and_set_backend_keeps_key():
    usersettings.set_backend(1, "subscription")
    usersettings.set_api_key(1, "sk-ant-secret")
    assert usersettings.get_backend(1) == "subscription"
    usersettings.set_backend(1, "api")
    assert usersettings.get_api_key(1) == "sk-ant-secret"


def test_get_settings_has_key_flag():
    s = usersettings.get_settings(1)
    assert s["backend"] == "api"
    assert s["has_key"] is False
    assert s["model"] == usersettings.default_model()
    assert s["models"] == list(usersettings.MODELS)
    usersettings.set_api_key(1, "k")
    assert usersettings.get_settings(1)["has_key"] is True


def test_fernet_key_file_created_and_reused():
    usersettings.set_api_key(1, "sk-ant-secret")
    key_path = settings.data_dir / "fernet.key"
    assert key_path.exists()
    before = key_path.read_bytes()
    usersettings.set_api_key(1, "sk-ant-other")
    assert usersettings.get_api_key(1) == "sk-ant-other"
    assert key_path.read_bytes() == before


def test_keys_are_isolated_per_user():
    usersettings.set_api_key(1, "key-one")
    assert usersettings.get_api_key(2) is None
    assert usersettings.get_settings(2)["has_key"] is False
    usersettings.set_api_key(2, "key-two")
    assert usersettings.get_api_key(1) == "key-one"
    assert usersettings.get_api_key(2) == "key-two"


# --- routes -----------------------------------------------------------------

def test_get_settings_route_default():
    r = TestClient(app).get("/api/settings")
    assert r.status_code == 200
    body = r.json()
    assert body["backend"] == "api"
    assert body["has_key"] is False
    assert body["model"] == usersettings.default_model()
    assert body["models"] == list(usersettings.MODELS)


def test_post_model_choice():
    client = TestClient(app)
    r = client.post("/api/settings", json={"model": "claude-opus-5-5"})
    assert r.status_code == 200
    assert r.json()["model"] == "claude-opus-5-5"
    assert client.get("/api/settings").json()["model"] == "claude-opus-5-5"


def test_post_bad_model_400():
    client = TestClient(app)
    r = client.post("/api/settings", json={"model": "gpt-nope"})
    assert r.status_code == 400
    assert client.get("/api/settings").json()["model"] == usersettings.default_model()


def test_post_subscription_as_admin():
    client = TestClient(app)
    r = client.post("/api/settings", json={"backend": "subscription"})
    assert r.status_code == 200
    assert r.json()["backend"] == "subscription"
    assert client.get("/api/settings").json()["backend"] == "subscription"


def test_post_api_key_not_echoed():
    r = TestClient(app).post("/api/settings", json={"api_key": "sk-test"})
    assert r.status_code == 200
    assert r.json()["has_key"] is True
    assert "sk-test" not in r.text
    assert usersettings.get_api_key(1) == "sk-test"


def test_post_blank_key_ignored_and_bad_backend_400():
    client = TestClient(app)
    r = client.post("/api/settings", json={"api_key": "   "})
    assert r.status_code == 200
    assert r.json()["has_key"] is False
    r = client.post("/api/settings", json={"backend": "bogus"})
    assert r.status_code == 400
    assert usersettings.get_backend(1) == "api"


def test_non_admin_cannot_set_subscription():
    prev = app.dependency_overrides.get(current_user)
    app.dependency_overrides[current_user] = lambda: auth.User(id=2, username="friend", role="user")
    try:
        r = TestClient(app).post("/api/settings", json={"backend": "subscription"})
        assert r.status_code == 403
        assert usersettings.get_backend(2) == "api"
    finally:
        if prev is None:
            app.dependency_overrides.pop(current_user, None)
        else:
            app.dependency_overrides[current_user] = prev


@pytest.mark.no_auth_override
def test_non_admin_subscription_forced_to_api_in_context(monkeypatch):
    c1 = TestClient(app)
    auth.bootstrap_owner("boss", "correct-horse-1")
    assert c1.post("/api/auth/login", json={"username": "boss", "password": "correct-horse-1"}).status_code == 200
    c2 = TestClient(app)
    friend_id = auth.create_user("friend", "correct-horse-1").id
    assert c2.post("/api/auth/login", json={"username": "friend", "password": "correct-horse-1"}).status_code == 200
    usersettings.set_backend(friend_id, "subscription")
    calls = []
    monkeypatch.setattr(llm, "set_context", lambda backend, api_key, model=None: calls.append((backend, api_key)))
    r = c2.get("/api/settings")
    assert r.status_code == 200
    assert calls and calls[-1][0] == "api"
