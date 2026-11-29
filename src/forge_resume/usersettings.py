"""Per-user LLM settings: the backend choice and the Anthropic API key, stored in forge.db.

The API key is Fernet-encrypted at rest with a key kept in data_dir/fernet.key (generated on
first use). The key is never logged or printed, and never appears in exception messages.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing

from cryptography.fernet import Fernet

from forge_resume import profile  # reuse db_path() / the one SQLite file
from forge_resume.config import settings

BACKENDS = ("api", "subscription")

# The models a user may pick, for either backend. The API backend needs full IDs;
# the `claude` CLI (subscription) also accepts these full IDs. Keep newest first.
MODELS = (
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
    "claude-fable-5-2",
)


def default_model() -> str:
    return settings.llm_model


# --- schema -----------------------------------------------------------------

def init_db() -> None:
    profile.init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS user_settings ("
            "user_id INTEGER PRIMARY KEY, "
            "backend TEXT NOT NULL DEFAULT 'api', "
            "api_key_enc TEXT, "
            "model TEXT)"
        )
        # Migrate older DBs created before the model column existed.
        cols = {row[1] for row in conn.execute("PRAGMA table_info(user_settings)")}
        if "model" not in cols:
            conn.execute("ALTER TABLE user_settings ADD COLUMN model TEXT")
        conn.commit()


# --- encryption key --------------------------------------------------------

def _fernet() -> Fernet:
    settings.ensure_dirs()
    path = settings.data_dir / "fernet.key"
    if path.exists():
        return Fernet(path.read_bytes().strip())
    key = Fernet.generate_key()
    path.write_bytes(key)
    try:
        os.chmod(path, 0o600)
    except OSError:  # Windows ignores POSIX modes
        pass
    return Fernet(key)


# --- API key ----------------------------------------------------------------

def set_api_key(user_id: int, api_key: str) -> None:
    init_db()
    token = _fernet().encrypt(api_key.encode("utf-8")).decode("ascii")
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "INSERT INTO user_settings (user_id, api_key_enc) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET api_key_enc = excluded.api_key_enc",
            (user_id, token),
        )
        conn.commit()


def get_api_key(user_id: int) -> str | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            "SELECT api_key_enc FROM user_settings WHERE user_id = ?", (user_id,)
        ).fetchone()
    if row is None or not row[0]:
        return None
    return _fernet().decrypt(row[0].encode("ascii")).decode("utf-8")


def clear_api_key(user_id: int) -> None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute("UPDATE user_settings SET api_key_enc = NULL WHERE user_id = ?", (user_id,))
        conn.commit()


# --- backend ----------------------------------------------------------------

def set_backend(user_id: int, backend: str) -> None:
    if backend not in BACKENDS:
        raise ValueError("backend must be 'api' or 'subscription'")
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "INSERT INTO user_settings (user_id, backend) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET backend = excluded.backend",
            (user_id, backend),
        )
        conn.commit()


def get_backend(user_id: int) -> str:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute("SELECT backend FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    return row[0] if row else "api"


# --- model ------------------------------------------------------------------

def set_model(user_id: int, model: str) -> None:
    if model not in MODELS:
        raise ValueError("unknown model")
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "INSERT INTO user_settings (user_id, model) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET model = excluded.model",
            (user_id, model),
        )
        conn.commit()


def get_model(user_id: int) -> str:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute("SELECT model FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    return row[0] if row and row[0] else default_model()


def get_settings(user_id: int) -> dict:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            "SELECT backend, api_key_enc, model FROM user_settings WHERE user_id = ?", (user_id,)
        ).fetchone()
    if row is None:
        return {"backend": "api", "has_key": False, "model": default_model(), "models": list(MODELS)}
    return {
        "backend": row[0],
        "has_key": bool(row[1]),
        "model": row[2] or default_model(),
        "models": list(MODELS),
    }
