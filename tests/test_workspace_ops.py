"""Durable tasks, leases, retries, operations status and keyless backup/restore (offline)."""
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from forge_resume import auth, workspace_ops as ops, workspace_store as store, workspace_worker
from forge_resume.config import settings
from forge_resume.workspace_store import DomainError

T0 = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def handlers():
    calls = []

    def ok(owner, input_ids, task):
        calls.append((owner, input_ids, task["attempt"]))
        return {"result_ids": ["out1"]}

    ops.register_handler("test.ok", ok)
    yield calls
    for kind in [k["kind"] for k in ops.registered_kinds()]:
        ops.unregister_handler(kind)


def _record(owner=1):
    return store.create(owner, "evidence", {"title": "t"})["id"]


def test_unknown_kind_and_bad_inputs_rejected():
    for args, status in [(("nope", [], "key-000001"), 400), (("test.ok", ["../x"], "key-000001"), 400),
                         (("test.ok", [], "short"), 400), (("test.ok", "notalist", "key-000001"), 400)]:
        with pytest.raises(DomainError) as err:
            ops.enqueue(1, *args)
        assert err.value.status == status


def test_model_handlers_hard_refused():
    ops.register_handler("test.model", lambda *a: {"result_ids": []}, uses_model=True)
    with pytest.raises(DomainError) as err:
        ops.enqueue(1, "test.model", [], "key-000001")
    assert (err.value.status, err.value.detail) == (409, "blocked_egress_not_configured")


def test_idempotent_enqueue_and_key_reuse_conflict():
    rid = _record()
    first, created = ops.enqueue(1, "test.ok", [rid], "key-000001")
    again, created_again = ops.enqueue(1, "test.ok", [rid], "key-000001")
    assert created and not created_again and first["id"] == again["id"]
    with pytest.raises(DomainError) as err:
        ops.enqueue(1, "test.ok", [], "key-000001")
    assert err.value.status == 409
    assert first["kind"] == "task" and first["data"]["state"] == "queued" and first["revision"] == 1


def test_other_owners_inputs_and_tasks_are_not_found():
    foreign = _record(owner=2)
    with pytest.raises(DomainError) as err:
        ops.enqueue(1, "test.ok", [foreign], "key-000001")
    assert err.value.status == 404
    task, _ = ops.enqueue(2, "test.ok", [foreign], "key-000001")
    with pytest.raises(DomainError) as err:
        ops.get_task(1, task["id"])
    assert err.value.status == 404
    assert ops.list_tasks(1) == []


def test_claim_execute_succeeds_once(handlers):
    rid = _record()
    task, _ = ops.enqueue(1, "test.ok", [rid], "key-000001", now=T0)
    claimed = ops.claim("w1", now=T0)
    assert claimed["id"] == task["id"] and claimed["data"]["attempt"] == 1
    assert ops.claim("w2", now=T0) is None
    assert ops.execute(claimed, "w1") == "succeeded"
    done = ops.get_task(1, task["id"])
    assert done["data"]["state"] == "succeeded" and done["data"]["result_ids"] == ["out1"]
    assert handlers == [(1, [rid], 1)]


def test_expired_lease_recovers_and_stale_worker_cannot_settle(handlers):
    task, _ = ops.enqueue(1, "test.ok", [], "key-000001", now=T0)
    stale = ops.claim("w1", now=T0)
    later = T0 + timedelta(seconds=ops.LEASE_SECONDS + 1)
    assert ops.claim("w2", now=later) is None  # requeued with backoff, not immediately re-run
    fresh = ops.claim("w2", now=later + timedelta(minutes=10))
    assert fresh["id"] == task["id"] and fresh["data"]["attempt"] == 2
    assert ops._settle(task["id"], "w1", 1, "succeeded", None, ["dup"], None, later) is False
    assert ops.execute(fresh, "w2") == "succeeded"
    assert ops.get_task(1, task["id"])["data"]["result_ids"] == ["out1"]
    assert stale["data"]["attempt"] == 1


