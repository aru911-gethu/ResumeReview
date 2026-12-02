"""Durable owner-scoped tasks, worker leases, backups and operations status.

Tasks run only registered handlers. A handler receives the owner and input record IDs that
were checked against the owner when queued and again when run; it never receives raw content
from the request. Handlers that would call an external model are refused: the model egress
gateway is closed. Backups use SQLite's online backup API and never include key material.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from . import llm, usersettings, workspace_render
from . import workspace_store as store
from .config import settings
from .workspace_store import DomainError

OPS_SCHEMA = 1
LEASE_SECONDS = 120
HEARTBEAT_STALE_SECONDS = 60
MAX_ATTEMPTS_CAP = 5
STATES = ("queued", "running", "awaiting_input", "succeeded", "failed", "cancelled", "partial")
ACTIVE_STATES = ("queued", "running", "awaiting_input")
BACKUP_FORMAT = "forge-workspace-backup"
BACKUP_FORMAT_VERSION = 1
BACKUP_DATABASES = ("workspace.db", "forge.db")
BACKUP_FILES = ("work_graph.json",)
BACKUP_DIRS = ("workspace_artifacts",)
EXCLUDED_FROM_BACKUP = ("fernet.key", "*.key", ".env", "backups/", "*-wal", "*-shm")
MAX_BACKUP_BYTES = 2 * 1024 ** 3

_KIND = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_INPUT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_IDEMPOTENCY = re.compile(r"[A-Za-z0-9._:-]{8,128}")


class RetryableTaskError(Exception):
    """Raise from a handler for a transient, free, deterministic failure that may be retried."""

    def __init__(self, code: str = "retryable"):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Handler:
    fn: Callable[[int, list[str], dict], dict]
    uses_model: bool
    max_attempts: int
    purpose: str | None = None          # UC-10 R4: a model handler runs only for a granted purpose


_HANDLERS: dict[str, Handler] = {}


def register_handler(kind: str, fn: Callable[[int, list[str], dict], dict], *,
                     uses_model: bool = False, max_attempts: int = 3, purpose: str | None = None) -> None:
    if not _KIND.fullmatch(kind):
        raise ValueError("invalid task kind")
    if not 1 <= max_attempts <= MAX_ATTEMPTS_CAP:
        raise ValueError(f"max_attempts must be 1..{MAX_ATTEMPTS_CAP}")
    _HANDLERS[kind] = Handler(fn, uses_model, max_attempts, purpose)


def unregister_handler(kind: str) -> None:
    _HANDLERS.pop(kind, None)


def registered_kinds(owner: int | None = None) -> list[dict]:
    return [{"kind": k, "uses_model": h.uses_model, "purpose": h.purpose, "max_attempts": h.max_attempts,
             "enabled": _model_block(owner, h) is None if owner is not None else not h.uses_model}
            for k, h in sorted(_HANDLERS.items())]


def _model_block(owner: int, handler: Handler) -> str | None:
    """UC-10 R4: None when this owner may run this model handler now, else the block code."""
    if not handler.uses_model:
        return None
    if handler.purpose is None:
        return "blocked_egress_not_configured"
    from . import workspace_ai
    state = workspace_ai.ai_state(owner)
    if state != "enabled":
        return state
    grant = workspace_ai.get_grant(owner)["data"]
    required = workspace_ai.PURPOSES.get(handler.purpose)
    if (required is None or handler.purpose not in grant.get("purposes", [])
            or not required <= set(grant.get("data_classes", []))):
        return "blocked_data_class_not_permitted"
    return None


# --- storage ---------------------------------------------------------------------------

def _utc(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS ops_schema(version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO ops_schema VALUES(1);
CREATE TABLE IF NOT EXISTS ops_tasks(
  id TEXT PRIMARY KEY, owner INTEGER NOT NULL CHECK(owner > 0), operation TEXT NOT NULL,
  input_ids TEXT NOT NULL, idempotency_key TEXT NOT NULL, request_sha256 TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('queued','running','awaiting_input','succeeded','failed','cancelled','partial')),
  stage TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL,
  run_after TEXT NOT NULL, lease_owner TEXT, lease_expires_at TEXT,
  cancel_requested INTEGER NOT NULL DEFAULT 0, result_ids TEXT NOT NULL DEFAULT '[]',
  error_code TEXT, revision INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(owner, idempotency_key));
CREATE INDEX IF NOT EXISTS ops_tasks_due ON ops_tasks(state, run_after, created_at);
CREATE TABLE IF NOT EXISTS ops_task_attempts(
  task_id TEXT NOT NULL, attempt INTEGER NOT NULL, worker TEXT NOT NULL, started_at TEXT NOT NULL,
  finished_at TEXT, outcome TEXT, error_code TEXT, PRIMARY KEY(task_id, attempt));
CREATE TABLE IF NOT EXISTS ops_workers(worker TEXT PRIMARY KEY, heartbeat_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ops_backups(
  id TEXT PRIMARY KEY, created_at TEXT NOT NULL, archive_name TEXT NOT NULL,
  archive_sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, restore_completeness TEXT NOT NULL);
"""


