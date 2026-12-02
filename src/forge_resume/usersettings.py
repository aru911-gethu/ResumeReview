"""Per-user LLM settings: the backend choice and the Anthropic API key, stored in forge.db.

The API key is Fernet-encrypted at rest. The key is held outside the data directory
(FORGE_FERNET_KEY / FORGE_FERNET_KEY_FILE); data_dir/fernet.key is a local-only fallback.
The key is never logged or printed, and never appears in exception messages.
"""

from __future__ import annotations

import base64
import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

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
        # UC-10 R2: keys of named AI connections, under the same Fernet key (backup and custody cover them).
        conn.execute(
            "CREATE TABLE IF NOT EXISTS connection_secrets ("
            "user_id INTEGER NOT NULL, connection_id TEXT NOT NULL, api_key_enc TEXT NOT NULL, "
            "PRIMARY KEY (user_id, connection_id))"
        )
        conn.commit()


# --- encryption key --------------------------------------------------------

class KeyCustodyError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _key_from_secret(raw: bytes) -> bytes:
    """Accept a Fernet key, or the 32-byte master secret as base64 (standard or urlsafe)."""
    raw = raw.strip()
    try:
        decoded = base64.urlsafe_b64decode(raw + b"=" * (-len(raw) % 4))
    except (ValueError, TypeError):
        raise KeyCustodyError("key_invalid", "encryption key secret is not valid base64")
    if len(decoded) != 32:
        raise KeyCustodyError("key_invalid", "encryption key secret must decode to exactly 32 bytes")
    return base64.urlsafe_b64encode(decoded)


def secret_key_required() -> bool:
    return os.environ.get("FORGE_REQUIRE_SECRET_KEY", "").strip().lower() in ("1", "true", "yes")


def _external_key() -> tuple[str, bytes] | None:
    """The externally held key as (source, Fernet key), or None when neither env source is set.

    FAIL CLOSED: a configured but missing/empty/invalid source raises; it never falls back.
    """
    env_key = os.environ.get("FORGE_FERNET_KEY", "").strip()
    if env_key:
        return "env", _key_from_secret(env_key.encode("ascii", "replace"))
    key_file = os.environ.get("FORGE_FERNET_KEY_FILE", "").strip()
    if not key_file:
        return None
    try:
        raw = Path(key_file).read_bytes()
    except OSError:
        raise KeyCustodyError("key_file_unreadable", "FORGE_FERNET_KEY_FILE is set but unreadable")
    if not raw.strip():
        raise KeyCustodyError("key_file_empty", "FORGE_FERNET_KEY_FILE is empty")
    return "file", _key_from_secret(raw)


