"""UC-10 AI routing (oracle for docs/product/usecases/UC-10-ai-routing.md). Offline, fake provider."""
import math
from types import SimpleNamespace

import pytest

from forge_resume import llm, workspace_ai, workspace_store as store
from test_ai_consent import GRANT, Out, calls_today, client, grant, owner_ctx, sdk  # noqa: F401  (fixtures)



def test_every_purpose_has_exactly_one_area():
    names = [p for purposes in workspace_ai.AREAS.values() for p in purposes]
    assert len(names) == len(set(names))
    assert set(names) == set(workspace_ai.PURPOSES)


def test_route_resolution_is_per_field(client):
    grant(client, routes={"areas": {"resume": {"model": "claude-haiku-5-5"}}, "purposes": {"fit": {"max_tokens": 1024}}})
    fit = workspace_ai.resolve_route(1, "fit", fallback_model="claude-sonnet-5-5", fallback_max_tokens=4096)
    assert (fit["model"], fit["max_tokens"], fit["area"]) == ("claude-haiku-5-5", 1024, "resume")
    assert fit["resolved_from"]["model"] == "area" and fit["resolved_from"]["max_tokens"] == "purpose"
    tailor = workspace_ai.resolve_route(1, "tailor", fallback_model="claude-sonnet-5-5", fallback_max_tokens=4096)
    assert (tailor["model"], tailor["max_tokens"]) == ("claude-haiku-5-5", 4096)
    assert tailor["resolved_from"]["model"] == "area" and tailor["resolved_from"]["max_tokens"] == "settings"
    research = workspace_ai.resolve_route(1, "research", fallback_model="claude-sonnet-5-5", fallback_max_tokens=4096)
    assert research["resolved_from"]["model"] == "settings" and research["resolved_from"]["max_tokens"] == "settings"


def test_no_routes_means_todays_behaviour(client, owner_ctx, sdk):
    grant(client)
    llm.call_json("s", "u", Out, purpose="fit")
    assert sdk[0]["model"] == "claude-sonnet-5-5" and sdk[0]["max_tokens"] == llm.MAX_TOKENS == 4096
    [call] = calls_today()
    assert call["data"]["area"] == "resume" and call["data"]["max_tokens"] == 4096


def test_resolved_model_and_size_reach_the_sdk(client, owner_ctx, sdk):
    grant(client, routes={"default": {"model": "claude-opus-5-5"}, "purposes": {"fit": {"max_tokens": 512}}})
    llm.call_json("s", "u", Out, purpose="fit")
    assert sdk[0]["model"] == "claude-opus-5-5" and sdk[0]["max_tokens"] == 512
    [call] = calls_today()
    assert call["data"]["model"] == "claude-opus-5-5"
    assert call["data"]["reserved_tokens"] == math.ceil((len("s") + len("u")) / 4) + 512


def test_put_without_routes_keeps_stored_routes(client):
    routes = {"areas": {"resume": {"model": "claude-haiku-5-5"}}}
    made = grant(client, routes=routes)
    again = client.put("/api/workspace/ai", json=GRANT, headers={"If-Match": f'"{made["revision"]}"'})
    assert again.status_code == 200, again.text
    assert client.get("/api/workspace/ai").json()["routes"]["areas"] == routes["areas"]


def test_unknown_model_area_or_purpose_is_422(client):
    ok = client.put("/api/workspace/ai", json={**GRANT, "routes": {"areas": {"resume": {"max_tokens": 1024}}}})
    assert ok.status_code == 200, ok.text
    cases = [({"default": {"model": "gpt-x"}}, "model"), ({"areas": {"nope": {}}}, "areas"),
             ({"purposes": {"nope": {}}}, "purposes")]
    for routes, field in cases:
        out = client.put("/api/workspace/ai", json={**GRANT, "routes": routes})
        assert out.status_code == 422 and field in out.text, (routes, out.text)


def test_usage_today_shape_is_unchanged(client, owner_ctx, sdk):
    grant(client)
    llm.call_json("s", "u", Out, purpose="fit")
    assert workspace_ai.usage_today(1) == {"requests": 1, "tokens": 150}
    body = client.get("/api/workspace/ai").json()
    assert body["usage_today"] == {"requests": 1, "tokens": 150}
    assert body["usage_by_area"]["resume"] == {"requests": 1, "tokens": 150}
    assert body["usage_by_area"]["interview"] == {"requests": 0, "tokens": 0}