def test_lease_expiry_exhausts_bounded_attempts():
    ops.register_handler("test.once", lambda *a: {"result_ids": []}, max_attempts=1)
    task, _ = ops.enqueue(1, "test.once", [], "key-000001", now=T0)
    ops.claim("w1", now=T0)
    ops.claim("w2", now=T0 + timedelta(hours=1))
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"]) == ("failed", "lease_expired_retries_exhausted")


def test_model_task_lease_expiry_never_blindly_retries():
    ops.register_handler("test.paid", lambda *a: {"result_ids": []})
    task, _ = ops.enqueue(1, "test.paid", [], "key-000001", now=T0)
    ops.claim("w1", now=T0)
    ops.register_handler("test.paid", lambda *a: {"result_ids": []}, uses_model=True)
    ops.claim("w2", now=T0 + timedelta(hours=1))
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"]) == ("awaiting_input", "paid_call_outcome_unknown")


def test_retryable_error_backs_off_then_fails_bounded():
    attempts = []

    def flaky(owner, ids, task):
        attempts.append(task["attempt"])
        raise ops.RetryableTaskError("busy")

    ops.register_handler("test.flaky", flaky, max_attempts=2)
    task, _ = ops.enqueue(1, "test.flaky", [], "key-000001", now=T0)
    assert ops.execute(ops.claim("w", now=T0), "w") == "queued"
    data = ops.get_task(1, task["id"])["data"]
    assert data["state"] == "queued" and data["error_code"] == "busy"
    assert datetime.fromisoformat(data["run_after"]) > datetime.now(timezone.utc)
    assert ops.execute(ops.claim("w", now=datetime.now(timezone.utc) + timedelta(hours=1)), "w") == "failed"
    assert ops.get_task(1, task["id"])["data"]["error_code"] == "retries_exhausted"
    assert attempts == [1, 2]


def test_handler_error_is_redacted():
    def boom(owner, ids, task):
        raise ValueError("secret resume text")

    ops.register_handler("test.boom", boom)
    task, _ = ops.enqueue(1, "test.boom", [], "key-000001")
    ops.execute(ops.claim("w"), "w")
    data = ops.get_task(1, task["id"])["data"]
    assert data["state"] == "failed" and data["error_code"] == "handler_error_ValueError"
    assert "secret" not in json.dumps(data)


def test_revoked_input_fails_at_execution():
    rid = _record()
    ops.enqueue(1, "test.ok", [rid], "key-000001")
    claimed = ops.claim("w")
    with store.transaction() as conn:
        conn.execute("UPDATE records SET owner=2 WHERE id=?", (rid,))
    assert ops.execute(claimed, "w") == "failed"
    assert ops.get_task(1, claimed["id"])["data"]["error_code"] == "input_not_found"


