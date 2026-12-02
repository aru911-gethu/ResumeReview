"""UC-05 acceptance: AI consent, data classes and daily budget, checked at send time. Offline, fake provider.

Oracle for docs/product/usecases/UC-05-ai-consent-and-budget.md.
"""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from forge_resume import llm, workspace_ai, workspace_store as store
from forge_resume.config import settings
from forge_resume.main import app


class Out(BaseModel):
    a: int


GRANT = {"enabled": True, "purposes": ["fit", "requirements"], "data_classes": ["jd_public", "career_private"],
         "daily_request_cap": 5, "daily_token_cap": 100_000}


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def owner_ctx():
    llm.set_context("api", "owner-key", "claude-sonnet-5-5", owner=1)
    yield
    llm.clear_context()


@pytest.fixture
def sdk(monkeypatch):
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(text='{"a": 1}')],
                               usage=SimpleNamespace(input_tokens=120, output_tokens=30))

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    return calls


def grant(client, **overrides):
    r = client.put("/api/workspace/ai", json={**GRANT, **overrides})
    assert r.status_code == 200, r.text
    return r.json()


def calls_today():
    return store.list_records(1, "model_call")


def test_no_grant_blocks_before_any_send(owner_ctx, sdk):
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "private data", Out, purpose="fit")
    assert err.value.code == "blocked_egress_not_configured" and str(err.value) == "blocked_egress_not_configured"
    assert isinstance(err.value, RuntimeError)
    assert sdk == [] and calls_today() == []


def test_granted_call_runs_and_is_logged_without_text(client, owner_ctx, sdk):
    grant(client)
    assert llm.call_json("s", "private data", Out, purpose="fit").a == 1
    assert len(sdk) == 1 and sdk[0]["model"] == "claude-sonnet-5-5"
    [call] = calls_today()
    data = call["data"]
    assert data["status"] == "succeeded" and data["purpose"] == "fit"
    assert data["tokens_in"] == 120 and data["tokens_out"] == 30 and data["usage_estimated"] is False
    assert sorted(data["data_classes"]) == ["career_private", "jd_public"]
    assert "private data" not in json.dumps(data) and "owner-key" not in json.dumps(data)


def test_purpose_and_data_class_must_be_granted(client, owner_ctx, sdk):
    grant(client)
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="tailor")
    assert err.value.code == "blocked_data_class_not_permitted"
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out)  # no purpose
    assert err.value.code == "blocked_data_class_not_permitted"
    current = client.get("/api/workspace/ai").json()["grant"]
    r = client.put("/api/workspace/ai", json={**GRANT, "data_classes": ["jd_public"]},
                   headers={"If-Match": f'"{current["revision"]}"'})
    assert r.status_code == 200
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_data_class_not_permitted"
    assert llm.call_json("s", "u", Out, purpose="requirements").a == 1
    assert len(sdk) == 1


def test_revoke_takes_effect_on_next_send(client, owner_ctx, sdk):
    created = grant(client)
    llm.call_json("s", "u", Out, purpose="fit")
    r = client.post("/api/workspace/ai/revoke", headers={"If-Match": f'"{created["revision"]}"'})
    assert r.status_code == 200 and r.json()["data"]["enabled"] is False and r.json()["data"]["revoked_at"]
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_egress_revoked"
    assert len(sdk) == 1


def test_daily_request_and_token_caps(client, owner_ctx, sdk):
    grant(client, daily_request_cap=1)
    llm.call_json("s", "u", Out, purpose="fit")
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_budget"
    assert len(sdk) == 1


def test_token_cap_below_estimate_blocks_first_call(client, owner_ctx, sdk):
    grant(client, daily_token_cap=1000)  # estimate includes MAX_TOKENS (4096)
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_budget" and sdk == [] and calls_today() == []


def test_failure_after_dispatch_is_uncertain_and_counts(client, owner_ctx, monkeypatch):
    grant(client)

    def boom(**kw):
        raise TimeoutError("lost response")

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=boom)))
    with pytest.raises(TimeoutError):
        llm.call_json("s", "u", Out, purpose="fit")
    [call] = calls_today()
    assert call["data"]["status"] == "uncertain" and call["data"]["reserved_tokens"] > 0
    usage = client.get("/api/workspace/ai").json()["usage_today"]
    assert usage == {"requests": 1, "tokens": call["data"]["reserved_tokens"]}