def test_truncated_reply_is_settled_and_reported(client, owner_ctx, monkeypatch):
    grant(client)

    def create(**kw):
        return SimpleNamespace(content=[SimpleNamespace(text='{"a": 1}')], stop_reason="max_tokens",
                               usage=SimpleNamespace(input_tokens=10, output_tokens=4096))

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    with pytest.raises(llm.ReplyTruncated) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert str(err.value) == "fit"
    [call] = calls_today()
    assert call["data"]["status"] == "succeeded"

    def truncated(*args, **kwargs):
        raise llm.ReplyTruncated("requirements")

    monkeypatch.setattr(llm, "call_json", truncated)
    out = client.post("/api/workspace/opportunities/extract-requirements", json={"jd": "We need X."})
    assert out.status_code == 502 and out.json()["detail"] == "model_reply_truncated"


# --- UC-10 R2: named connections, keys and a budget per usage --------------------------------------

import threading
import time

from forge_resume import auth, usersettings
from forge_resume.main import app, current_user

KEY = "sk-named-key-0123456789"
C = "/api/workspace/ai/connections"
ALL_CLASSES = list(workspace_ai.DATA_CLASSES)


def _conn(client, name="Work", provider="anthropic_api", models=("claude-haiku-5-5",), classes=None, enabled=True, key=KEY):
    made = client.post(C, json={"name": name, "provider": provider, "enabled": enabled,
                                "allowed_data_classes": classes or ALL_CLASSES, "models": list(models)})
    assert made.status_code == 201, made.text
    made = made.json()
    if key and provider == "anthropic_api":
        out = client.put(f"{C}/{made['id']}/key", json={"api_key": key}, headers={"If-Match": f'"{made["revision"]}"'})
        assert out.status_code == 200, out.text
        made = out.json()
    return made


def _routes(client, routes, **grant_fields):
    existing = client.get("/api/workspace/ai").json()["grant"]
    body = {**GRANT, **grant_fields, "routes": routes}
    headers = {"If-Match": f'"{existing["revision"]}"'} if existing else {}
    out = client.put("/api/workspace/ai", json=body, headers=headers)
    assert out.status_code == 200, out.text
    return out.json()


def _as_user(role):
    app.dependency_overrides[current_user] = lambda: auth.User(id=1, username="tester", role=role)


def test_default_connection_is_built_in_and_not_stored(client):
    for _ in range(3):
        listed = client.get(C).json()
    assert listed[0]["id"] == "default" and listed[0]["builtin"] is True
    assert store.list_records(1, workspace_ai.CONNECTION) == []
    assert client.put(f"{C}/default/key", json={"api_key": KEY}, headers={"If-Match": '"1"'}).status_code == 404
    assert usersettings.get_connection_key(1, "default") is None


def test_named_connection_key_is_write_only(client, owner_ctx, sdk):
    made = client.post(C, json={"name": "Work", "provider": "anthropic_api", "allowed_data_classes": ALL_CLASSES,
                                "models": ["claude-haiku-5-5"]}).json()
    out = client.put(f"{C}/{made['id']}/key", json={"api_key": KEY}, headers={"If-Match": f'"{made["revision"]}"'})
    assert out.status_code == 200 and KEY not in out.text and out.json()["data"]["has_key"] is True
    assert KEY not in client.get(C).text and KEY not in client.get("/api/workspace/ai").text
    _routes(client, {"areas": {"resume": {"connection_id": made["id"], "model": "claude-haiku-5-5"}}})
    llm.call_json("s", "u", Out, purpose="fit")
    assert KEY not in str(calls_today())
    secret = "S" * 500
    for body in ({"api_key": secret}, {"api_key": "sk-SHORT"[:5]}, {"api_key": KEY, "extra": KEY}, {"api_key": [KEY]}):
        bad = client.put(f"{C}/{made['id']}/key", json=body, headers={"If-Match": '"2"'})
        assert bad.status_code == 422 and secret not in bad.text and KEY not in bad.text and "sk-SH" not in bad.text