def test_worker_cli_once_and_health(capsys):
    ops.enqueue(1, "test.ok", [], "key-000001")
    assert workspace_worker.main(["once"]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "succeeded"
    assert workspace_worker.main(["health"]) == 1
    ops.worker_heartbeat("w")
    assert workspace_worker.main(["health"]) == 0


# --- HTTP ------------------------------------------------------------------------------

def _client(user_id=1):
    app = FastAPI()
    app.include_router(ops.build_router(lambda: auth.User(id=user_id, username=f"u{user_id}")))
    return TestClient(app)


def test_task_routes():
    client = _client()
    body = {"kind": "test.ok", "input_ids": [], "idempotency_key": "key-000001"}
    created = client.post("/api/workspace/tasks", json=body)
    assert created.status_code == 201
    assert client.post("/api/workspace/tasks", json=body).status_code == 200
    assert client.post("/api/workspace/tasks", json={**body, "handler": "os.system"}).status_code == 422
    assert client.post("/api/workspace/tasks", json={**body, "kind": "shell"}).status_code == 400
    task_id = created.json()["id"]
    assert client.get(f"/api/workspace/tasks/{task_id}").json()["data"]["state"] == "queued"
    assert [t["id"] for t in client.get("/api/workspace/tasks").json()] == [task_id]
    assert _client(2).get(f"/api/workspace/tasks/{task_id}").status_code == 404


def test_operations_route_reports_real_state_without_secrets():
    (settings.data_dir / "fernet.key").write_bytes(b"SUPERSECRETKEY")
    data = _client().get("/api/workspace/operations").json()
    assert data["model_jobs"]["enabled"] is False
    assert data["renderer"]["state"] == "not_configured"
    assert data["worker"]["state"] == "not_running"
    assert data["backup"]["state"] == "never" and data["backup"]["http_restore"] is False
    assert data["key_custody"]["legacy_key_in_data_dir"] is True
    assert "SUPERSECRETKEY" not in json.dumps(data)


# --- backup and restore ----------------------------------------------------------------

def _legacy_db(with_key=True):
    conn = sqlite3.connect(settings.data_dir / "forge.db")
    conn.execute("CREATE TABLE user_settings(user_id INTEGER PRIMARY KEY, backend TEXT, api_key_enc TEXT, model TEXT)")
    conn.execute("CREATE TABLE sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires_at TEXT)")
    conn.execute("INSERT INTO sessions VALUES('tok', 1, '2099')")
    if with_key:
        conn.execute("INSERT INTO user_settings VALUES(1, 'api', 'gAAAAciphertext', NULL)")
    conn.commit()
    conn.close()


def _seed(with_key=True):
    rid = store.create(1, "evidence", {"title": "kept"})["id"]
    _legacy_db(with_key)
    (settings.data_dir / "fernet.key").write_bytes(b"SUPERSECRETKEY")
    art = settings.data_dir / "workspace_artifacts" / "1"
    art.mkdir(parents=True)
    (art / ("a" * 64 + ".pdf")).write_bytes(b"%PDF-1.4 x")
    return rid


def test_backup_is_keyless_and_reports_incomplete_keys():
    _seed()
    result = ops.create_backup()
    with zipfile.ZipFile(result["archive"]) as zf:
        names = set(zf.namelist())
        assert "fernet.key" not in names and not any(n.endswith(".key") for n in names)
        assert {"manifest.json", "workspace.db", "forge.db", f"workspace_artifacts/1/{'a' * 64}.pdf"} <= names
        assert all(b"SUPERSECRETKEY" not in zf.read(n) for n in names)
    manifest = result["manifest"]
    assert manifest["restore_completeness"] == "incomplete_encrypted_keys_without_key"
    assert manifest["key_custody"]["included"] is False
    status = ops.operations(1)
    assert status["backup"]["state"] == "blocked"
    assert "encrypted_api_keys_without_external_key" in status["backup"]["blockers"]


def test_validate_then_restore_into_fresh_dir_only(tmp_path):
    rid = _seed(with_key=False)
    archive = ops.create_backup()["archive"]
    report = ops.validate_backup(archive)
    assert report["valid"] and report["restore_completeness"] == "complete_without_keys"
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "x").write_text("keep")
    with pytest.raises(DomainError) as err:
        ops.restore_backup(archive, occupied)
    assert err.value.status == 409 and (occupied / "x").read_text() == "keep"
    with pytest.raises(DomainError):
        ops.restore_backup(archive, settings.data_dir)
    target = tmp_path / "fresh"
    result = ops.restore_backup(archive, target)
    assert result["sessions_invalidated"] == 1 and not (target / "fernet.key").exists()
    conn = sqlite3.connect(target / "workspace.db")
    assert conn.execute("SELECT COUNT(*) FROM records WHERE id=?", (rid,)).fetchone()[0] == 1
    conn.close()
    live = sqlite3.connect(settings.data_dir / "forge.db")
    assert live.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    live.close()


def test_restore_refuses_missing_key_unless_accepted(tmp_path):
    _seed(with_key=True)
    archive = ops.create_backup()["archive"]
    with pytest.raises(DomainError) as err:
        ops.restore_backup(archive, tmp_path / "r1")
    assert err.value.detail == "restore_incomplete_keys_missing" and not (tmp_path / "r1").exists()
    result = ops.restore_backup(archive, tmp_path / "r2", accept_missing_keys=True)
    assert result["restore_completeness"] == "incomplete_encrypted_keys_without_key"