def test_owner_context_never_falls_back_to_server_key(client, monkeypatch, sdk):
    grant(client)
    monkeypatch.setattr(settings, "anthropic_api_key", "server-key")
    llm.set_context("api", None, None, owner=1)
    try:
        with pytest.raises(llm.EgressBlocked) as err:
            llm.call_json("s", "u", Out, purpose="fit")
        assert err.value.code == "blocked_egress_not_configured" and sdk == []
    finally:
        llm.clear_context()


def test_subscription_usage_is_estimated(client, monkeypatch):
    grant(client)
    monkeypatch.setattr(llm.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(llm.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout='{"a": 2}'))
    llm.set_context("subscription", None, "claude-sonnet-5-5", owner=1)
    try:
        assert llm.call_json("s", "u", Out, purpose="fit").a == 2
    finally:
        llm.clear_context()
    [call] = calls_today()
    assert call["data"]["status"] == "succeeded" and call["data"]["usage_estimated"] is True


def test_grant_api_validation_and_preconditions(client):
    body = client.get("/api/workspace/ai").json()
    assert body["grant"] is None and body["usage_today"] == {"requests": 0, "tokens": 0}
    assert body["purposes"]["fit"] == sorted(["jd_public", "career_private"]) or set(body["purposes"]["fit"]) == {"jd_public", "career_private"}
    assert "career_private" in body["data_classes"]
    assert client.put("/api/workspace/ai", json={**GRANT, "purposes": ["mind_reading"]}).status_code == 422
    assert client.put("/api/workspace/ai", json={**GRANT, "data_classes": ["everything"]}).status_code == 422
    assert client.put("/api/workspace/ai", json={**GRANT, "daily_request_cap": 0}).status_code == 422
    assert client.put("/api/workspace/ai", json={**GRANT, "extra": 1}).status_code == 422
    created = grant(client)
    assert client.put("/api/workspace/ai", json=GRANT).status_code == 428
    assert client.put("/api/workspace/ai", json=GRANT, headers={"If-Match": '"999"'}).status_code == 412
    assert created["data"]["enabled"] is True and created["data"]["granted_at"]


def test_http_errors_are_403_with_code_not_500(client):
    r = client.post("/api/jobs", json={"title": "T", "company": "C", "jd": "Must lead rollouts."})
    assert r.status_code == 403
    assert r.json()["detail"] == "blocked_egress_not_configured" and r.json()["message"]


def test_summary_reports_ai_state(client, monkeypatch):
    assert client.get("/api/workspace/summary").json()["ai"] == "blocked_egress_not_configured"
    from forge_resume import usersettings
    monkeypatch.setattr(usersettings, "get_api_key", lambda uid: "owner-key")
    grant(client)
    assert client.get("/api/workspace/summary").json()["ai"] == "enabled"


@pytest.mark.parametrize("module, func, args, purpose", [
    ("ingest", "extract_requirements", ("We need X.",), "requirements"),
    ("research", "company_research", ("Acme",), "research"),
])
def test_call_sites_pass_their_purpose(monkeypatch, module, func, args, purpose):
    import importlib
    seen = {}

    def fake(system, user, schema_model, *, purpose=None):
        seen["purpose"] = purpose
        raise llm.EgressBlocked("blocked_egress_not_configured")

    monkeypatch.setattr(llm, "call_json", fake)
    mod = importlib.import_module(f"forge_resume.{module}")
    with pytest.raises(llm.EgressBlocked):
        getattr(mod, func)(*args)
    assert seen["purpose"] == purpose


def test_catalogue():
    assert set(workspace_ai.PURPOSES) == {"requirements", "fit", "tailor", "refine", "suggest", "profile_import",
                                          "work_import", "research", "interview", "interview_feedback", "rank", "diagnose",
                                          "question_gen", "teach", "tutor", "grade", "query"}
    assert set(workspace_ai.PURPOSES["profile_import"]) == {"career_private"}
    assert "career_private" in workspace_ai.DATA_CLASSES


