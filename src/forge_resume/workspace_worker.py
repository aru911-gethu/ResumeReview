"""Workspace worker and operator CLI: `python -m forge_resume.workspace_worker <command>`.

run              lease and execute registered tasks until stopped, with heartbeats (after check-key)
check-key        exit 0 only if the configured/required API-key encryption key resolves and decrypts
                 every stored API key; prints custody status, never key material
once             execute at most one due task (diagnostics)
health           exit 0 only if a worker heartbeat is fresh
backup           write a keyless backup archive (default data_dir/backups)
validate-backup  read-only archive check; --verify-key also tests the separately held key
restore          restore a validated archive into a new, empty directory (never the live data)
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

from . import workspace_ops as ops
from .workspace_store import DomainError

POLL_SECONDS = 2.0
HEARTBEAT_SECONDS = 15.0
LEASE_RENEW_SECONDS = 30.0


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def _run_with_lease(task: dict, worker: str) -> str:
    stop = threading.Event()

    def renew():
        while not stop.wait(LEASE_RENEW_SECONDS):
            if not ops.extend_lease(task["id"], worker):
                return

    thread = threading.Thread(target=renew, daemon=True)
    thread.start()
    try:
        return ops.execute(task, worker)
    finally:
        stop.set()
        thread.join(timeout=5)


def run_once(worker: str) -> str | None:
    task = ops.claim(worker)
    if task is None:
        return None
    return _run_with_lease(task, worker)


def run_forever(worker: str, stop: threading.Event) -> None:
    last_beat = 0.0
    while not stop.is_set():
        if time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
            ops.worker_heartbeat(worker)
            last_beat = time.monotonic()
        if run_once(worker) is None:
            stop.wait(POLL_SECONDS)


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    from . import workspace_handlers
    workspace_handlers.register_all()   # UC-10 R4: the same set as the web process
    parser = argparse.ArgumentParser(prog="forge_resume.workspace_worker")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run")
    sub.add_parser("once")
    sub.add_parser("health")
    sub.add_parser("check-key")
    backup = sub.add_parser("backup")
    backup.add_argument("--dest", type=Path, default=None)
    validate = sub.add_parser("validate-backup")
    validate.add_argument("archive", type=Path)
    validate.add_argument("--verify-key", action="store_true",
                          help="check FORGE_FERNET_KEY(_FILE) decrypts every encrypted API key in the archive")
    restore = sub.add_parser("restore")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--target", type=Path, required=True)
    restore.add_argument("--accept-missing-keys", action="store_true",
                         help="restore although stored encrypted API keys will be unusable")
    restore.add_argument("--verify-key", action="store_true",
                         help="allow encrypted API keys when FORGE_FERNET_KEY(_FILE) decrypts all of them")
    args = parser.parse_args(argv)

    try:
        if args.command in ("run", "check-key"):
            custody = ops.key_custody()
            if args.command == "check-key" or not custody["startup_ok"]:
                print(json.dumps({k: custody[k] for k in ("source", "required", "error", "startup_ok",
                                                          "warnings", "blockers")}),
                      file=sys.stdout if custody["startup_ok"] else sys.stderr)
            if not custody["startup_ok"]:
                return 3
            if args.command == "check-key":
                return 0
            stop = threading.Event()
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda *_: stop.set())
            run_forever(worker_id(), stop)
            return 0
        if args.command == "once":
            print(json.dumps({"state": run_once(worker_id())}))
            return 0
        if args.command == "health":
            state = ops.worker_state()
            print(json.dumps(state))
            return 0 if state["state"] == "running" else 1
        if args.command == "backup":
            result = ops.create_backup(args.dest)
            print(json.dumps({k: result[k] for k in ("archive", "archive_sha256", "bytes")}
                             | {"restore_completeness": result["manifest"]["restore_completeness"]}))
            return 0
        if args.command == "validate-backup":
            report = ops.validate_backup(args.archive, verify_key=args.verify_key)
            print(json.dumps({k: report.get(k) for k in ("valid", "issues", "restore_completeness",
                                                         "key_verification")}))
            key_ok = not args.verify_key or bool(report["key_verification"] and report["key_verification"]["verified"])
            return 0 if report["valid"] and key_ok else 1
        if args.command == "restore":
            print(json.dumps(ops.restore_backup(args.archive, args.target, args.accept_missing_keys,
                                                verify_key=args.verify_key)))
            return 0
    except DomainError as err:
        print(json.dumps({"error": err.detail, "status": err.status}), file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