def test_route_to_named_connection_uses_its_key_and_model(client, owner_ctx, monkeypatch):
    conn = _conn(client)
    _routes(client, {"areas": {"resume": {"connection_id": conn["id"], "model": "claude-haiku-5-5"}}},
            purposes=["fit", "research"])
    seen = []

    def create(**kw):
        seen.append((llm._effective_api_key(), kw["model"]))
        return SimpleNamespace(content=[SimpleNamespace(text='{"a": 1}')], usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    llm.call_json("s", "u", Out, purpose="fit")
    llm.call_json("s", "u", Out, purpose="research")
    assert seen == [(KEY, "claude-haiku-5-5"), ("owner-key", "claude-sonnet-5-5")]
    fit_call = next(c for c in calls_today() if c["data"]["purpose"] == "fit")["data"]
    assert fit_call["connection_id"] == conn["id"] and fit_call["provider"] == "anthropic_api"
    assert llm._target.get() is None


def test_missing_or_disabled_connection_blocks_without_fallback(client, owner_ctx, sdk):
    conn = _conn(client, enabled=False)
    _routes(client, {"areas": {"resume": {"connection_id": conn["id"]}}, "default": {"model": "claude-haiku-5-5"}})
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_route_not_configured" and sdk == [] and calls_today() == []


def test_named_connection_without_key_blocks(client, owner_ctx, sdk):
    conn = _conn(client, key=None)
    _routes(client, {"areas": {"resume": {"connection_id": conn["id"], "model": "claude-haiku-5-5"}}})
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_egress_not_configured" and sdk == [] and calls_today() == []
    assert llm._target.get() is None


def test_connection_must_allow_the_data_classes(client, owner_ctx, sdk):
    conn = _conn(client, classes=["jd_public"])
    _routes(client, {"areas": {"resume": {"connection_id": conn["id"], "model": "claude-haiku-5-5"}}})
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_data_class_not_permitted" and sdk == []
    llm.call_json("s", "u", Out, purpose="requirements")
    assert len(sdk) == 1


def test_area_cap_blocks_only_that_area(client, owner_ctx, sdk):
    _routes(client, {"areas": {"resume": {"daily_request_cap": 1}}}, purposes=["fit", "research"], daily_request_cap=3)
    llm.call_json("s", "u", Out, purpose="fit")
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_route_budget"
    llm.call_json("s", "u", Out, purpose="research")
    llm.call_json("s", "u", Out, purpose="research")
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="research")
    assert err.value.code == "blocked_budget" and len(calls_today()) == 3


def test_area_token_cap_blocks(client, owner_ctx, sdk):
    _routes(client, {"areas": {"resume": {"daily_token_cap": 1000}}})
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_route_budget" and calls_today() == [] and llm._target.get() is None


def test_area_cap_is_atomic_under_concurrency(client, monkeypatch):
    _routes(client, {"areas": {"resume": {"daily_request_cap": 1}}}, daily_request_cap=5)

    def slow_create(**kw):
        time.sleep(0.3)
        return SimpleNamespace(content=[SimpleNamespace(text='{"a": 1}')], usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    monkeypatch.setattr(llm, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=slow_create)))
    real = workspace_ai.usage_by_area

    def slow(owner, day=None):
        used = real(owner, day)
        time.sleep(0.05)
        return used

    monkeypatch.setattr(workspace_ai, "usage_by_area", slow)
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
    assert sorted(results) == ["blocked_route_budget", "ok"] and len(calls_today()) == 1


