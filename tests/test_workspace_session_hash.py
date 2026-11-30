"""Session tokens at rest (TECHNICAL-DESIGN 11.3): only digests are stored. Offline, temp data dir."""

import hashlib
import secrets
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from forge_resume import auth, profile
from forge_resume.main import app


def _rows():
    with closing(sqlite3.connect(profile.db_path())) as conn:
        return conn.execute("SELECT token, user_id, expires_at FROM sessions ORDER BY token").fetchall()


def _execute(sql, params=()):
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(sql, params)
        conn.commit()


def _digest(token):
    return "sha256$" + hashlib.sha256(token.encode("ascii")).hexdigest()


def _future(days=3):
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def _past():
    return (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()


def _legacy(user_id, expires_at=None):
    """Insert a session the way the pre-hashing code did: the raw cookie token as the key."""
    auth.init_db()
    token = secrets.token_urlsafe(32)
    _execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
             (token, user_id, expires_at or _future()))
    return token


@pytest.fixture
def user():
    return auth.create_user("arun", "a-strong-pass")


def test_new_session_stores_only_the_digest(user):
    token = auth.create_session(user.id)
    rows = _rows()
    assert rows[0][0] == _digest(token) and rows[0][1] == user.id and len(rows) == 1
    assert token not in rows[0][0]
    assert token.encode("ascii") not in profile.db_path().read_bytes()
    assert auth.user_for_session(token).id == user.id


def test_stored_digest_is_not_a_bearer_credential(user):
    auth.create_session(user.id)
    stored = _rows()[0][0]
    for candidate in (stored, stored.removeprefix("sha256$"), stored.removeprefix("sha256$")[:43]):
        assert auth.user_for_session(candidate) is None
        auth.delete_session(candidate)
    assert _rows()[0][0] == stored


def test_logout_removes_the_digest_row(user):
    keep = auth.create_session(user.id)
    token = auth.create_session(user.id)
    auth.delete_session(token)
    assert auth.user_for_session(token) is None
    assert [row[0] for row in _rows()] == [_digest(keep)]
    assert auth.user_for_session(keep).id == user.id


def test_expired_session_is_rejected_and_removed(user):
    token = auth.create_session(user.id)
    _execute("UPDATE sessions SET expires_at = ?", (_past(),))
    assert auth.user_for_session(token) is None
    assert _rows() == []


def test_unreadable_expiry_fails_closed_without_deleting(user):
    token = auth.create_session(user.id)
    for bad in ("not-a-date", "2099-01-01T00:00:00"):
        _execute("UPDATE sessions SET expires_at = ?", (bad,))
        assert auth.user_for_session(token) is None
        assert _rows() == [(_digest(token), user.id, bad)]


@pytest.mark.parametrize("value", [
    None, "", "made-up-token", "a" * 42, "a" * 44, "a" * 42 + "!", "a" * 42 + "$", "é" * 43,
    " " + "a" * 42, "a" * 43 + "\n", b"a" * 43, 12345,
])
def test_malformed_credentials_are_rejected_without_side_effects(user, value):
    token = auth.create_session(user.id)
    before = _rows()
    assert auth.user_for_session(value) is None
    auth.delete_session(value)
    assert _rows() == before
    assert auth.user_for_session(token).id == user.id


def test_random_well_formed_token_is_rejected(user):
    auth.create_session(user.id)
    before = _rows()
    assert auth.user_for_session(secrets.token_urlsafe(32)) is None
    assert _rows() == before


def test_valid_legacy_token_upgrades_once_keeping_owner_and_expiry(user):
    other = auth.create_user("sam", "another-pass")
    expires, other_expires = _future(5), _future(2)
    token = _legacy(user.id, expires)
    untouched = _legacy(other.id, other_expires)
    assert auth.user_for_session(token).id == user.id
    assert set(_rows()) == {(_digest(token), user.id, expires), (untouched, other.id, other_expires)}
    assert auth.user_for_session(token).id == user.id
    assert set(_rows()) == {(_digest(token), user.id, expires), (untouched, other.id, other_expires)}
    assert token.encode("ascii") not in profile.db_path().read_bytes()


def test_legacy_logout_removes_the_raw_row(user):
    token = _legacy(user.id)
    auth.delete_session(token)
    assert _rows() == []


@pytest.mark.parametrize("case", ["wrong_token", "expired", "orphaned", "unreadable_expiry", "naive_expiry"])
def test_invalid_or_expired_legacy_rows_are_not_upgraded(user, case):
    expires = {"expired": _past(), "unreadable_expiry": "soon", "naive_expiry": "2099-01-01T00:00:00"}.get(case)
    token = _legacy(9999 if case == "orphaned" else user.id, expires)
    presented = secrets.token_urlsafe(32) if case == "wrong_token" else token
    before = _rows()
    assert auth.user_for_session(presented) is None
    digests = [row for row in _rows() if row[0].startswith("sha256$")]
    assert digests == []
    if case == "expired":
        assert _rows() == []  # same per-row cleanup as before hashing; no other sessions touched
    else:
        assert _rows() == before


def test_expired_legacy_cleanup_leaves_other_sessions(user):
    live_legacy = _legacy(user.id)
    live_new = auth.create_session(user.id)
    expired = _legacy(user.id, _past())
    assert auth.user_for_session(expired) is None
    assert {row[0] for row in _rows()} == {live_legacy, _digest(live_new)}


def test_expired_digest_row_does_not_fall_back_to_a_duplicate_legacy_row(user):
    token = _legacy(user.id)
    legacy_row = _rows()[0]
    _execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (_digest(token), user.id, _past()))
    assert auth.user_for_session(token) is None
    assert _rows() == [legacy_row]


@pytest.mark.parametrize("round_", range(10))
def test_concurrent_first_use_of_a_legacy_token(user, round_):
    expires = _future()
    token = _legacy(user.id, expires)
    workers = 8
    barrier = threading.Barrier(workers)
    results, errors = [], []

    def use():
        try:
            barrier.wait()
            found = auth.user_for_session(token)
            results.append(found.id if found else None)
        except Exception as error:  # surfaced by the assertion below
            errors.append(error)

    threads = [threading.Thread(target=use) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert results == [user.id] * workers
    assert _rows() == [(_digest(token), user.id, expires)]


def test_concurrent_logins_get_distinct_sessions(user):
    workers = 12
    barrier = threading.Barrier(workers)
    tokens = []

    def login():
        barrier.wait()
        tokens.append(auth.create_session(user.id))

    threads = [threading.Thread(target=login) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(tokens)) == workers
    assert {row[0] for row in _rows()} == {_digest(t) for t in tokens}


@pytest.mark.no_auth_override
def test_bootstrap_login_me_logout_with_hashed_session():
    auth.bootstrap_owner("owner", "a-strong-pass")
    client = TestClient(app)
    assert client.post("/api/auth/login", json={"username": "owner", "password": "a-strong-pass"}).status_code == 200
    cookie = client.cookies.get("forge_session")
    assert _rows()[0][0] == _digest(cookie)
    assert client.get("/api/auth/me").json()["username"] == "owner"
    assert client.post("/api/auth/logout").status_code == 200
    assert _rows() == []
    client.cookies.set("forge_session", cookie)
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.no_auth_override
def test_stored_digest_cookie_is_rejected_by_the_api():
    owner = auth.bootstrap_owner("owner", "a-strong-pass")
    auth.create_session(owner.id)
    client = TestClient(app)
    client.cookies.set("forge_session", _rows()[0][0])
    assert client.get("/api/auth/me").status_code == 401
    assert len(_rows()) == 1