def test_last_call_id_is_set_after_a_granted_call(client, owner_ctx, sdk):
    grant(client)
    assert llm.ask("s", "u", Out, purpose="fit").a == 1
    [call] = calls_today()
    assert llm.last_call_id() == call["id"]


def test_budget_reservation_is_atomic_under_concurrency(client, sdk, monkeypatch):
    """UC-09 S1.5: two calls at once cannot both pass a daily cap of one."""
    import threading
    import time

    grant(client, daily_request_cap=1)
    real_usage = workspace_ai.usage_today

    def slow_usage(owner, day=None):
        used = real_usage(owner, day)
        time.sleep(0.05)                                   # widen the read-then-write window
        return used

    monkeypatch.setattr(workspace_ai, "usage_today", slow_usage)
    barrier = threading.Barrier(2)
    results: list[str] = []

    def worker():
        llm.set_context("api", "owner-key", "claude-sonnet-5-5", owner=1)   # context vars are per thread
        barrier.wait()
        try:
            llm.call_json("s", "u", Out, purpose="fit")
            results.append("ok")
        except llm.EgressBlocked as error:
            results.append(error.code)
        finally:
            llm.clear_context()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(results) == ["blocked_budget", "ok"]
    assert len(calls_today()) == 1 and len(sdk) == 1


def test_blocked_reservation_writes_nothing_and_token_cap_is_atomic_too(client, owner_ctx, sdk):
    grant(client, daily_token_cap=1000)                   # below one call's estimate
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_budget" and calls_today() == [] and sdk == []
    assert store._active.get() is None                    # the reservation transaction is closed


def test_no_transaction_is_open_while_the_model_is_called(client, owner_ctx, monkeypatch):
    grant(client)
    seen = []

    def create(**kw):
        seen.append(store._active.get())
        return SimpleNamespace(content=[SimpleNamespace(text='{"a": 1}')],
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    llm.call_json("s", "u", Out, purpose="fit")
    assert seen == [None]
    [call] = calls_today()
    assert call["data"]["status"] == "succeeded"


def test_token_budget_reservation_is_atomic_under_concurrency(client, monkeypatch):
    import math
    import threading
    import time

    def slow_create(**kw):
        # Still in flight while the other thread reserves, so its reserved estimate must count. (Once settled,
        # real usage replaces the estimate; that is correct and not what this test is about.)
        time.sleep(0.3)
        return SimpleNamespace(content=[SimpleNamespace(text='{"a": 1}')],
                               usage=SimpleNamespace(input_tokens=120, output_tokens=30))

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=slow_create)))
    one = math.ceil((len("s") + len("u")) / 4) + llm.MAX_TOKENS
    grant(client, daily_request_cap=5, daily_token_cap=max(1000, int(one * 1.5)))
    real_usage = workspace_ai.usage_today

    def slow_usage(owner, day=None):
        used = real_usage(owner, day)
        time.sleep(0.05)
        return used

    monkeypatch.setattr(workspace_ai, "usage_today", slow_usage)
    barrier = threading.Barrier(2)
    results: list[str] = []

    def worker():
        llm.set_context("api", "owner-key", "claude-sonnet-5-5", owner=1)
        barrier.wait()
        try:
            llm.call_json("s", "u", Out, purpose="fit")
            results.append("ok")
        except llm.EgressBlocked as error:
            results.append(error.code)
        finally:
            llm.clear_context()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(results) == ["blocked_budget", "ok"] and len(calls_today()) == 1


def test_call_json_inside_an_open_transaction_is_refused(client, owner_ctx, sdk):
    grant(client)
    with pytest.raises(RuntimeError, match="transaction"):
        with store.transaction():
            llm.call_json("s", "u", Out, purpose="fit")
    assert sdk == [] and calls_today() == []


def test_ask_inside_an_open_transaction_is_refused(client, owner_ctx, sdk):
    grant(client)
    with pytest.raises(RuntimeError, match="open store transaction"):
        with store.transaction():
            llm.ask("s", "u", Out, purpose="fit")
    assert sdk == [] and calls_today() == [] and llm.last_call_id() is None
    assert llm.ask("s", "u", Out, purpose="fit").a == 1     # the same call outside a transaction is sent
    assert len(sdk) == 1 and len(calls_today()) == 1