def test_claude_cli_connection_needs_admin(client, owner_ctx, monkeypatch):
    try:
        _as_user("user")
        refused = client.post(C, json={"name": "CLI", "provider": "claude_cli", "allowed_data_classes": ALL_CLASSES,
                                       "models": ["claude-haiku-5-5"]})
        assert refused.status_code == 403
        api = _conn(client, name="API", key=None)
        switch = client.put(f"{C}/{api['id']}", json={"name": "API", "provider": "claude_cli",
                                                      "allowed_data_classes": ALL_CLASSES, "models": ["claude-haiku-5-5"]},
                            headers={"If-Match": f'"{api["revision"]}"'})
        assert switch.status_code == 403
    finally:
        _as_user("admin")
    cli = _conn(client, name="CLI", provider="claude_cli")
    _routes(client, {"areas": {"resume": {"connection_id": cli["id"], "model": "claude-haiku-5-5"}}})
    ran = []
    monkeypatch.setattr(llm.subprocess, "run", lambda *a, **k: ran.append(a) or SimpleNamespace(returncode=0, stdout='{"a": 1}'))
    monkeypatch.setattr(llm.shutil, "which", lambda name: "/usr/bin/claude")
    llm.set_role("user")
    with pytest.raises(llm.EgressBlocked) as err:
        llm.call_json("s", "u", Out, purpose="fit")
    assert err.value.code == "blocked_route_not_configured" and ran == []
    llm.set_role("admin")
    assert llm.call_json("s", "u", Out, purpose="fit").a == 1 and len(ran) == 1


def test_put_ai_rejects_resolved_model_not_offered(client):
    conn = _conn(client)
    out = client.put("/api/workspace/ai", json={**GRANT, "routes": {
        "areas": {"resume": {"connection_id": conn["id"]}}, "default": {"model": "claude-opus-5-5"}}})
    assert out.status_code == 422 and "not offered" in out.text
    foreign = client.put("/api/workspace/ai", json={**GRANT, "routes": {"areas": {"resume": {"connection_id": "nope"}}}})
    assert foreign.status_code == 422


def test_delete_refuses_while_a_route_names_it(client):
    conn = _conn(client)
    grant_rec = _routes(client, {"areas": {"resume": {"connection_id": conn["id"], "model": "claude-haiku-5-5"}}})
    current = client.get(C).json()[1]
    refused = client.delete(f"{C}/{conn['id']}", headers={"If-Match": f'"{current["revision"]}"'})
    assert refused.status_code == 409 and "areas.resume" in refused.text
    _routes(client, {})
    gone = client.delete(f"{C}/{conn['id']}", headers={"If-Match": f'"{current["revision"]}"'})
    assert gone.status_code == 204
    assert usersettings.get_connection_key(1, conn["id"]) is None
    assert [c["id"] for c in client.get(C).json()] == ["default"]
    assert client.put(f"{C}/{conn['id']}/key", json={"api_key": KEY}, headers={"If-Match": '"9"'}).status_code == 404
    assert grant_rec


def test_key_put_with_stale_revision_keeps_the_old_key(client):
    conn = _conn(client)
    stale = client.put(f"{C}/{conn['id']}/key", json={"api_key": "sk-another-key-999"}, headers={"If-Match": '"1"'})
    assert stale.status_code == 412
    assert usersettings.get_connection_key(1, conn["id"]) == KEY


def test_key_put_whose_record_update_fails_restores_the_previous_key(client, monkeypatch):
    new_key = "sk-newer-key-0123456789"
    real_mutate = store.mutate
    seen = []

    def conflict_once(owner, kind, record_id, expected, transform):
        if kind == workspace_ai.CONNECTION and not seen:
            seen.append(usersettings.get_connection_key(owner, record_id))
            raise store.DomainError(412, "revision conflict; current revision is 9")
        return real_mutate(owner, kind, record_id, expected, transform)

    for before in (None, KEY):
        conn = _conn(client, name=f"Work {before}", key=before)
        seen.clear()
        monkeypatch.setattr(store, "mutate", conflict_once)
        out = client.put(f"{C}/{conn['id']}/key", json={"api_key": new_key},
                         headers={"If-Match": f'"{conn["revision"]}"'})
        monkeypatch.setattr(store, "mutate", real_mutate)
        assert out.status_code == 412 and new_key not in out.text
        assert seen == [new_key]
        assert usersettings.get_connection_key(1, conn["id"]) == before
        assert workspace_ai.connection(1, conn["id"])["data"]["has_key"] is (before is not None)


