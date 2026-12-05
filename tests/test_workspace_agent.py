"""UC-14 the job agent: machine steps only, owner checkpoints kept, every run logged. Offline."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from forge_resume import llm, workspace_agent as agent, workspace_ai, workspace_career as career
from forge_resume import workspace_fit as fit, workspace_home as home, workspace_store as store
from forge_resume import workspace_tailor as tailor
from test_workspace_career import FakeRenderer
from test_workspace_fit import MASTER, H, W, _fact, _user

JD = "Lead incident reviews across engineering teams.\nOwn roadmaps for platform programs."


@pytest.fixture
def client(monkeypatch):
    fake = FakeRenderer()
    monkeypatch.setattr(career, "_renderer", lambda: fake)
    app = FastAPI()
    for module in (career, tailor, fit, home, workspace_ai, agent):
        app.include_router(module.build_router(_user))
    return TestClient(app)


def _role(client):
    out = client.post(f"{W}/opportunities", headers=H(), json={"title": "TPM", "company": "Northwind", "jd": JD,
                                                              "lens": "technical-program-manager"})
    assert out.status_code == 201, out.text
    return out.json()


def _run(client, oid, **body):
    out = client.post(f"{W}/opportunities/{oid}/agent", headers=H(), json=body)
    assert out.status_code in (200, 201), out.text
    return out.json()


def _confirm(client, oid, reqs):
    role = client.get(f"{W}/opportunities/{oid}", headers=H()).json()
    out = client.post(f"{W}/opportunities/{oid}/confirm", headers=H(role["revision"]), json={"requirements": reqs})
    assert out.status_code == 200, out.text


def _accept(client, oid):
    role = client.get(f"{W}/opportunities/{oid}", headers=H()).json()
    out = client.post(f"{W}/opportunities/{oid}/fit/accept", headers=H(role["revision"]))
    assert out.status_code == 200, out.text
    return out.json()


def _owner_actions_untouched():
    assert store.list_records(1, career.RELEASE) == [] and store.list_records(1, career.APPLICATION) == []


def test_agent_with_ai_off_stops_at_each_owner_checkpoint(client, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("no model call with AI off")

    monkeypatch.setattr(llm, "call_json", refuse)
    _fact(client, "Led incident reviews across engineering teams for the platform")
    store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    oid = _role(client)["id"]

    first = _run(client, oid)
    assert first["data"]["gate"]["code"] == "paste_requirements" and first["data"]["ai"] is False
    assert first["data"]["steps"][0] == {**first["data"]["steps"][0], "name": "extract_requirements", "outcome": "skipped"}
    again = _run(client, oid)
    assert again["created"] is False and again["id"] == first["id"]

    _confirm(client, oid, [{"text": "Lead incident reviews", "kind": "must"}])
    second = _run(client, oid)
    assert second["data"]["gate"]["code"] == "confirm_fit"
    assert client.get(f"{W}/opportunities/{oid}", headers=H()).json()["data"]["matches"] == []   # never the agent's

    accepted = _accept(client, oid)
    assert accepted["data"]["matches"][0]["classification"] == "unknown"                          # offline: no claim
    third = _run(client, oid)
    assert third["data"]["gate"]["code"] == "review_lines"
    assert [s["name"] for s in third["data"]["steps"]] == ["create_draft", "tailor"]
    assert third["data"]["steps"][1]["outcome"] == "skipped"

    fourth = _run(client, oid, lines_reviewed=True)
    assert fourth["data"]["gate"]["code"] == "approve_pdf" and fourth["data"]["steps"][-1]["name"] == "render_pdf"
    _owner_actions_untouched()
    role = client.get(f"{W}/opportunities/{oid}", headers=H()).json()
    assert role["data"]["status"] == "confirmed"


def test_agent_with_ai_extracts_proposes_tailors_and_checks_lines(client, monkeypatch):
    fact = _fact(client, "Led incident reviews across engineering teams for the platform")
    store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    oid = _role(client)["id"]
    monkeypatch.setattr(agent, "_ai_on", lambda owner: True)
    calls = []

    def fake(system, user, schema, *, purpose=None):
        assert store._active.get() is None
        calls.append(purpose)
        if purpose == "requirements":
            return schema.model_validate({"requirements": [{"n": 1, "text": "Lead incident reviews", "kind": "must"}]})
        if purpose == "fit":
            return schema.model_validate({"items": [{"requirement_index": 0, "classification": "direct",
                                                     "fact_ids": [fact["id"]], "reason": "reviews", "gap_type": "none"}]})
        if purpose == "tailor":
            return schema.model_validate({"proposals": [
                {"section_id": "m-2", "text": "Program manager who ran incident reviews across engineering teams.",
                 "fact_ids": [fact["id"]], "requirement_indexes": [0]}]})
        raise AssertionError(purpose)

    monkeypatch.setattr(llm, "call_json", fake)
    first = _run(client, oid)
    assert first["data"]["gate"]["code"] == "confirm_jd" and calls == ["requirements"]
    proposed = client.get(f"{W}/opportunities/{oid}", headers=H()).json()["data"]["proposed_requirements"]
    assert [r["text"] for r in proposed] == ["Lead incident reviews"]
    _confirm(client, oid, [{"text": r["text"], "kind": r["kind"]} for r in proposed])
    assert _run(client, oid)["data"]["gate"]["code"] == "confirm_fit" and calls[-1] == "fit"
    _accept(client, oid)
    third = _run(client, oid)
    assert third["data"]["gate"]["code"] == "review_lines" and calls[-1] == "tailor"
    assert [s["name"] for s in third["data"]["steps"]] == ["create_draft", "tailor", "check_lines"]
    draft = store.list_records(1, career.RESUME)[0]
    alt = next(s for s in draft["data"]["sections"] if s["id"] == "m-2")["alternatives"][0]
    assert alt["critic"] == {"passed": True, "reasons": []}
    assert next(s for s in draft["data"]["sections"] if s["id"] == "m-2")["decision"] == "keep"   # nothing selected
    assert len(calls) == 3
    _owner_actions_untouched()


def test_line_check_flags_invented_numbers(client, monkeypatch):
    fact = _fact(client, "Led incident reviews across engineering teams for the platform")
    store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    oid = _role(client)["id"]
    _confirm(client, oid, [{"text": "Lead incident reviews", "kind": "must"}])
    fit.propose_matches(1, oid, "offline")
    _accept(client, oid)
    monkeypatch.setattr(agent, "_ai_on", lambda owner: True)
    monkeypatch.setattr(llm, "call_json", lambda system, user, schema, *, purpose=None: schema.model_validate({"proposals": [
        {"section_id": "m-2", "text": "Program manager who cut incidents by 73 percent across teams.",
         "fact_ids": [fact["id"]]}]}))
    _run(client, oid)
    draft = store.list_records(1, career.RESUME)[0]
    critic = next(s for s in draft["data"]["sections"] if s["id"] == "m-2")["alternatives"][0]["critic"]
    assert critic["passed"] is False and "73" in critic["reasons"][0]


def test_agent_runs_are_logged_and_stoppable(client):
    oid = _role(client)["id"]
    run = _run(client, oid)
    assert client.get(f"{W}/opportunities/{oid}/agent", headers=H()).json()["id"] == run["id"]
    stopped = client.post(f"{W}/agent-runs/{run['id']}/stop", headers=H()).json()
    assert stopped["data"]["state"] == "stopped" and stopped["data"]["gate"]["code"] == "stopped"
    fresh = _run(client, oid)
    assert fresh["created"] is True and fresh["id"] != run["id"]
    assert client.post(f"{W}/opportunities/{oid}/agent", headers={"X-Test-User": "2"}, json={}).status_code == 404


def test_accept_fit_needs_current_suggestions_and_if_match(client):
    oid = _role(client)["id"]
    _confirm(client, oid, [{"text": "Lead incident reviews", "kind": "must"}])
    role = client.get(f"{W}/opportunities/{oid}", headers=H()).json()
    assert client.post(f"{W}/opportunities/{oid}/fit/accept", headers=H(role["revision"])).status_code == 409
    fit.propose_matches(1, oid, "offline")
    assert client.post(f"{W}/opportunities/{oid}/fit/accept", headers=H()).status_code == 428