def _rewrite(archive, out, mutate):
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(out, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            name, data = mutate(name, data)
            dst.writestr(name, data)
    return out


@pytest.mark.parametrize("mutate, issue", [
    (lambda n, d: (n, d + b"x") if n == "forge.db" else (n, d), "hash_mismatch"),
    (lambda n, d: ("../" + n, d) if n == "forge.db" else (n, d), "unsafe_entry_name"),
    (lambda n, d: ("fernet.key", d) if n == "forge.db" else (n, d), "key_material_present"),
    (lambda n, d: (n, b"{}") if n == "manifest.json" else (n, d), "unsupported_format"),
])
def test_validation_rejects_tampered_archives(tmp_path, mutate, issue):
    _seed(with_key=False)
    archive = ops.create_backup()["archive"]
    bad = _rewrite(archive, tmp_path / "bad.zip", mutate)
    report = ops.validate_backup(bad)
    assert not report["valid"] and issue in report["issues"]
    with pytest.raises(DomainError) as err:
        ops.restore_backup(bad, tmp_path / "target")
    assert err.value.status == 422 and not (tmp_path / "target").exists()


def test_backup_cli_round_trip(tmp_path, capsys):
    _seed(with_key=False)
    assert workspace_worker.main(["backup", "--dest", str(tmp_path / "b")]) == 0
    archive = json.loads(capsys.readouterr().out)["archive"]
    assert workspace_worker.main(["validate-backup", archive]) == 0
    capsys.readouterr()
    assert workspace_worker.main(["restore", archive, "--target", str(tmp_path / "data")]) == 0


def test_manifest_cannot_hide_encrypted_keys(tmp_path):
    _seed(with_key=True)
    archive = ops.create_backup()["archive"]

    def lie(name, data):
        if name != "manifest.json":
            return name, data
        manifest = json.loads(data)
        manifest["restore_completeness"] = "complete_without_keys"
        return name, json.dumps(manifest).encode()

    report = ops.validate_backup(_rewrite(archive, tmp_path / "lie.zip", lie))
    assert not report["valid"] and "manifest_completeness_mismatch" in report["issues"]


# --- UC-10 R4: AI work in the background queue ----------------------------------------------------

from types import SimpleNamespace

from pydantic import BaseModel

from forge_resume import llm, usersettings, workspace_ai, workspace_handlers


class _Out(BaseModel):
    a: int


def _grant(monkeypatch, purposes=("fit",), enabled=True, revoked=False, request_cap=5):
    monkeypatch.setattr(usersettings, "get_api_key", lambda uid: "owner-key")
    monkeypatch.setattr(auth, "get_user", lambda uid: auth.User(id=uid, username=f"u{uid}", role="user"))
    existing = workspace_ai.get_grant(1)
    data = {"enabled": enabled, "purposes": list(purposes), "data_classes": ["jd_public", "career_private"],
            "daily_request_cap": request_cap, "daily_token_cap": 100_000, "actor": 1,
            "granted_at": store.now(), "revoked_at": store.now() if revoked else None}
    if existing:
        return store.update(1, workspace_ai.GRANT, existing["id"], existing["revision"], data)
    return store.create(1, workspace_ai.GRANT, data)


def _fake_sdk(monkeypatch):
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(text='{"a": 1}')], usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    return calls


def test_model_task_with_purpose_enqueues_when_granted(monkeypatch):
    _grant(monkeypatch)
    ops.register_handler("test.ai", lambda *a: {"result_ids": []}, uses_model=True, purpose="fit", max_attempts=1)
    task, created = ops.enqueue(1, "test.ai", [], "key-000001")
    assert created and task["data"]["state"] == "queued"


