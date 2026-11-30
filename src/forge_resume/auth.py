"""Users and sessions, stored in the same forge.db as everything else.

Security choices, and why:
- Passwords are hashed with PBKDF2-HMAC-SHA256 from the standard library (no bcrypt/argon2):
  those ship compiled extensions that Windows Application Control blocks on this machine (the same
  policy that blocked lxml), and the app must run on the host for the subscription backend to reach
  the local `claude` CLI. PBKDF2 at 600k rounds is a sound, dependency-free choice.
- Sessions are opaque random tokens kept server-side (a `sessions` row), so logout and expiry are
  real; the browser cookie carries only the token, never the user id or any signature to forge.
- The `sessions.token` column stores `sha256$<hex digest>` of the cookie token, never the token
  itself, so a copy of the database cannot be replayed as a cookie. Rows written before this change
  hold the raw token; such a row is rewritten to its digest in place (same user and expiry) the first
  time it authenticates, and is never bulk-deleted. That rewrite does not erase raw-token bytes that
  already exist in older backups, copies of forge.db, journal/WAL files or filesystem snapshots;
  those stay replayable until the session expires or is logged out, so treat them as secrets.
- The first owner is provisioned once from the local CLI in a serialized transaction; public registration is disabled.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from forge_resume import profile  # reuse db_path() / the one SQLite file

PBKDF2_ROUNDS = 600_000
SESSION_TTL = timedelta(days=14)
MIN_PASSWORD_LEN = 8
MAX_USERNAME_LEN = 200
MAX_PASSWORD_LEN = 1024
LOGIN_WINDOW_SECONDS = 60
LOGIN_PEER_ATTEMPTS = 10
LOGIN_GLOBAL_ATTEMPTS = 30
LOGIN_MAX_PEERS = 1024
DUMMY_PASSWORD_HASH = f"pbkdf2_sha256${PBKDF2_ROUNDS}${'00' * 16}${'00' * 32}"
SESSION_TOKEN_BYTES = 32
SESSION_DIGEST_PREFIX = "sha256$"
# token_urlsafe(32) always yields 43 URL-safe characters; stored digests contain "$" and never match.
_SESSION_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")


class LoginRateLimited(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__("Too many sign-in attempts. Try again shortly.")


class User(BaseModel):
    id: int
    username: str
    role: str = "user"  # "admin" or "user"


# --- schema -----------------------------------------------------------------

def init_db() -> None:
    profile.init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "username TEXT UNIQUE NOT NULL COLLATE NOCASE, "
            "password_hash TEXT NOT NULL, "
            "role TEXT NOT NULL DEFAULT 'user', "
            "created_at TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS sessions ("
            "token TEXT PRIMARY KEY, "
            "user_id INTEGER NOT NULL, "
            "expires_at TEXT NOT NULL, "
            "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS login_limits ("
            "bucket TEXT PRIMARY KEY, window_started REAL NOT NULL, attempts INTEGER NOT NULL)"
        )
        conn.commit()


def reserve_login_attempt(peer: str | None) -> None:
    """Persist a short reservation before password work, serializing concurrent workers.

    Count all accepted login attempts, not only failures, so success cannot reset the budget.
    Store no credentials or raw peer address. Forwarded headers must not define the peer.
    Fixed-window limits protect local login only; they do not approve LAN/tunnel deployment.
    """
    init_db()
    current = time.time()
    peer_bucket = "peer:" + hashlib.sha256((peer or "unknown").encode("utf-8")).hexdigest()
    limits = (("global", LOGIN_GLOBAL_ATTEMPTS), (peer_bucket, LOGIN_PEER_ATTEMPTS))
    with closing(sqlite3.connect(profile.db_path(), timeout=10)) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM login_limits WHERE window_started + ? <= ?",
                         (LOGIN_WINDOW_SECONDS, current))
            rows = {}
            for bucket, limit in limits:
                row = conn.execute("SELECT window_started, attempts FROM login_limits WHERE bucket = ?",
                                   (bucket,)).fetchone()
                rows[bucket] = row
                if row and row[1] >= limit:
                    raise LoginRateLimited(max(1, math.ceil(row[0] + LOGIN_WINDOW_SECONDS - current)))
            if rows[peer_bucket] is None:
                count = conn.execute("SELECT COUNT(*) FROM login_limits WHERE bucket != 'global'").fetchone()[0]
                if count >= LOGIN_MAX_PEERS:
                    raise LoginRateLimited(LOGIN_WINDOW_SECONDS)
            for bucket, _ in limits:
                conn.execute(
                    "INSERT INTO login_limits(bucket, window_started, attempts) VALUES (?, ?, 1) "
                    "ON CONFLICT(bucket) DO UPDATE SET attempts = attempts + 1",
                    (bucket, current),
                )


# --- password hashing (stdlib PBKDF2) ---------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(dk, bytes.fromhex(hash_hex))
    except (ValueError, AttributeError):
        return False


# --- users ------------------------------------------------------------------

def count_users() -> int:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(username: str, password: str, role: str = "user") -> User:
    """Create a user. Raises ValueError on bad input or a taken username."""
    username = (username or "").strip()
    if not username:
        raise ValueError("username is required")
    if len(password or "") < MIN_PASSWORD_LEN:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LEN} characters")
    if len(username) > MAX_USERNAME_LEN or len(password) > MAX_PASSWORD_LEN:
        raise ValueError("username or password exceeds the supported length")
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    try:
        with closing(sqlite3.connect(profile.db_path())) as conn:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                (username, hash_password(password), role, now),
            )
            conn.commit()
            user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("that username is already taken")
    return User(id=user_id, username=username, role=role)


def bootstrap_owner(username: str, password: str) -> User:
    """Provision one admin from a trusted local terminal, never over the web.

    BEGIN IMMEDIATE serializes independent bootstrap processes; no visitor wins
    the first-account race. The password is never passed as an argument to CLI.
    """
    username = (username or "").strip()
    if not username:
        raise ValueError("username is required")
    if len(password or "") < MIN_PASSWORD_LEN:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LEN} characters")
    if len(username) > MAX_USERNAME_LEN or len(password) > MAX_PASSWORD_LEN:
        raise ValueError("username or password exceeds the supported length")
    init_db()
    with closing(sqlite3.connect(profile.db_path(), timeout=10)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise ValueError("owner already exists")
            cur = conn.execute(
                "INSERT INTO users (username,password_hash,role,created_at) VALUES (?,?,?,?)",
                (username, hash_password(password), "admin", datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return User(id=cur.lastrowid, username=username, role="admin")


def authenticate(username: str, password: str) -> User | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ?",
            ((username or "").strip(),),
        ).fetchone()
    if row is None:
        # Use the current KDF cost for missing users too; this is not an exact timing guarantee.
        verify_password(password or "", DUMMY_PASSWORD_HASH)
        return None
    if not verify_password(password or "", row[2]):
        return None
    return User(id=row[0], username=row[1], role=row[3])


def get_user(user_id: int) -> User | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute("SELECT id, username, role FROM users WHERE id = ?", (user_id,)).fetchone()
    return User(id=row[0], username=row[1], role=row[2]) if row else None


def list_users() -> list[User]:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        rows = conn.execute("SELECT id, username, role FROM users ORDER BY id").fetchall()
    return [User(id=r[0], username=r[1], role=r[2]) for r in rows]


# --- sessions ---------------------------------------------------------------

def _bearer(token: str | None) -> str | None:
    """Only well-formed opaque tokens are credentials; a stored digest or malformed value is not."""
    return token if isinstance(token, str) and _SESSION_TOKEN_RE.fullmatch(token) else None


def _session_digest(token: str) -> str:
    return SESSION_DIGEST_PREFIX + hashlib.sha256(token.encode("ascii")).hexdigest()


def _session_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(profile.db_path(), timeout=10)
    # Zero freed pages on this connection's deletes and token rewrites; journals and backups are unaffected.
    conn.execute("PRAGMA secure_delete = ON")
    return conn


def _session_row(conn: sqlite3.Connection, key: str):
    return conn.execute(
        "SELECT s.expires_at, s.user_id, u.username, u.role "
        "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
        (key,),
    ).fetchone()


def _is_expired(expires_at: str, now: datetime) -> bool | None:
    """None means the stored expiry is unreadable; callers fail closed and leave the row alone."""
    try:
        when = datetime.fromisoformat(expires_at)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    return when < now


def _session_user(row) -> User:
    return User(id=row[1], username=row[2], role=row[3])


def create_session(user_id: int) -> str:
    """Return the cookie token; only its digest is stored. A plain INSERT never overwrites a row."""
    init_db()
    token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
    expires = (datetime.now(timezone.utc) + SESSION_TTL).isoformat()
    with closing(_session_connect()) as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (_session_digest(token), user_id, expires),
        )
        conn.commit()
    return token


def user_for_session(token: str | None) -> User | None:
    token = _bearer(token)
    if token is None:
        return None
    init_db()
    digest = _session_digest(token)
    now = datetime.now(timezone.utc)
    with closing(_session_connect()) as conn:
        # One statement reads both keys from a single snapshot, so a concurrent upgrade cannot
        # slip between a digest miss and a legacy miss.
        found = {key: tuple(row) for key, *row in conn.execute(
            "SELECT s.token, s.expires_at, s.user_id, u.username, u.role "
            "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token IN (?, ?)",
            (digest, token),
        )}
        row = found.get(digest)
        if row is not None:
            expired = _is_expired(row[0], now)
            if expired:
                with conn:
                    conn.execute("DELETE FROM sessions WHERE token = ? AND expires_at = ?", (digest, row[0]))
            return _session_user(row) if expired is False else None
        if token not in found:
            return None
        return _upgrade_legacy_session(conn, token, digest, now)


def _upgrade_legacy_session(conn: sqlite3.Connection, token: str, digest: str, now: datetime) -> User | None:
    """Rewrite one valid raw-token row to its digest, keeping user and expiry, under a write lock.

    Concurrent first uses serialize on BEGIN IMMEDIATE; later ones find the digest row the first
    one wrote. Expired, orphaned, unreadable or ambiguous rows are never upgraded.
    """
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        legacy = _session_row(conn, token)
        upgraded = _session_row(conn, digest)
        if upgraded is not None:
            if legacy is not None:
                return None
            return _session_user(upgraded) if _is_expired(upgraded[0], now) is False else None
        if legacy is None:
            return None
        expired = _is_expired(legacy[0], now)
        if expired is None:
            return None
        if expired:
            conn.execute("DELETE FROM sessions WHERE token = ? AND expires_at = ?", (token, legacy[0]))
            return None
        conn.execute(
            "UPDATE sessions SET token = ? WHERE token = ? AND user_id = ? AND expires_at = ?",
            (digest, token, legacy[1], legacy[0]),
        )
        return _session_user(legacy)


def delete_session(token: str | None) -> None:
    """Log out by cookie token; removes the digest row or a not-yet-upgraded raw-token row."""
    token = _bearer(token)
    if token is None:
        return
    init_db()
    with closing(_session_connect()) as conn:
        with conn:
            conn.execute("DELETE FROM sessions WHERE token IN (?, ?)", (_session_digest(token), token))
