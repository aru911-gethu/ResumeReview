"""Users and sessions, stored in the same forge.db as everything else.

Security choices, and why:
- Passwords are hashed with PBKDF2-HMAC-SHA256 from the standard library (no bcrypt/argon2):
  those ship compiled extensions that Windows Application Control blocks on this machine (the same
  policy that blocked lxml), and the app must run on the host for the subscription backend to reach
  the local `claude` CLI. PBKDF2 at 600k rounds is a sound, dependency-free choice.
- Sessions are opaque random tokens kept server-side (a `sessions` row), so logout and expiry are
  real; the browser cookie carries only the token, never the user id or any signature to forge.
- The FIRST user to register becomes the admin (that's you); everyone after is a plain user.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from forge_resume import profile  # reuse db_path() / the one SQLite file

PBKDF2_ROUNDS = 600_000
SESSION_TTL = timedelta(days=14)
MIN_PASSWORD_LEN = 8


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
        conn.commit()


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


def register(username: str, password: str) -> User:
    """Public sign-up: the first ever user is the admin, the rest are plain users."""
    role = "admin" if count_users() == 0 else "user"
    return create_user(username, password, role)


def authenticate(username: str, password: str) -> User | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ?",
            ((username or "").strip(),),
        ).fetchone()
    if row is None:
        # Spend a hash anyway so a missing user and a wrong password take the same time.
        verify_password(password or "", "pbkdf2_sha256$1$00$00")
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

def create_session(user_id: int) -> str:
    init_db()
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + SESSION_TTL).isoformat()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires),
        )
        conn.commit()
    return token


def user_for_session(token: str | None) -> User | None:
    if not token:
        return None
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            "SELECT s.expires_at, u.id, u.username, u.role "
            "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
            (token,),
        ).fetchone()
    if row is None:
        return None
    if datetime.fromisoformat(row[0]) < datetime.now(timezone.utc):
        delete_session(token)
        return None
    return User(id=row[1], username=row[2], role=row[3])


def delete_session(token: str | None) -> None:
    if not token:
        return
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