def _fernet() -> Fernet:
    """Key custody, in priority order (the first configured source is authoritative):
    1. FORGE_FERNET_KEY (env).
    2. FORGE_FERNET_KEY_FILE (compose: /run/secrets/forge-master-key).
    3. Dev fallback data_dir/fernet.key, published atomically (0600 temp + hard link). Disabled
       when FORGE_REQUIRE_SECRET_KEY=true. Never regenerated if encrypted keys already exist.
    """
    external = _external_key()
    if external:
        return Fernet(external[1])
    if secret_key_required():
        raise KeyCustodyError("required_external_key_not_configured",
                              "encryption key required but FORGE_FERNET_KEY / FORGE_FERNET_KEY_FILE not set")
    settings.ensure_dirs()
    path = settings.data_dir / "fernet.key"
    if not path.exists():
        _refuse_if_ciphertext_exists()
        key = Fernet.generate_key()
        tmp = path.with_name(f"fernet.key.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(key)
        try:
            os.link(tmp, path)  # atomic publish of a fully written file; fails if it exists
        except FileExistsError:  # another process won the race; use its key
            return Fernet(path.read_bytes().strip())
        finally:
            os.unlink(tmp)
        return Fernet(key)
    return Fernet(path.read_bytes().strip())


def _stored_ciphertexts(db: Path) -> list[str]:
    if not db.is_file():
        return []
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        tokens = []
        if "user_settings" in tables:
            tokens += [r[0] for r in conn.execute(
                "SELECT api_key_enc FROM user_settings WHERE api_key_enc IS NOT NULL AND api_key_enc<>''")]
        if "connection_secrets" in tables:
            tokens += [r[0] for r in conn.execute(
                "SELECT api_key_enc FROM connection_secrets WHERE api_key_enc IS NOT NULL AND api_key_enc<>''")]
        return tokens
    finally:
        conn.close()


def key_status(db: Path | None = None, *, external_only: bool = False) -> dict:
    """Which key would be used and whether it decrypts every stored API key in `db`.

    Read-only: never generates a key, and the result never contains key material.
    `external_only` ignores data_dir/fernet.key (backup restore must rely on the separately held key).
    """
    db = Path(db) if db else profile.db_path()
    data_key = Path(settings.data_dir) / "fernet.key"
    status = {
        "source": "none", "required": secret_key_required(),
        "external_key_configured": bool(os.environ.get("FORGE_FERNET_KEY", "").strip()
                                        or os.environ.get("FORGE_FERNET_KEY_FILE", "").strip()),
        "legacy_key_in_data_dir": data_key.exists(), "error": None,
        "encrypted_api_keys": 0, "undecryptable_api_keys": 0, "usable": False,
    }
    key = None
    try:
        external = _external_key()
        if external:
            status["source"], key = external
        elif external_only:
            status["error"] = "external_key_not_configured"
        elif status["required"]:
            status["error"] = "required_external_key_not_configured"
        elif status["legacy_key_in_data_dir"]:
            status["source"] = "data_dir"
            key = _key_from_secret(data_key.read_bytes())
    except KeyCustodyError as err:
        status["error"] = err.code
        key = None
    except OSError:
        status["error"] = "key_file_unreadable"
        key = None
    tokens = _stored_ciphertexts(db)
    status["encrypted_api_keys"] = len(tokens)
    if key is None:
        status["undecryptable_api_keys"] = len(tokens)
    else:
        fernet = Fernet(key)
        for token in tokens:
            try:
                fernet.decrypt(token.encode("ascii", "replace"))
            except InvalidToken:
                status["undecryptable_api_keys"] += 1
    status["usable"] = status["error"] is None and status["undecryptable_api_keys"] == 0 and (
        key is not None or not (status["required"] or external_only))
    return status


def _refuse_if_ciphertext_exists() -> None:
    with closing(sqlite3.connect(profile.db_path())) as conn:
        try:
            row = conn.execute("SELECT 1 FROM user_settings WHERE api_key_enc IS NOT NULL LIMIT 1").fetchone()
        except sqlite3.OperationalError:  # table not created yet
            return
        if not row:
            try:
                row = conn.execute("SELECT 1 FROM connection_secrets LIMIT 1").fetchone()
            except sqlite3.OperationalError:
                row = None
    if row:
        raise RuntimeError("encryption key missing but encrypted API keys exist; restore the key or clear keys")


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
    try:
        return _fernet().decrypt(row[0].encode("ascii")).decode("utf-8")
    except InvalidToken:  # wrong/rotated key: treat as no key rather than 500 every request
        return None


def clear_api_key(user_id: int) -> None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute("UPDATE user_settings SET api_key_enc = NULL WHERE user_id = ?", (user_id,))
        conn.commit()


# --- named AI connection keys (UC-10 R2): write-only from the API ------------

def set_connection_key(user_id: int, connection_id: str, api_key: str) -> None:
    init_db()
    token = _fernet().encrypt(api_key.encode("utf-8")).decode("ascii")
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "INSERT INTO connection_secrets (user_id, connection_id, api_key_enc) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, connection_id) DO UPDATE SET api_key_enc = excluded.api_key_enc",
            (user_id, connection_id, token),
        )
        conn.commit()


def get_connection_key(user_id: int, connection_id: str) -> str | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute("SELECT api_key_enc FROM connection_secrets WHERE user_id = ? AND connection_id = ?",
                           (user_id, connection_id)).fetchone()
    if row is None or not row[0]:
        return None
    try:
        return _fernet().decrypt(row[0].encode("ascii")).decode("utf-8")
    except InvalidToken:
        return None


def clear_connection_key(user_id: int, connection_id: str) -> None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute("DELETE FROM connection_secrets WHERE user_id = ? AND connection_id = ?", (user_id, connection_id))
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
