"""Owner-checked task cancellation: preconditions, worker races, retries, recovery and truthful results (offline)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from forge_resume import auth, workspace_ops as ops, workspace_store as store, workspace_worker
from forge_resume.workspace_store import DomainError

T0 = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
LATER = T0 + timedelta(seconds=ops.LEASE_SECONDS + 1)
UI = Path(__file__).resolve().parents[1] / "frontend" / "src" / "pages" / "workspace" / "SettingsOpsPage.tsx"


@pytest.fixture(autouse=True)
def calls():
    seen = []

    def ok(owner, input_ids, task):
        seen.append(task["attempt"])
        return {"result_ids": ["out1"]}

    ops.register_handler("test.ok", ok)
    yield seen
    for kind in [k["kind"] for k in ops.registered_kinds()]:
        ops.unregister_handler(kind)


def _queued(kind="test.ok", key="key-000001"):
    return ops.enqueue(1, kind, [], key, now=T0)[0]


def _attempts(task_id):
    with store.transaction() as conn:
        return [tuple(r) for r in conn.execute(
            "SELECT attempt, outcome, error_code, finished_at IS NOT NULL FROM ops_task_attempts "
            "WHERE task_id=? ORDER BY attempt", (task_id,))]


def _client(user_id=1):
    app = FastAPI()
    app.include_router(ops.build_router(lambda: auth.User(id=user_id, username=f"u{user_id}")))
    return TestClient(app)


# --- API and preconditions ---------------------------------------------------------------

def test_owner_isolation_hides_foreign_tasks():
    task = _queued()
    with pytest.raises(DomainError) as err:
        ops.cancel_task(2, task["id"], '"1"', now=T0)
    assert err.value.status == 404
    response = _client(2).post(f"/api/workspace/tasks/{task['id']}/cancel", headers={"If-Match": '"1"'})
    assert response.status_code == 404
    response = _client(2).post(f"/api/workspace/tasks/{task['id']}/cancel")
    assert response.status_code == 404
    assert ops.get_task(1, task["id"])["data"]["state"] == "queued"


def test_if_match_required_exact_and_current():
    task = _queued()
    client = _client()
    url = f"/api/workspace/tasks/{task['id']}/cancel"
    assert client.post(url).status_code == 428
    assert client.post(url, headers={"If-Match": "W/1"}).status_code == 400
    stale = client.post(url, headers={"If-Match": '"2"'})
    assert stale.status_code == 412 and "current revision is 1" in stale.json()["detail"]
    assert ops.get_task(1, task["id"])["revision"] == 1
    done = client.post(url, headers={"If-Match": '"1"'})
    assert done.status_code == 200 and done.headers["ETag"] == '"2"'
    body = done.json()
    assert body["data"]["state"] == "cancelled" and body["cancellation"] == {"outcome": "cancelled",
                                                                             "in_flight_attempt": None}


def test_queued_cancel_stops_immediately_and_replay_is_idempotent(calls):
    task = _queued()
    result = ops.cancel_task(1, task["id"], '"1"', now=T0)
    data = result["data"]
    assert (data["state"], data["stage"], data["error_code"], data["cancel_requested"]) == (
        "cancelled", "cancelled", "cancelled_by_owner", True)
    with pytest.raises(DomainError) as err:
        ops.cancel_task(1, task["id"], '"1"', now=T0)
    assert (err.value.status, err.value.detail) == (412, "revision conflict; current revision is 2")
    replay = ops.cancel_task(1, task["id"], f'"{result['revision']}"', now=T0)
    assert replay["cancellation"]["outcome"] == "already_requested" and replay["revision"] == result["revision"]
    assert ops.get_task(1, task["id"])["updated_at"] == result["updated_at"]
    assert ops.claim("w", now=T0 + timedelta(days=1)) is None
    assert calls == [] and _attempts(task["id"]) == []
    again, created = ops.enqueue(1, "test.ok", [], "key-000001")
    assert not created and again["data"]["state"] == "cancelled"


def test_awaiting_input_cancels_immediately_and_model_work_stays_blocked():
    ops.register_handler("test.paid", lambda *a: {"result_ids": []})
    task = _queued("test.paid")
    ops.claim("w1", now=T0)
    ops.register_handler("test.paid", lambda *a: {"result_ids": []}, uses_model=True)
    ops.claim("w2", now=LATER)
    waiting = ops.get_task(1, task["id"])
    assert waiting["data"]["state"] == "awaiting_input"
    data = ops.cancel_task(1, task["id"], f'"{waiting["revision"]}"', now=LATER)["data"]
    assert (data["state"], data["error_code"]) == ("cancelled", "cancelled_paid_call_outcome_unknown")
    with pytest.raises(DomainError) as err:
        ops.enqueue(1, "test.paid", [], "key-000002")
    assert (err.value.status, err.value.detail) == (409, "blocked_egress_not_configured")
    assert ops.operations(1)["model_jobs"]["enabled"] is False


def test_terminal_task_conflict_is_explicit_and_results_untouched():
    task = _queued()
    assert ops.execute(ops.claim("w", now=T0), "w") == "succeeded"
    done = ops.get_task(1, task["id"])
    with pytest.raises(DomainError) as err:
        ops.cancel_task(1, task["id"], f'"{done["revision"]}"', now=T0)
    assert (err.value.status, err.value.detail) == (409, "task already succeeded; nothing to cancel")
    after = ops.get_task(1, task["id"])
    assert after == done and after["data"]["result_ids"] == ["out1"] and after["data"]["cancel_requested"] is False


# --- worker interaction ------------------------------------------------------------------

def test_cancel_before_handler_runs_never_calls_handler(calls):
    task = _queued()
    claimed = ops.claim("w", now=T0)
    requested = ops.cancel_task(1, task["id"], f'"{claimed["revision"]}"', now=T0)
    assert requested["data"]["state"] == "running" and requested["data"]["cancel_requested"] is True
    assert requested["cancellation"] == {"outcome": "requested", "in_flight_attempt": 1}
    assert ops.extend_lease(task["id"], "w", now=T0) is True
    assert ops.execute(claimed, "w") == "cancelled"
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"], data["result_ids"]) == ("cancelled", "cancelled_before_start", [])
    assert calls == [] and _attempts(task["id"]) == [(1, "cancelled", "cancelled_before_start", 1)]


def test_cancel_during_handler_keeps_committed_outputs_as_partial():
    def writes(owner, ids, task):
        current = ops.get_task(owner, task["id"])
        ops.cancel_task(owner, task["id"], f'"{current["revision"]}"', now=T0)
        return {"result_ids": ["r1", "r2"]}

    ops.register_handler("test.writes", writes)
    task = _queued("test.writes")
    assert ops.execute(ops.claim("w", now=T0), "w") == "partial"
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"], data["result_ids"]) == ("partial", "cancelled_after_output", ["r1", "r2"])
    assert data["cancel_requested"] is True


def test_cancel_during_handler_without_outputs_does_not_claim_success():
    def quiet(owner, ids, task):
        ops.cancel_task(owner, task["id"], f'"{ops.get_task(owner, task["id"])["revision"]}"', now=T0)
        return {"result_ids": []}

    ops.register_handler("test.quiet", quiet)
    task = _queued("test.quiet")
    assert ops.execute(ops.claim("w", now=T0), "w") == "cancelled"
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"]) == ("cancelled", "cancelled_after_attempt")


def test_settle_before_cancel_wins_race_and_cancel_reports_conflict():
    task = _queued()
    claimed = ops.claim("w", now=T0)
    assert ops.execute(claimed, "w") == "succeeded"
    with pytest.raises(DomainError) as err:
        ops.cancel_task(1, task["id"], f'"{claimed["revision"]}"', now=T0)
    assert err.value.status == 412
    done = ops.get_task(1, task["id"])
    with pytest.raises(DomainError) as err:
        ops.cancel_task(1, task["id"], f'"{done["revision"]}"', now=T0)
    assert err.value.status == 409
    assert ops.get_task(1, task["id"]) == done and done["data"]["state"] == "succeeded"


def test_cancel_skips_automatic_retry():
    attempts = []

    def flaky(owner, ids, task):
        attempts.append(task["attempt"])
        ops.cancel_task(owner, task["id"], f'"{ops.get_task(owner, task["id"])["revision"]}"', now=T0)
        raise ops.RetryableTaskError("busy")

    ops.register_handler("test.flaky", flaky, max_attempts=3)
    task = _queued("test.flaky")
    assert ops.execute(ops.claim("w", now=T0), "w") == "cancelled"
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"], data["run_after"]) == ("cancelled", "cancelled_retry_skipped", task["data"]["run_after"])
    assert ops.claim("w", now=T0 + timedelta(days=1)) is None and attempts == [1]


def test_cancel_queued_retry_between_attempts():
    def flaky(owner, ids, task):
        raise ops.RetryableTaskError("busy")

    ops.register_handler("test.flaky", flaky, max_attempts=3)
    task = _queued("test.flaky")
    assert ops.execute(ops.claim("w", now=T0), "w") == "queued"
    waiting = ops.get_task(1, task["id"])
    data = ops.cancel_task(1, task["id"], f'"{waiting["revision"]}"', now=T0)["data"]
    assert (data["state"], data["attempt"]) == ("cancelled", 1)
    assert ops.claim("w", now=T0 + timedelta(days=1)) is None


def test_handler_failure_after_cancel_stays_failed_with_request_visible():
    def boom(owner, ids, task):
        ops.cancel_task(owner, task["id"], f'"{ops.get_task(owner, task["id"])["revision"]}"', now=T0)
        raise ValueError("private text")

    ops.register_handler("test.boom", boom)
    task = _queued("test.boom")
    assert ops.execute(ops.claim("w", now=T0), "w") == "failed"
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"], data["cancel_requested"]) == ("failed", "handler_error_ValueError", True)
    current = ops.get_task(1, task["id"])
    replay = ops.cancel_task(1, task["id"], f'"{current["revision"]}"', now=T0)
    assert replay["cancellation"]["outcome"] == "already_requested" and replay["data"]["state"] == "failed"


# --- lease expiry and lost leases --------------------------------------------------------

def test_requested_cancel_with_expired_lease_is_partial_unknown_not_requeued(calls):
    task = _queued()
    claimed = ops.claim("w1", now=T0)
    ops.cancel_task(1, task["id"], f'"{claimed["revision"]}"', now=T0)
    assert ops.claim("w2", now=LATER + timedelta(days=1)) is None
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"], data["attempt"]) == ("partial", "lease_expired_outcome_unknown", 1)
    assert _attempts(task["id"]) == [(1, "lease_expired", "lease_expired_outcome_unknown", 1)]
    assert ops.execute(claimed, "w1") == "lease_lost" and calls == []


def test_cancel_after_lease_expiry_reports_unknown_outcome_without_requeue(calls):
    task = _queued()
    claimed = ops.claim("w1", now=T0)
    result = ops.cancel_task(1, task["id"], f'"{claimed["revision"]}"', now=LATER)
    assert result["cancellation"] == {"outcome": "outcome_unknown", "in_flight_attempt": None}
    data = result["data"]
    assert (data["state"], data["error_code"], data["lease_expires_at"], data["cancel_requested"]) == (
        "partial", "lease_expired_outcome_unknown", None, True)
    assert _attempts(task["id"]) == [(1, "lease_expired", "lease_expired_outcome_unknown", 1)]
    assert ops.claim("w2", now=LATER + timedelta(days=1)) is None
    assert ops.execute(claimed, "w1") == "lease_lost" and calls == []
    assert ops.get_task(1, task["id"])["data"]["state"] == "partial"


def test_cancel_queued_after_lost_attempt_keeps_prior_outcome_unknown():
    task = _queued()
    ops.claim("w1", now=T0)
    assert ops.claim("w2", now=LATER) is None
    requeued = ops.get_task(1, task["id"])
    assert (requeued["data"]["state"], requeued["data"]["error_code"]) == ("queued", "lease_expired")
    data = ops.cancel_task(1, task["id"], f'"{requeued["revision"]}"', now=LATER)["data"]
    assert (data["state"], data["error_code"]) == ("cancelled", "cancelled_prior_attempt_outcome_unknown")


def test_model_task_expired_with_cancel_request_keeps_unknown_outcome():
    ops.register_handler("test.paid", lambda *a: {"result_ids": []})
    task = _queued("test.paid")
    claimed = ops.claim("w1", now=T0)
    ops.cancel_task(1, task["id"], f'"{claimed["revision"]}"', now=T0)
    ops.register_handler("test.paid", lambda *a: {"result_ids": []}, uses_model=True)
    ops.claim("w2", now=LATER)
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["error_code"]) == ("partial", "paid_call_outcome_unknown")


def test_lost_lease_before_handler_is_not_reported_as_success(calls):
    task = _queued()
    stale = ops.claim("w1", now=T0)
    assert ops.claim("w2", now=LATER) is None  # recovery requeues with backoff
    fresh = ops.claim("w2", now=LATER + timedelta(hours=1))
    assert fresh["data"]["attempt"] == 2
    assert ops.execute(stale, "w1") == "lease_lost" and calls == []
    assert ops.execute(fresh, "w2") == "succeeded"
    assert ops.get_task(1, task["id"])["data"]["result_ids"] == ["out1"]


def test_lost_lease_during_handler_discards_outcome():
    def slow(owner, ids, task):
        ops.claim("w2", now=LATER)
        ops.claim("w2", now=LATER + timedelta(hours=1))
        return {"result_ids": ["late"]}

    ops.register_handler("test.slow", slow)
    task = _queued("test.slow")
    assert ops.execute(ops.claim("w1", now=T0), "w1") == "lease_lost"
    data = ops.get_task(1, task["id"])["data"]
    assert (data["state"], data["attempt"], data["result_ids"]) == ("running", 2, [])
    assert ops._settle(task["id"], "w1", 1, "succeeded", None, ["dup"], None, LATER) is False


def test_worker_once_skips_cancelled_task(capsys, calls):
    task = _queued()
    ops.cancel_task(1, task["id"], '"1"', now=T0)
    assert workspace_worker.main(["once"]) == 0
    assert '"state": null' in capsys.readouterr().out and calls == []


# --- UI (static source assertion only; not browser evidence) -----------------------------

def test_settings_ui_offers_revision_checked_cancel_with_retained_error():
    source = UI.read_text(encoding="utf-8")
    assert "ws.post(`/tasks/${encodeURIComponent(task.id)}/cancel`, {}, task.revision)" in source
    assert 'const CANCELLABLE = new Set(["queued", "running", "awaiting_input"])' in source
    assert "task.data.cancel_requested !== true" in source
    assert '{error && <span className="ws-issues" role="alert">{error.message}</span>}' in source
    assert "<TaskCancel task={t} onChanged={() => void tasks.reload()} />" in source
    imports = [line for line in source.splitlines() if line.startswith("import ")]
    assert all('from "@/' in line or 'from "react"' in line for line in imports)
