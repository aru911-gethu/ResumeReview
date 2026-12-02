"""UC-10 AI routing (oracle for docs/product/usecases/UC-10-ai-routing.md). Offline, fake provider."""
import math
from types import SimpleNamespace

import pytest

from forge_resume import llm, workspace_ai, workspace_store as store
from test_ai_consent import GRANT, Out, calls_today, client, grant, owner_ctx, sdk  # noqa: F401  (fixtures)

R1_PENDING = pytest.mark.xfail(strict=True, reason="UC-10 R1 not built yet")


@R1_PENDING
def test_every_purpose_has_exactly_one_area():
    names = [p for purposes in workspace_ai.AREAS.values() for p in purposes]
    assert len(names) == len(set(names))
    assert set(names) == set(workspace_ai.PURPOSES)


@R1_PENDING
def test_route_resolution_is_per_field(client):
    grant(client, routes={"areas": {"resume": {"model": "claude-haiku-5-5"}}, "purposes": {"fit": {"max_tokens": 1024}}})
    fit = workspace_ai.resolve_route(1, "fit", fallback_model="claude-sonnet-5-5", fallback_max_tokens=4096)
    assert (fit["model"], fit["max_tokens"], fit["area"]) == ("claude-haiku-5-5", 1024, "resume")
    assert fit["resolved_from"] == {"model": "area", "max_tokens": "purpose"}
    tailor = workspace_ai.resolve_route(1, "tailor", fallback_model="claude-sonnet-5-5", fallback_max_tokens=4096)
    assert (tailor["model"], tailor["max_tokens"]) == ("claude-haiku-5-5", 4096)
    assert tailor["resolved_from"] == {"model": "area", "max_tokens": "settings"}
    research = workspace_ai.resolve_route(1, "research", fallback_model="claude-sonnet-5-5", fallback_max_tokens=4096)
    assert research["resolved_from"] == {"model": "settings", "max_tokens": "settings"}


@R1_PENDING
def test_no_routes_means_todays_behaviour(client, owner_ctx, sdk):
    grant(client)
    llm.call_json("s", "u", Out, purpose="fit")
    assert sdk[0]["model"] == "claude-sonnet-5-5" and sdk[0]["max_tokens"] == llm.MAX_TOKENS == 4096
    [call] = calls_today()
    assert call["data"]["area"] == "resume" and call["data"]["max_tokens"] == 4096


@R1_PENDING
def test_resolved_model_and_size_reach_the_sdk(client, owner_ctx, sdk):
    grant(client, routes={"default": {"model": "claude-opus-5-5"}, "purposes": {"fit": {"max_tokens": 512}}})
    llm.call_json("s", "u", Out, purpose="fit")
    assert sdk[0]["model"] == "claude-opus-5-5" and sdk[0]["max_tokens"] == 512
    [call] = calls_today()
    assert call["data"]["model"] == "claude-opus-5-5"
    assert call["data"]["reserved_tokens"] == math.ceil((len("s") + len("u")) / 4) + 512


@R1_PENDING
def test_put_without_routes_keeps_stored_routes(client):
    routes = {"areas": {"resume": {"model": "claude-haiku-5-5"}}}
    grant(client, routes=routes)
    grant(client)
    assert client.get("/api/workspace/ai").json()["routes"]["areas"] == routes["areas"]


@R1_PENDING
def test_unknown_model_area_or_purpose_is_422(client):
    ok = client.put("/api/workspace/ai", json={**GRANT, "routes": {"areas": {"resume": {"max_tokens": 1024}}}})
    assert ok.status_code == 200, ok.text
    cases = [({"default": {"model": "gpt-x"}}, "model"), ({"areas": {"nope": {}}}, "areas"),
             ({"purposes": {"nope": {}}}, "purposes")]
    for routes, field in cases:
        out = client.put("/api/workspace/ai", json={**GRANT, "routes": routes})
        assert out.status_code == 422 and field in out.text, (routes, out.text)


@R1_PENDING
def test_usage_today_shape_is_unchanged(client, owner_ctx, sdk):
    grant(client)
    llm.call_json("s", "u", Out, purpose="fit")
    assert workspace_ai.usage_today(1) == {"requests": 1, "tokens": 150}
    body = client.get("/api/workspace/ai").json()
    assert body["usage_today"] == {"requests": 1, "tokens": 150}
    assert body["usage_by_area"]["resume"] == {"requests": 1, "tokens": 150}
    assert body["usage_by_area"]["interview"] == {"requests": 0, "tokens": 0}


@R1_PENDING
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