def test_delete_key_failure_leaves_the_record_truthful(client, monkeypatch):
    from fastapi.testclient import TestClient
    conn = _conn(client)

    def broken_clear(owner, connection_id):
        raise OSError("disk I/O error")

    monkeypatch.setattr(usersettings, "clear_connection_key", broken_clear)
    out = TestClient(app, raise_server_exceptions=False).delete(
        f"{C}/{conn['id']}", headers={"If-Match": f'"{conn["revision"]}"'})
    assert out.status_code == 500 and KEY not in out.text
    record = workspace_ai.connection(1, conn["id"])
    assert record is not None and record["revision"] == conn["revision"] and record["data"]["has_key"] is True
    assert usersettings.get_connection_key(1, conn["id"]) == KEY


def test_delete_whose_record_update_fails_keeps_the_key(client, monkeypatch):
    conn = _conn(client)
    real_mutate = store.mutate
    seen = []

    def conflict_once(owner, kind, record_id, expected, transform):
        if kind == workspace_ai.CONNECTION and not seen:
            seen.append(usersettings.get_connection_key(owner, record_id))
            raise store.DomainError(412, "revision conflict; current revision is 9")
        return real_mutate(owner, kind, record_id, expected, transform)

    monkeypatch.setattr(store, "mutate", conflict_once)
    out = client.delete(f"{C}/{conn['id']}", headers={"If-Match": f'"{conn["revision"]}"'})
    assert out.status_code == 412 and seen == [None]
    assert usersettings.get_connection_key(1, conn["id"]) == KEY
    assert workspace_ai.connection(1, conn["id"])["data"]["has_key"] is True


def test_key_custody_counts_connection_keys(client):
    before = usersettings.key_status()["encrypted_api_keys"]
    _conn(client)
    assert usersettings.key_status()["encrypted_api_keys"] == before + 1


def test_bind_matches_current_user_behaviour(monkeypatch):
    monkeypatch.setattr(usersettings, "get_backend", lambda uid: "subscription")
    try:
        workspace_ai.bind(1, "user")
        assert llm._ctx.get()[0] == "api" and llm._owner() == 1
        workspace_ai.bind(1, "admin")
        assert llm._ctx.get()[0] == "subscription"
    finally:
        llm.clear_context()


def test_connection_test_route_never_raises(client, monkeypatch):
    out = client.post(f"{C}/default/test")
    assert out.status_code == 200 and out.json() == {"ok": False, "code": "blocked_egress_not_configured"}

    def boom(*a, **k):
        raise RuntimeError(f"provider said no for {KEY}")

    monkeypatch.setattr(llm, "call_json", boom)
    out = client.post(f"{C}/default/test")
    assert out.status_code == 200 and out.json() == {"ok": False, "code": "call_failed"} and KEY not in out.text


def test_connection_test_route_checks_the_area_cap(client, owner_ctx, sdk):
    conn = _conn(client)
    area = workspace_ai.area_of("requirements")
    _routes(client, {"areas": {area: {"daily_request_cap": 1}}})
    llm.call_json("s", "u", Out, purpose="requirements")
    assert len(sdk) == 1 and len(calls_today()) == 1
    out = client.post(f"{C}/{conn['id']}/test")
    assert out.status_code == 200 and out.json() == {"ok": False, "code": "blocked_route_budget"}
    assert len(sdk) == 1 and len(calls_today()) == 1


def test_route_problems_send_nothing(client, owner_ctx, sdk):
    conn = _conn(client, enabled=False)
    _routes(client, {"areas": {"resume": {"connection_id": conn["id"], "model": "claude-haiku-5-5"}}})
    problems = llm.route_problems()
    assert {"purpose": "fit", "code": "blocked_route_not_configured"} in problems
    assert sdk == [] and calls_today() == []


def test_reservation_time_with_many_stored_calls(client, owner_ctx, sdk):
    grant(client, daily_request_cap=1000, daily_token_cap=2_000_000)
    with store.transaction():
        for i in range(5000):
            store.create(1, workspace_ai.MODEL_CALL, {"purpose": "fit", "area": "resume", "day": "2020-01-01",
                                                       "reserved_tokens": 1, "tokens_in": 1, "tokens_out": 1})
    start = time.perf_counter()
    llm.call_json("s", "u", Out, purpose="fit")
    elapsed_ms = (time.perf_counter() - start) * 1000
    print(f"\nreservation with 5,000 stored calls: {elapsed_ms:.0f} ms")
    assert len(sdk) == 1