def _connect() -> sqlite3.Connection:
    store.init_db()
    conn = sqlite3.connect(store.db_path(), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.executescript(_SCHEMA)
    version = conn.execute("SELECT MAX(version) FROM ops_schema").fetchone()[0]
    if version != OPS_SCHEMA:
        conn.close()
        raise DomainError(503, "unsupported_ops_schema")
    return conn


@contextmanager
def _tx():
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _envelope(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "kind": "task", "revision": row["revision"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "data": {"operation": row["operation"], "input_ids": json.loads(row["input_ids"]),
                     "idempotency_key": row["idempotency_key"], "state": row["state"],
                     "stage": row["stage"], "attempt": row["attempt"], "max_attempts": row["max_attempts"],
                     "run_after": row["run_after"], "lease_expires_at": row["lease_expires_at"],
                     "cancel_requested": bool(row["cancel_requested"]),
                     "result_ids": json.loads(row["result_ids"]), "error_code": row["error_code"]}}


def _owned_inputs(conn, owner: int, input_ids: list[str]) -> bool:
    if not input_ids:
        return True
    marks = ",".join("?" * len(input_ids))
    found = conn.execute(f"SELECT COUNT(DISTINCT id) FROM records WHERE owner=? AND id IN ({marks})",
                         (owner, *input_ids)).fetchone()[0]
    return found == len(set(input_ids))


def _check_owner(owner) -> None:
    if not isinstance(owner, int) or isinstance(owner, bool) or owner < 1:
        raise DomainError(400, "invalid owner")


# --- tasks -----------------------------------------------------------------------------

def enqueue(owner: int, kind: str, input_ids: list[str], idempotency_key: str,
            now: datetime | None = None) -> tuple[dict, bool]:
    """Persist a task before acknowledging it. Returns (task, created)."""
    _check_owner(owner)
    if not isinstance(kind, str) or kind not in _HANDLERS:
        raise DomainError(400, "unknown task kind")
    handler = _HANDLERS[kind]
    if (code := _model_block(owner, handler)) is not None:
        raise DomainError(409, code)
    if (not isinstance(input_ids, list) or len(input_ids) > 50
            or not all(isinstance(i, str) and _INPUT_ID.fullmatch(i) for i in input_ids)):
        raise DomainError(400, "input_ids must be up to 50 record ids")
    if not isinstance(idempotency_key, str) or not _IDEMPOTENCY.fullmatch(idempotency_key):
        raise DomainError(400, "idempotency_key must be 8-128 of [A-Za-z0-9._:-]")
    request_sha = hashlib.sha256(json.dumps([kind, input_ids]).encode()).hexdigest()
    stamp = _iso(_utc(now))
    with _tx() as conn:
        row = conn.execute("SELECT * FROM ops_tasks WHERE owner=? AND idempotency_key=?",
                           (owner, idempotency_key)).fetchone()
        if row is not None:
            if row["request_sha256"] != request_sha:
                raise DomainError(409, "idempotency_key already used for a different request")
            return _envelope(row), False
        if not _owned_inputs(conn, owner, input_ids):
            raise DomainError(404, "input record not found")
        task_id = uuid.uuid4().hex
        conn.execute("INSERT INTO ops_tasks(id,owner,operation,input_ids,idempotency_key,request_sha256,state,stage,"
                     "max_attempts,run_after,created_at,updated_at) VALUES(?,?,?,?,?,?,'queued','queued',?,?,?,?)",
                     (task_id, owner, kind, json.dumps(input_ids), idempotency_key, request_sha,
                      handler.max_attempts, stamp, stamp, stamp))
        return _envelope(conn.execute("SELECT * FROM ops_tasks WHERE id=?", (task_id,)).fetchone()), True


def get_task(owner: int, task_id: str) -> dict:
    _check_owner(owner)
    with _tx() as conn:
        row = conn.execute("SELECT * FROM ops_tasks WHERE owner=? AND id=?", (owner, task_id)).fetchone()
    if row is None:
        raise DomainError(404, "task not found")
    return _envelope(row)


def list_tasks(owner: int, limit: int = 200) -> list[dict]:
    _check_owner(owner)
    with _tx() as conn:
        rows = conn.execute("SELECT * FROM ops_tasks WHERE owner=? ORDER BY created_at DESC, id LIMIT ?",
                            (owner, limit)).fetchall()
    return [_envelope(r) for r in rows]


def _backoff(attempt: int) -> timedelta:
    return timedelta(seconds=min(5 * 2 ** max(attempt - 1, 0), 300))


def _finish_attempt(conn, task_id, attempt, outcome, code, stamp):
    conn.execute("UPDATE ops_task_attempts SET finished_at=?, outcome=?, error_code=? "
                 "WHERE task_id=? AND attempt=? AND finished_at IS NULL", (stamp, outcome, code, task_id, attempt))


def _recover_row(conn, row: sqlite3.Row, now: datetime, cancel: bool = False) -> str:
    """Settle one running task whose lease expired. A requested cancel is never requeued, but the lost
    attempt may still have committed outputs, so it is reported as partial with an unknown outcome."""
    stamp = _iso(now)
    handler = _HANDLERS.get(row["operation"])
    uses_model = handler is not None and handler.uses_model
    if cancel or row["cancel_requested"]:
        state, code, run_after = "partial", ("paid_call_outcome_unknown" if uses_model
                                             else "lease_expired_outcome_unknown"), row["run_after"]
    elif uses_model:
        state, code, run_after = "awaiting_input", "paid_call_outcome_unknown", row["run_after"]
    elif row["attempt"] >= row["max_attempts"]:
        state, code, run_after = "failed", "lease_expired_retries_exhausted", row["run_after"]
    else:
        state, code, run_after = "queued", "lease_expired", _iso(now + _backoff(row["attempt"]))
    conn.execute("UPDATE ops_tasks SET state=?, stage=?, error_code=?, run_after=?, lease_owner=NULL, "
                 "lease_expires_at=NULL, cancel_requested=MAX(cancel_requested, ?), revision=revision+1, "
                 "updated_at=? WHERE id=?", (state, state, code, run_after, int(cancel), stamp, row["id"]))
    _finish_attempt(conn, row["id"], row["attempt"], "lease_expired", code, stamp)
    return state


def recover_expired(conn, now: datetime) -> int:
    """Requeue or settle tasks whose worker lease expired. Called inside a write transaction."""
    rows = conn.execute("SELECT * FROM ops_tasks WHERE state='running' AND lease_expires_at < ?",
                        (_iso(now),)).fetchall()
    for row in rows:
        _recover_row(conn, row, now)
    return len(rows)


def claim(worker: str, now: datetime | None = None) -> dict | None:
    """Lease the next due task in one short write transaction."""
    current = _utc(now)
    stamp = _iso(current)
    with _tx() as conn:
        recover_expired(conn, current)
        row = conn.execute("SELECT id FROM ops_tasks WHERE state='queued' AND run_after<=? AND cancel_requested=0 "
                           "ORDER BY created_at, id LIMIT 1", (stamp,)).fetchone()
        if row is None:
            return None
        conn.execute("UPDATE ops_tasks SET state='running', stage='running', lease_owner=?, lease_expires_at=?, "
                     "attempt=attempt+1, revision=revision+1, updated_at=? WHERE id=? AND state='queued'",
                     (worker, _iso(current + timedelta(seconds=LEASE_SECONDS)), stamp, row["id"]))
        task = conn.execute("SELECT * FROM ops_tasks WHERE id=?", (row["id"],)).fetchone()
        conn.execute("INSERT INTO ops_task_attempts(task_id,attempt,worker,started_at) VALUES(?,?,?,?)",
                     (task["id"], task["attempt"], worker, stamp))
        return {"owner": task["owner"], **_envelope(task)}


def extend_lease(task_id: str, worker: str, now: datetime | None = None) -> bool:
    current = _utc(now)
    with _tx() as conn:
        cur = conn.execute("UPDATE ops_tasks SET lease_expires_at=? WHERE id=? AND lease_owner=? AND state='running'",
                           (_iso(current + timedelta(seconds=LEASE_SECONDS)), task_id, worker))
        return cur.rowcount == 1


_LEASED = "SELECT cancel_requested FROM ops_tasks WHERE id=? AND lease_owner=? AND state='running' AND attempt=?"


def _commit(task_id: str, worker: str, attempt: int, state: str, code: str | None,
            result_ids: list[str] | None, run_after: datetime | None, now: datetime) -> str | None:
    """Commit an outcome only while this worker still holds the lease; None means it was lost and discarded.

    A cancel request recorded during the attempt overrides a retry or success: no further attempt is
    scheduled, and outputs the handler already committed are kept as a partial result. A failure stays
    failed, and a cancelled attempt is not claimed to have had no side effects.
    """
    stamp = _iso(now)
    with _tx() as conn:
        row = conn.execute(_LEASED, (task_id, worker, attempt)).fetchone()
        if row is None:
            return None
        if row["cancel_requested"] and state in ("queued", "succeeded"):
            if state == "succeeded" and result_ids:
                state, code = "partial", "cancelled_after_output"
            else:
                state, code, run_after = "cancelled", ("cancelled_retry_skipped" if state == "queued"
                                                       else "cancelled_after_attempt"), None
        conn.execute(
            "UPDATE ops_tasks SET state=?, stage=?, error_code=?, result_ids=COALESCE(?, result_ids), "
            "run_after=COALESCE(?, run_after), lease_owner=NULL, lease_expires_at=NULL, revision=revision+1, "
            "updated_at=? WHERE id=?",
            (state, state, code, None if result_ids is None else json.dumps(result_ids),
             None if run_after is None else _iso(run_after), stamp, task_id))
        _finish_attempt(conn, task_id, attempt, state, code, stamp)
        return state


def _settle(task_id: str, worker: str, attempt: int, state: str, code: str | None,
            result_ids: list[str] | None, run_after: datetime | None, now: datetime) -> bool:
    return _commit(task_id, worker, attempt, state, code, result_ids, run_after, now) is not None


def execute(task: dict, worker: str, now: Callable[[], datetime] = lambda: _utc()) -> str:
    """Run one claimed task outside any write transaction and settle it.

    Returns the committed state, or "lease_lost" when this worker no longer held the lease and its
    outcome was discarded.
    """
    owner, data, attempt = task["owner"], task["data"], task["data"]["attempt"]

    def settle(state, code=None, ids=None, run_after=None) -> str:
        return _commit(task["id"], worker, attempt, state, code, ids, run_after, now()) or "lease_lost"

    handler = _HANDLERS.get(data["operation"])
    if handler is None:
        return settle("failed", "handler_not_registered")
    if (code := _model_block(owner, handler)) is not None:      # the grant may have changed since enqueue
        return settle("failed", code)
    conn = _connect()
    try:
        leased = conn.execute(_LEASED, (task["id"], worker, attempt)).fetchone()
        owned = _owned_inputs(conn, owner, data["input_ids"])
    finally:
        conn.close()
    if leased is None:
        return "lease_lost"
    if leased["cancel_requested"]:
        return settle("cancelled", "cancelled_before_start")
    if not owned:
        return settle("failed", "input_not_found")
    try:
        if handler.uses_model:
            from . import auth, workspace_ai
            user = auth.get_user(owner)
            if user is None:
                return settle("failed", "owner_not_found")
            workspace_ai.bind(owner, user.role)          # the task's own owner, never another user's grant
        try:
            result = handler.fn(owner, list(data["input_ids"]), {"id": task["id"], "attempt": attempt})
        finally:
            if handler.uses_model:
                llm.clear_context()
        ids = result.get("result_ids", []) if isinstance(result, dict) else None
        if not isinstance(ids, list) or not all(isinstance(i, str) and _INPUT_ID.fullmatch(i) for i in ids):
            raise ValueError("handler returned invalid result_ids")
    except RetryableTaskError as err:
        code = re.sub(r"[^a-z0-9_]", "_", err.code.lower())[:64] or "retryable"
        if attempt < data["max_attempts"]:
            return settle("queued", code, run_after=now() + _backoff(attempt))
        return settle("failed", "retries_exhausted")
    except llm.EgressBlocked as err:                    # final: a paid call is never retried blindly
        return settle("failed", err.code)
    except DomainError as err:
        return settle("failed", f"domain_error_{err.status}")
    except Exception as err:  # the class name only: messages may contain user content
        return settle("failed", f"handler_error_{type(err).__name__}"[:64])
    return settle("succeeded", ids=ids)


def _cancel_view(row: sqlite3.Row, outcome: str) -> dict:
    in_flight = row["attempt"] if row["state"] == "running" else None
    return {**_envelope(row), "cancellation": {"outcome": outcome, "in_flight_attempt": in_flight}}


_CANCEL_CODES = {"lease_expired": "cancelled_prior_attempt_outcome_unknown",
                 "paid_call_outcome_unknown": "cancelled_paid_call_outcome_unknown"}


def cancel_task(owner: int, task_id: str, if_match: str | int | None, now: datetime | None = None) -> dict:
    """Cancel an owned task at its current revision.

    Queued or awaiting tasks stop now. A running attempt is asked to stop and settles on its own; a
    running attempt whose lease already expired is settled as partial because its outcome is unknown.
    Repeating a recorded cancel at the current revision is a no-op; any other revision is a 412.
    """
    _check_owner(owner)
    current = _utc(now)
    stamp = _iso(current)
    with _tx() as conn:
        row = conn.execute("SELECT * FROM ops_tasks WHERE owner=? AND id=?", (owner, task_id)).fetchone()
        if row is None:
            raise DomainError(404, "task not found")
        if row["revision"] != store.require_version(if_match):
            raise DomainError(412, f"revision conflict; current revision is {row['revision']}")
        if row["state"] == "cancelled" or row["cancel_requested"]:
            return _cancel_view(row, "already_requested")
        if row["state"] not in ACTIVE_STATES:
            raise DomainError(409, f"task already {row['state']}; nothing to cancel")
        if row["state"] == "running" and (row["lease_expires_at"] or "") >= stamp:
            conn.execute("UPDATE ops_tasks SET cancel_requested=1, revision=revision+1, updated_at=? WHERE id=?",
                         (stamp, task_id))
            outcome = "requested"
        elif row["state"] == "running":
            _recover_row(conn, row, current, cancel=True)
            outcome = "outcome_unknown"
        else:
            code = _CANCEL_CODES.get(row["error_code"], "cancelled_by_owner")
            conn.execute("UPDATE ops_tasks SET state='cancelled', stage='cancelled', cancel_requested=1, "
                         "error_code=?, revision=revision+1, updated_at=? WHERE id=?", (code, stamp, task_id))
            outcome = "cancelled"
        return _cancel_view(conn.execute("SELECT * FROM ops_tasks WHERE id=?", (task_id,)).fetchone(), outcome)


def worker_heartbeat(worker: str, now: datetime | None = None) -> None:
    with _tx() as conn:
        conn.execute("INSERT INTO ops_workers(worker, heartbeat_at) VALUES(?,?) "
                     "ON CONFLICT(worker) DO UPDATE SET heartbeat_at=excluded.heartbeat_at", (worker, _iso(_utc(now))))


def worker_state(now: datetime | None = None) -> dict:
    with _tx() as conn:
        row = conn.execute("SELECT MAX(heartbeat_at) FROM ops_workers").fetchone()[0]
    if row is None:
        return {"state": "not_running", "last_heartbeat_at": None}
    age = (_utc(now) - datetime.fromisoformat(row)).total_seconds()
    return {"state": "stale" if age > HEARTBEAT_STALE_SECONDS else "running", "last_heartbeat_at": row}


# --- backup and restore ----------------------------------------------------------------

def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _legacy_encrypted_keys(db: Path) -> int:
    if not db.is_file():
        return 0
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_settings'").fetchone():
            return 0
        return conn.execute("SELECT COUNT(*) FROM user_settings WHERE api_key_enc IS NOT NULL AND api_key_enc<>''").fetchone()[0]
    finally:
        conn.close()


def _backup_sources(data_dir: Path) -> list[tuple[str, Path]]:
    files = [(name, data_dir / name) for name in BACKUP_FILES if (data_dir / name).is_file()]
    for folder in BACKUP_DIRS:
        root = data_dir / folder
        if root.is_dir() and not root.is_symlink():
            for path in sorted(root.rglob("*")):
                if path.is_symlink() or not path.is_file() or path.name.startswith(".") or path.suffix == ".key":
                    continue
                files.append((path.relative_to(data_dir).as_posix(), path))
    return files


def create_backup(dest_dir: Path | None = None, now: datetime | None = None) -> dict:
    """Write a zip with SQLite online-backup copies, referenced files and a hash manifest. No keys."""
    data_dir = Path(settings.data_dir)
    store.init_db()
    _connect().close()
    dest = Path(dest_dir) if dest_dir else data_dir / "backups"
    dest.mkdir(parents=True, exist_ok=True)
    os.chmod(dest, 0o700)
    stamp = _utc(now)
    entries = []
    with tempfile.TemporaryDirectory(dir=dest, prefix=".staging-") as staging:
        staged = []
        for name in BACKUP_DATABASES:
            source = data_dir / name
            if not source.is_file():
                continue
            target = Path(staging) / name
            src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
            dst = sqlite3.connect(target)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            staged.append((name, target))
        staged += _backup_sources(data_dir)
        encrypted = _legacy_encrypted_keys(Path(staging) / "forge.db")
        for name, path in staged:
            entries.append({"path": name, "sha256": _sha256_file(path), "bytes": path.stat().st_size})
        completeness = "incomplete_encrypted_keys_without_key" if encrypted else "complete_without_keys"
        manifest = {
            "format": BACKUP_FORMAT, "format_version": BACKUP_FORMAT_VERSION,
            "workspace_schema": store.SCHEMA_VERSION, "ops_schema": OPS_SCHEMA,
            "created_at": _iso(stamp), "files": entries, "excluded": list(EXCLUDED_FROM_BACKUP),
            "key_custody": {"included": False, "legacy_encrypted_api_keys": encrypted,
                            "detail": "Key material is never archived. Back up the master key separately; "
                                      "without it, stored encrypted API keys cannot be decrypted after restore."},
            "restore_completeness": completeness,
        }
        name = f"forge-backup-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.zip"
        archive = dest / name
        fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
            for entry, (_, path) in zip(entries, staged):
                zf.write(path, entry["path"])
    archive_sha = _sha256_file(archive)
    size = archive.stat().st_size
    with _tx() as conn:
        conn.execute("INSERT INTO ops_backups VALUES(?,?,?,?,?,?)",
                     (uuid.uuid4().hex, _iso(stamp), name, archive_sha, size, completeness))
    return {"archive": str(archive), "archive_sha256": archive_sha, "bytes": size, "manifest": manifest}


def _safe_member(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or ":" in name:
        return False
    parts = PurePosixPath(name).parts
    return all(p not in ("", ".", "..") for p in parts)


def validate_backup(archive: Path, verify_key: bool = False) -> dict:
    """Read-only check of an archive: names, sizes, hashes, SQLite integrity and schema. Writes only to a temp dir.

    With `verify_key`, also try the separately held key (FORGE_FERNET_KEY / FORGE_FERNET_KEY_FILE,
    never data_dir/fernet.key) on every encrypted API key in the archived forge.db.
    """
    issues: list[str] = []
    manifest = None
    key_verification = None
    try:
        zf = zipfile.ZipFile(archive)
    except (OSError, zipfile.BadZipFile):
        return {"valid": False, "issues": ["archive_unreadable"], "manifest": None}
    with zf, tempfile.TemporaryDirectory(prefix="forge-validate-") as tmp:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            issues.append("duplicate_entries")
        for info in infos:
            if not _safe_member(info.filename) or info.is_dir():
                issues.append("unsafe_entry_name")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                issues.append("symlink_entry")
            if PurePosixPath(info.filename).name == "fernet.key" or info.filename.endswith((".key", ".env")):
                issues.append("key_material_present")
        if sum(i.file_size for i in infos) > MAX_BACKUP_BYTES:
            issues.append("archive_too_large")
        if issues:
            return {"valid": False, "issues": sorted(set(issues)), "manifest": None}
        try:
            manifest = json.loads(zf.read("manifest.json"))
        except (KeyError, ValueError):
            return {"valid": False, "issues": ["manifest_missing_or_invalid"], "manifest": None}
        if manifest.get("format") != BACKUP_FORMAT or manifest.get("format_version") != BACKUP_FORMAT_VERSION:
            issues.append("unsupported_format")
        if manifest.get("workspace_schema", 0) > store.SCHEMA_VERSION or manifest.get("ops_schema", 0) > OPS_SCHEMA:
            issues.append("schema_newer_than_code")
        listed = {f.get("path"): f for f in manifest.get("files", []) if isinstance(f, dict)}
        if set(listed) != set(names) - {"manifest.json"}:
            issues.append("manifest_file_mismatch")
        for path, entry in listed.items():
            if path not in names:
                continue
            data = zf.read(path)
            if hashlib.sha256(data).hexdigest() != entry.get("sha256") or len(data) != entry.get("bytes"):
                issues.append("hash_mismatch")
                continue
            if path in BACKUP_DATABASES:
                target = Path(tmp) / path
                target.write_bytes(data)
                conn = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True)
                try:
                    if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        issues.append("sqlite_integrity_failed")
                except sqlite3.DatabaseError:
                    issues.append("sqlite_integrity_failed")
                finally:
                    conn.close()
                if (path == "forge.db" and _legacy_encrypted_keys(target)
                        and manifest.get("restore_completeness") == "complete_without_keys"):
                    issues.append("manifest_completeness_mismatch")
                if path == "forge.db" and verify_key:
                    key_verification = _verify_external_key(target)
        if "workspace.db" not in listed:
            issues.append("workspace_db_missing")
        if verify_key and key_verification is None and "forge.db" not in listed:
            key_verification = {"verified": True, "encrypted_api_keys": 0, "undecryptable_api_keys": 0,
                                "error": None}
    return {"valid": not issues, "issues": sorted(set(issues)), "manifest": manifest,
            "restore_completeness": (manifest or {}).get("restore_completeness"),
            "key_verification": key_verification}


def _verify_external_key(db: Path) -> dict:
    status = usersettings.key_status(db, external_only=True)
    count = status["encrypted_api_keys"]
    return {"verified": count == 0 or status["usable"], "encrypted_api_keys": count,
            "undecryptable_api_keys": status["undecryptable_api_keys"],
            "error": None if count == 0 else status["error"]}


def restore_backup(archive: Path, target_dir: Path, accept_missing_keys: bool = False,
                   verify_key: bool = False) -> dict:
    """Restore into a new, empty directory only, after validation. Never touches the live data dir.

    Archives never hold the key, so a backup with encrypted API keys is restored only when
    `verify_key` proves the separately held key decrypts every one of them, or when the operator
    explicitly accepts that those keys will be unusable and must be re-entered.
    """
    target = Path(target_dir)
    live = Path(settings.data_dir).resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise DomainError(409, "restore target must be a new or empty directory")
    if target.resolve() == live:
        raise DomainError(409, "restore target must not be the live data directory")
    report = validate_backup(archive, verify_key=verify_key)
    if not report["valid"]:
        raise DomainError(422, "backup_invalid: " + ",".join(report["issues"]))
    key_ok = bool(report["key_verification"] and report["key_verification"]["verified"])
    if report["manifest"].get("restore_completeness") != "complete_without_keys" and not (key_ok or accept_missing_keys):
        raise DomainError(409, "restore_external_key_does_not_decrypt_api_keys" if verify_key
                          else "restore_incomplete_keys_missing")
    target.mkdir(parents=True, exist_ok=True)
    os.chmod(target, 0o700)
    with zipfile.ZipFile(archive) as zf:
        for entry in report["manifest"]["files"]:
            dest = target / PurePosixPath(entry["path"])
            if not dest.resolve().is_relative_to(target.resolve()):
                raise DomainError(422, "backup_invalid: unsafe_entry_name")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(entry["path"]) as src, open(dest, "xb") as out:
                shutil.copyfileobj(src, out)
            os.chmod(dest, 0o600)
    sessions = 0
    legacy = target / "forge.db"
    if legacy.is_file():
        conn = sqlite3.connect(legacy)
        try:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'").fetchone():
                sessions = conn.execute("DELETE FROM sessions").rowcount
                conn.commit()
        finally:
            conn.close()
    return {"restored_to": str(target), "files": len(report["manifest"]["files"]),
            "sessions_invalidated": sessions, "migrations": "none_required_for_schema_1",
            "restore_completeness": report["manifest"].get("restore_completeness"),
            "key_custody": report["manifest"].get("key_custody"),
            "key_verification": report["key_verification"]}


def last_backup() -> dict | None:
    with _tx() as conn:
        row = conn.execute("SELECT * FROM ops_backups ORDER BY created_at DESC LIMIT 1").fetchone()
    return None if row is None else {k: row[k] for k in ("created_at", "archive_name", "archive_sha256",
                                                         "bytes", "restore_completeness")}


# --- operations ------------------------------------------------------------------------

def key_custody() -> dict:
    """Custody of the key for stored API keys, from the same resolution usersettings uses. No key material."""
    status = usersettings.key_status(Path(settings.data_dir) / "forge.db")
    external = status["source"] in ("env", "file")
    warnings, blockers = [], []
    if status["legacy_key_in_data_dir"]:
        warnings.append("legacy_key_in_data_dir")
    if status["encrypted_api_keys"]:
        warnings.append("encrypted_api_keys_not_restorable_from_backup_alone")
    if status["error"] and (status["external_key_configured"] or status["required"]):
        blockers.append("external_key_unavailable")
    elif status["error"]:
        warnings.append("legacy_key_invalid")
    if status["encrypted_api_keys"] and not external:
        blockers.append("encrypted_api_keys_without_external_key")
    if status["undecryptable_api_keys"] and (external or status["source"] == "data_dir"):
        blockers.append("configured_key_does_not_decrypt_api_keys")
    return {"source": status["source"], "required": status["required"],
            "external_key_configured": status["external_key_configured"],
            "external_key_valid": external and status["error"] is None,
            "error": status["error"], "legacy_key_in_data_dir": status["legacy_key_in_data_dir"],
            "legacy_encrypted_api_keys": status["encrypted_api_keys"],
            "undecryptable_api_keys": status["undecryptable_api_keys"],
            "startup_ok": startup_key_ok(status), "warnings": warnings, "blockers": blockers}


def startup_key_ok(status: dict | None = None) -> bool:
    """Fail closed: a configured or required key must resolve and decrypt every stored API key."""
    status = status or usersettings.key_status(Path(settings.data_dir) / "forge.db")
    if status["required"] and status["source"] not in ("env", "file"):
        return False
    return status["error"] is None and status["undecryptable_api_keys"] == 0


def _backup_state(backup: dict | None, custody: dict) -> str:
    if custody["blockers"]:
        return "blocked"
    if backup is None:
        return "never"
    return "available" if backup["restore_completeness"] == "complete_without_keys" else "incomplete"


def operations(owner: int) -> dict:
    _check_owner(owner)
    with _tx() as conn:
        counts = {s: 0 for s in STATES}
        for row in conn.execute("SELECT state, COUNT(*) n FROM ops_tasks WHERE owner=? GROUP BY state", (owner,)):
            counts[row["state"]] = row["n"]
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
    backup = last_backup()
    custody = key_custody()
    from . import workspace_ai
    state = workspace_ai.ai_state(owner)
    return {
        "storage": {"workspace_schema": store.SCHEMA_VERSION, "ops_schema": OPS_SCHEMA, "journal_mode": journal},
        "tasks": counts, "handlers": registered_kinds(owner), "worker": worker_state(),
        "model_jobs": {"enabled": state == "enabled", "reason": None if state == "enabled" else state},
        "backup": {"last": backup, "state": _backup_state(backup, custody),
                   "blockers": custody["blockers"], "restore_drill_recorded": False, "http_restore": False},
        "key_custody": custody,
        "renderer": workspace_render.renderer_status(),
    }


# --- HTTP ------------------------------------------------------------------------------

class TaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    input_ids: list[str] = Field(default_factory=list)
    idempotency_key: str


def _http(err: DomainError) -> HTTPException:
    return HTTPException(err.status, err.detail)


def build_router(current_user) -> APIRouter:
    router = APIRouter(prefix="/api/workspace")

    @router.get("/tasks")
    def list_tasks_route(user=Depends(current_user)) -> list[dict]:
        try:
            return list_tasks(user.id)
        except DomainError as err:
            raise _http(err)

    @router.get("/tasks/{task_id}")
    def get_task_route(task_id: str, user=Depends(current_user)) -> dict:
        try:
            return get_task(user.id, task_id)
        except DomainError as err:
            raise _http(err)

    @router.post("/tasks", status_code=201)
    def create_task_route(body: TaskIn, response: Response, user=Depends(current_user)) -> dict:
        try:
            task, created = enqueue(user.id, body.kind, body.input_ids, body.idempotency_key)
        except DomainError as err:
            raise _http(err)
        if not created:
            response.status_code = 200
        return task

    @router.post("/tasks/{task_id}/cancel")
    def cancel_task_route(task_id: str, response: Response, if_match: str | None = Header(default=None, alias="If-Match"),
                          user=Depends(current_user)) -> dict:
        try:
            task = cancel_task(user.id, task_id, if_match)
        except DomainError as err:
            raise _http(err)
        response.headers["ETag"] = f'"{task["revision"]}"'
        return task

    @router.get("/operations")
    def operations_route(user=Depends(current_user)) -> dict:
        try:
            return operations(user.id)
        except DomainError as err:
            raise _http(err)

    return router
