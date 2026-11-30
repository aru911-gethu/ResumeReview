"""Transactional, owner-scoped workspace records and immutable audit history.

No legacy ownership is guessed. All writes use BEGIN IMMEDIATE, including
reads of dependent records performed by a transform. Nested domain operations
share the same connection and rollback together. Network work belongs outside.
"""
from __future__ import annotations

import contextvars
import copy
import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Callable

from .config import settings

SCHEMA_VERSION = 1
_active = contextvars.ContextVar("workspace_transaction", default=None)


class DomainError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.status_code = status
        self.detail = detail
        super().__init__(detail)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_path():
    settings.ensure_dirs()
    return settings.data_dir / "workspace.db"


def _connect():
    conn = sqlite3.connect(db_path(), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    return conn


def init_db():
    with _connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS workspace_schema(version INTEGER PRIMARY KEY);
        INSERT OR IGNORE INTO workspace_schema VALUES(1);
        CREATE TABLE IF NOT EXISTS records(
          id TEXT PRIMARY KEY, owner INTEGER NOT NULL, kind TEXT NOT NULL,
          revision INTEGER NOT NULL CHECK(revision > 0), data TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS records_owner_kind ON records(owner,kind);
        CREATE TABLE IF NOT EXISTS revisions(
          record_id TEXT NOT NULL, owner INTEGER NOT NULL, kind TEXT NOT NULL,
          revision INTEGER NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL,
          PRIMARY KEY(record_id, revision));
        CREATE TABLE IF NOT EXISTS events(
          sequence INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,
          owner INTEGER NOT NULL, record_id TEXT NOT NULL, kind TEXT NOT NULL,
          revision INTEGER NOT NULL, event_type TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS revisions_no_update BEFORE UPDATE ON revisions
          BEGIN SELECT RAISE(ABORT,'immutable history'); END;
        CREATE TRIGGER IF NOT EXISTS revisions_no_delete BEFORE DELETE ON revisions
          BEGIN SELECT RAISE(ABORT,'immutable history'); END;
        CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
          BEGIN SELECT RAISE(ABORT,'immutable events'); END;
        CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
          BEGIN SELECT RAISE(ABORT,'immutable events'); END;
        """)
        version = conn.execute("SELECT MAX(version) FROM workspace_schema").fetchone()[0]
        if version != SCHEMA_VERSION:
            raise DomainError(503, "unsupported_workspace_schema")


@contextmanager
def _connection():
    active = _active.get()
    if active is not None:
        yield active
        return
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction():
    """Serialize mutations and dependent-version checks in one transaction."""
    if _active.get() is not None:
        yield _active.get()
        return
    init_db()
    with _connection() as conn:
        token = _active.set(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            _active.reset(token)


def require_version(value: str | int | None) -> int:
    if value is None:
        raise DomainError(428, "If-Match revision required")
    raw = str(value)
    if not re.fullmatch(r'(?:[1-9][0-9]*|"[1-9][0-9]*")', raw):
        raise DomainError(400, "If-Match must contain one exact numeric revision")
    return int(raw.strip('"'))


def _validate(owner: int, kind: str):
    if not isinstance(owner, int) or owner < 1:
        raise DomainError(400, "invalid owner")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", kind):
        raise DomainError(400, "invalid record kind")


def _data(data: dict) -> str:
    if not isinstance(data, dict):
        raise DomainError(400, "record data must be an object")
    try:
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (ValueError, TypeError):
        raise DomainError(400, "record data must be finite JSON")
    if len(encoded.encode("utf-8")) > 10 * 1024 * 1024:
        raise DomainError(413, "record exceeds 10 MiB")
    return encoded


def _record(row):
    if row is None:
        return None
    return {"id": row["id"], "kind": row["kind"], "revision": row["revision"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "data": json.loads(row["data"])}


def _audit(conn, owner, kind, record_id, revision, encoded, timestamp, event_type):
    conn.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?)",
                 (record_id, owner, kind, revision, encoded, timestamp))
    conn.execute("INSERT INTO events(event_id,owner,record_id,kind,revision,event_type,created_at) VALUES(?,?,?,?,?,?,?)",
                 (uuid.uuid4().hex, owner, record_id, kind, revision, event_type, timestamp))


def create(owner: int, kind: str, data: dict) -> dict:
    _validate(owner, kind)
    encoded = _data(data)
    record_id, timestamp = uuid.uuid4().hex, now()
    with transaction() as conn:
        conn.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?)",
                     (record_id, owner, kind, 1, encoded, timestamp, timestamp))
        _audit(conn, owner, kind, record_id, 1, encoded, timestamp, "created")
        return _record(conn.execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone())


def get(owner: int, kind: str, record_id: str) -> dict:
    _validate(owner, kind)
    if _active.get() is None:
        init_db()
    with _connection() as conn:
        row = conn.execute("SELECT * FROM records WHERE owner=? AND kind=? AND id=?",
                           (owner, kind, record_id)).fetchone()
    if row is None:
        raise DomainError(404, "record not found")
    return _record(row)


def list_records(owner: int, kind: str) -> list[dict]:
    _validate(owner, kind)
    if _active.get() is None:
        init_db()
    with _connection() as conn:
        rows = conn.execute("SELECT * FROM records WHERE owner=? AND kind=? ORDER BY created_at DESC,id",
                            (owner, kind)).fetchall()
    return [_record(row) for row in rows]


def mutate(owner: int, kind: str, record_id: str, expected: int | str | None,
           transform: Callable[[dict], dict]) -> dict:
    revision = require_version(expected)
    with transaction() as conn:
        old = get(owner, kind, record_id)
        if old["revision"] != revision:
            raise DomainError(412, f"revision conflict; current revision is {old['revision']}")
        replacement = transform(copy.deepcopy(old["data"]))
        encoded, timestamp = _data(replacement), now()
        conn.execute("UPDATE records SET revision=?,data=?,updated_at=? WHERE id=? AND owner=?",
                     (revision + 1, encoded, timestamp, record_id, owner))
        _audit(conn, owner, kind, record_id, revision + 1, encoded, timestamp, "updated")
        return get(owner, kind, record_id)


def update(owner, kind, record_id, expected, data):
    return mutate(owner, kind, record_id, expected, lambda _: data)


def history(owner: int, kind: str, record_id: str) -> list[dict]:
    get(owner, kind, record_id)
    with _connection() as conn:
        rows = conn.execute("SELECT revision,data,created_at FROM revisions WHERE owner=? AND kind=? AND record_id=? ORDER BY revision",
                            (owner, kind, record_id)).fetchall()
    return [{"revision": r["revision"], "data": json.loads(r["data"]), "created_at": r["created_at"]} for r in rows]


def events(owner: int, after: int = 0) -> list[dict]:
    if _active.get() is None:
        init_db()
    with _connection() as conn:
        rows = conn.execute("SELECT * FROM events WHERE owner=? AND sequence>? ORDER BY sequence LIMIT 1000", (owner, after)).fetchall()
    return [dict(row) for row in rows]


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
