"""Offline login budgets, bounded credential work and real middleware negatives."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import importlib
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from forge_resume import auth, cli, profile
from forge_resume.main import app

pytestmark = pytest.mark.no_auth_override


def _clock(monkeypatch, value=1000.0):
    clock = [value]
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: clock[0]))
    return clock


def _limits():
    with closing(sqlite3.connect(profile.db_path())) as conn:
        return conn.execute("SELECT bucket, window_started, attempts FROM login_limits ORDER BY bucket").fetchall()


def test_peer_budget_persists_without_credentials_or_raw_address(monkeypatch):
    _clock(monkeypatch)
    for _ in range(auth.LOGIN_PEER_ATTEMPTS):
        auth.reserve_login_attempt("192.0.2.99")
    before = _limits()
    with pytest.raises(auth.LoginRateLimited) as error:
        auth.reserve_login_attempt("192.0.2.99")
    assert error.value.retry_after == auth.LOGIN_WINDOW_SECONDS
    assert _limits() == before
    assert len(before) == 2
    assert "192.0.2.99" not in repr(before)
    assert {row[2] for row in before} == {auth.LOGIN_PEER_ATTEMPTS}


def test_global_budget_blocks_peer_rotation(monkeypatch):
    _clock(monkeypatch)
    for number in range(auth.LOGIN_GLOBAL_ATTEMPTS):
        auth.reserve_login_attempt(f"192.0.2.{number}")
    with pytest.raises(auth.LoginRateLimited):
        auth.reserve_login_attempt("new-peer")
    assert len(_limits()) == auth.LOGIN_GLOBAL_ATTEMPTS + 1


def test_window_expiry_allows_recovery_and_prunes_old_peers(monkeypatch):
    clock = _clock(monkeypatch)
    for _ in range(auth.LOGIN_PEER_ATTEMPTS):
        auth.reserve_login_attempt("peer-a")
    clock[0] += auth.LOGIN_WINDOW_SECONDS - 0.25
    with pytest.raises(auth.LoginRateLimited) as error:
        auth.reserve_login_attempt("peer-a")
    assert error.value.retry_after == 1
    clock[0] += 0.25
    auth.reserve_login_attempt("peer-b")
    assert len(_limits()) == 2
    assert {row[2] for row in _limits()} == {1}


def test_success_and_username_rotation_do_not_reset_peer_budget(monkeypatch):
    _clock(monkeypatch)
    user = auth.bootstrap_owner("owner", "a-strong-pass")
    called = []
    monkeypatch.setattr(auth, "authenticate", lambda username, password: called.append(username) or user)
    client = TestClient(app)
    for number in range(auth.LOGIN_PEER_ATTEMPTS):
        response = client.post("/api/auth/login", json={"username": f"name-{number}", "password": "example"},
                               headers={"X-Forwarded-For": f"192.0.2.{number}"})
        assert response.status_code == 200, response.text
    blocked = client.post("/api/auth/login", json={"username": "owner", "password": "a-strong-pass"})
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == str(auth.LOGIN_WINDOW_SECONDS)
    assert "set-cookie" not in blocked.headers
    assert len(called) == auth.LOGIN_PEER_ATTEMPTS


def test_rate_limit_reservation_is_atomic_across_concurrent_connections(monkeypatch):
    _clock(monkeypatch)
    auth.init_db()

    def reserve(_):
        try:
            auth.reserve_login_attempt("same-peer")
            return True
        except auth.LoginRateLimited:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        accepted = list(pool.map(reserve, range(24)))
    assert sum(accepted) == auth.LOGIN_PEER_ATTEMPTS
    assert {row[2] for row in _limits()} == {auth.LOGIN_PEER_ATTEMPTS}


def test_login_limits_survive_module_reload(monkeypatch):
    _clock(monkeypatch)
    for _ in range(auth.LOGIN_PEER_ATTEMPTS):
        auth.reserve_login_attempt("same-peer")
    importlib.reload(auth)
    _clock(monkeypatch)
    with pytest.raises(auth.LoginRateLimited):
        auth.reserve_login_attempt("same-peer")


def test_missing_user_uses_current_password_cost(monkeypatch):
    calls = []
    monkeypatch.setattr(auth, "verify_password", lambda password, stored: calls.append((password, stored)) or False)
    assert auth.authenticate("missing", "wrong") is None
    assert len(calls) == 1
    assert int(calls[0][1].split("$")[1]) == auth.PBKDF2_ROUNDS
    assert calls[0][0] == "wrong"


def test_bad_credentials_still_return_generic_401_and_cross_origin_spends_no_budget(monkeypatch):
    _clock(monkeypatch)
    client = TestClient(app)
    denied = client.post("/api/auth/login", json={"username": "missing", "password": "wrong"},
                         headers={"Origin": "https://evil.example"})
    assert denied.status_code == 403
    with closing(sqlite3.connect(profile.db_path())) as conn:
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='login_limits'").fetchone() is None
    failed = client.post("/api/auth/login", json={"username": "missing", "password": "wrong"})
    assert failed.status_code == 401
    assert failed.json() == {"detail": "invalid username or password"}
    assert "set-cookie" not in failed.headers


def test_oversized_credentials_never_reach_password_work(monkeypatch):
    def forbidden(*args):
        raise AssertionError("password work must not run for oversized input")
    monkeypatch.setattr(auth, "authenticate", forbidden)
    client = TestClient(app)
    for body in ({"username": "x" * (auth.MAX_USERNAME_LEN + 1), "password": "example"},
                 {"username": "owner", "password": "x" * (auth.MAX_PASSWORD_LEN + 1)}):
        response = client.post("/api/auth/login", json=body)
        assert response.status_code == 422
        assert body["password"] not in response.text
        assert response.json() == {"detail": "Invalid credentials format or length."}


def test_storage_failure_fails_closed_before_password_work(monkeypatch):
    def unavailable(peer):
        raise sqlite3.OperationalError("private storage path")
    def forbidden(*args):
        raise AssertionError("must not authenticate without budget reservation")
    monkeypatch.setattr(auth, "reserve_login_attempt", unavailable)
    monkeypatch.setattr(auth, "authenticate", forbidden)
    response = TestClient(app).post("/api/auth/login", json={"username": "owner", "password": "example"})
    assert response.status_code == 503
    assert "private storage path" not in response.text
    assert "set-cookie" not in response.headers


def test_cli_server_does_not_trust_forwarded_peer_headers(monkeypatch):
    import uvicorn
    calls = []
    monkeypatch.setattr("sys.argv", ["forge", "serve"])
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append((args, kwargs)))
    cli.main()
    assert calls[0][1]["proxy_headers"] is False


def test_malformed_credentials_do_not_reflect_secret_input():
    marker = "private-password-marker"
    client = TestClient(app)
    for path in ("/api/auth/login", "/api/auth/signup"):
        response = client.post(path, json={"username": "owner", "password": {"secret": marker}})
        assert response.status_code == 422
        assert marker not in response.text


def test_prefixed_auth_keeps_origin_gate_and_credential_redaction():
    from fastapi import FastAPI
    parent = FastAPI()
    parent.mount("/local", app)
    client = TestClient(parent)
    marker = "private-prefix-password-marker"
    invalid = client.post("/local/api/auth/login", json={"username": "owner", "password": {"secret": marker}})
    assert invalid.status_code == 422
    assert marker not in invalid.text
    foreign = client.post("/local/api/auth/login", json={"username": "owner", "password": "example"},
                          headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403
    bad_host = client.get("/local/api/auth/me", headers={"Host": "evil.example"})
    assert bad_host.status_code == 403