def test_model_task_blocked_codes(monkeypatch):
    ops.register_handler("test.ai", lambda *a: {"result_ids": []}, uses_model=True, purpose="fit", max_attempts=1)
    monkeypatch.setattr(usersettings, "get_api_key", lambda uid: "owner-key")
    with pytest.raises(DomainError) as err:
        ops.enqueue(1, "test.ai", [], "key-000001")
    assert (err.value.status, err.value.detail) == (409, "blocked_egress_not_configured")
    _grant(monkeypatch, enabled=False, revoked=True)
    with pytest.raises(DomainError) as err:
        ops.enqueue(1, "test.ai", [], "key-000002")
    assert err.value.detail == "blocked_egress_revoked"
    _grant(monkeypatch, purposes=("research",))
    with pytest.raises(DomainError) as err:
        ops.enqueue(1, "test.ai", [], "key-000003")
    assert err.value.detail == "blocked_data_class_not_permitted"


def test_model_task_rechecks_grant_at_execute(monkeypatch):
    ran = []
    _grant(monkeypatch)
    ops.register_handler("test.ai", lambda *a: ran.append(a) or {"result_ids": []}, uses_model=True, purpose="fit",
                         max_attempts=1)
    task, _ = ops.enqueue(1, "test.ai", [], "key-000001")
    _grant(monkeypatch, enabled=False, revoked=True)
    assert ops.execute(ops.claim("w"), "w") == "failed"
    data = ops.get_task(1, task["id"])["data"]
    assert data["error_code"] == "blocked_egress_revoked" and ran == []


def test_model_task_runs_with_owner_context_and_clears_it(monkeypatch):
    _grant(monkeypatch)
    sdk = _fake_sdk(monkeypatch)
    seen = []

    def handler(owner, ids, task):
        seen.append(llm._owner())
        llm.call_json("s", "u", _Out, purpose="fit")
        return {"result_ids": []}

    ops.register_handler("test.ai", handler, uses_model=True, purpose="fit", max_attempts=1)
    task, _ = ops.enqueue(1, "test.ai", [], "key-000001")
    assert ops.execute(ops.claim("w"), "w") == "succeeded"
    assert seen == [1] and llm._owner() is None and len(sdk) == 1
    assert len(store.list_records(1, workspace_ai.MODEL_CALL)) == 1


def test_model_task_budget_block_is_final(monkeypatch):
    _grant(monkeypatch, request_cap=1)
    _fake_sdk(monkeypatch)

    def handler(owner, ids, task):
        llm.call_json("s", "u", _Out, purpose="fit")
        llm.call_json("s", "u", _Out, purpose="fit")
        return {"result_ids": []}

    ops.register_handler("test.ai", handler, uses_model=True, purpose="fit", max_attempts=3)
    task, _ = ops.enqueue(1, "test.ai", [], "key-000001")
    assert ops.execute(ops.claim("w"), "w") == "failed"
    data = ops.get_task(1, task["id"])["data"]
    assert data["state"] == "failed" and data["error_code"] == "blocked_budget"
    assert ops.claim("w2") is None


def test_operations_model_jobs_follow_the_grant(monkeypatch):
    monkeypatch.setattr(usersettings, "get_api_key", lambda uid: "owner-key")
    assert ops.operations(1)["model_jobs"] == {"enabled": False, "reason": "blocked_egress_not_configured"}
    _grant(monkeypatch)
    ops.register_handler("test.ai", lambda *a: {"result_ids": []}, uses_model=True, purpose="fit", max_attempts=1)
    out = ops.operations(1)
    assert out["model_jobs"] == {"enabled": True, "reason": None}
    row = next(h for h in out["handlers"] if h["kind"] == "test.ai")
    assert row["enabled"] is True and row["purpose"] == "fit"


REGISTERED_KINDS: list[str] = ["discovery.daily_check", "discovery.rank"]   # update in the step that adds a real handler (S2.3, S2.4)


def test_register_all_is_repeatable():
    for kind in [k["kind"] for k in ops.registered_kinds()]:
        ops.unregister_handler(kind)
    workspace_handlers.register_all()
    workspace_handlers.register_all()
    assert [k["kind"] for k in ops.registered_kinds()] == REGISTERED_KINDS
