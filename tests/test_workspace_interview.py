"""UC-12 S3.2: the interview pack, built from the PDF that was sent and the confirmation it was built for.

Template producer only: no model call, no talking point without a fact, no hiring score.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from forge_resume import llm, workspace_ai, workspace_career as career, workspace_fit as fit
from forge_resume import workspace_home as home, workspace_interview as interview
from forge_resume import workspace_store as store, workspace_tailor as tailor
from forge_resume.config import settings
from test_ai_consent import owner_ctx, sdk  # noqa: F401
from test_workspace_career import FakeRenderer
from test_workspace_fit import MASTER, H, W, _fact, _match, _patch_line, _release, _role, _user

LINE = "Program manager who runs incident reviews across 4 engineering teams."
FACT_TEXT = "Led incident reviews across 4 engineering teams for the platform. Cut repeat incidents by a third."
NEAR_TEXT = "Wrote weekly program notes for directors"
REQUIREMENTS = [{"text": "Run incident reviews", "kind": "must"},
                {"text": "Write director updates", "kind": "nice"},
                {"text": "Ten years of robotics", "kind": "must"},
                {"text": "Plan platform releases", "kind": "must"}]


@pytest.fixture
def client(monkeypatch):
    fake = FakeRenderer()
    monkeypatch.setattr(career, "_renderer", lambda: fake)
    app = FastAPI()
    for module in (career, tailor, fit, home, workspace_ai, interview):
        app.include_router(module.build_router(_user))
    return TestClient(app)


def _ok(response, *codes):
    assert response.status_code in (codes or (200, 201)), response.text
    return response.json()


def _sent(client, stage="shortlisted", last_match=None):
    """A released PDF sent with an application the owner confirmed, then moved to `stage`."""
    fact = _fact(client, FACT_TEXT)
    near = _fact(client, NEAR_TEXT)
    opp = _role(client, REQUIREMENTS)
    matches = [_match(0, "direct", [fact["id"]]), _match(1, "adjacent", [near["id"]], "wording"),
               _match(2, "none", [], "real-experience"), last_match or _match(3, "unknown", [], "unknown")]
    opp = _ok(client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(opp["revision"]),
                          json={"matches": matches}))
    master = store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    draft = _ok(client.post(f"{W}/resumes/from-master", headers=H(),
                            json={"opportunity_id": opp["id"], "master_id": master["id"]}))
    draft = _patch_line(client, draft, LINE, [fact["id"]])
    rel = _release(client, draft)
    app_rec = _ok(client.post(f"{W}/applications", headers=H(), json={
        "opportunity_id": opp["id"], "resume_id": draft["id"], "release_id": rel["id"], "stage": "applied",
        "confirm_applied": True}))
    if stage != "applied":
        app_rec = _ok(client.patch(f"{W}/applications/{app_rec['id']}", headers=H(app_rec["revision"]),
                                   json={"stage": stage}))
    return {"fact": fact, "near": near, "opp": opp, "draft": draft, "release": rel, "app": app_rec}


def _url(job):
    return f"{W}/applications/{job['app']['id']}/interview-pack"


def _decide(client, fact_id, decision):
    current = _ok(client.get(f"{W}/evidence/{fact_id}", headers=H()))
    return _ok(client.post(f"{W}/evidence/{fact_id}/decision", headers=H(current["revision"]),
                           json={"decision": decision}))


def _group(pack, group):
    return [q for q in pack["data"]["questions"] if q["group"] == group]


def _cited(pack):
    ids = set()
    for q in pack["data"]["questions"]:
        ids.update(q["basis"]["fact_ids"])
        for point in q["talking_points"]:
            ids.update(point["fact_ids"])
    return ids


def test_pack_binds_to_the_sent_release_not_the_draft(client):
    job = _sent(client)
    later = _patch_line(client, job["draft"], "Program manager who leads incident reviews for 4 platform teams.",
                        [job["fact"]["id"]])
    newer = _release(client, later)                             # a newer PDF exists; it was not sent
    pack = _ok(client.post(_url(job), headers=H(), json={"producer": "template"}), 201)
    data = pack["data"]
    assert pack["created"] is True and pack["stale_reasons"] == []
    assert data["application_id"] == job["app"]["id"] and data["release_id"] == job["release"]["id"] != newer["id"]
    assert data["pdf_sha256"] == job["release"]["data"]["pdf_sha256"]
    assert data["opportunity"] == {"id": job["opp"]["id"],
                                   "confirmation_id": job["opp"]["data"]["confirmation"]["confirmation_id"]}
    [line] = _group(pack, "resume_line")
    assert line["text"] == ("Walk me through this line: Program manager who runs incident reviews across "
                            "4 engineering teams. What did you do, and how was 4 measured?")
    assert line["basis"] == {"requirement_index": None, "section_id": "m-2", "fact_ids": [job["fact"]["id"]]}
    assert [p["fact_ids"] for p in line["talking_points"]] == [[job["fact"]["id"]]]
    assert "Led incident reviews across 4 engineering teams for the platform." in line["talking_points"][0]["text"]
    assert "Cut repeat incidents" not in str(data)               # the first sentence only
    assert "platform teams" not in str(data)                     # the later draft line is not in the pack


def test_pack_needs_shortlisted_or_interviewing(client):
    job = _sent(client, stage="applied")
    refused = client.post(_url(job), headers=H(), json={})
    assert refused.status_code == 409 and "shortlisted" in refused.text
    assert store.list_records(1, interview.PACK) == []
    assert client.get(_url(job), headers=H()).status_code == 404
    app_rec = _ok(client.patch(f"{W}/applications/{job['app']['id']}", headers=H(job["app"]["revision"]),
                               json={"stage": "interviewing"}))
    assert _ok(client.post(_url(job), headers=H(), json={}), 201)["data"]["producer"] == "template"
    app_rec = _ok(client.patch(f"{W}/applications/{app_rec['id']}", headers=H(app_rec["revision"]),
                               json={"stage": "rejected"}))
    assert client.post(_url(job), headers=H(), json={"force": True}).status_code == 409
    assert app_rec["data"]["stage"] == "rejected" and len(store.list_records(1, interview.PACK)) == 1


def test_pack_is_reused_until_inputs_change(client):
    job = _sent(client)
    first = client.post(_url(job), headers=H(), json={"producer": "template"})
    again = client.post(_url(job), headers=H())                  # no body: the same defaults
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["created"] is False and again.json()["id"] == first.json()["id"]
    assert again.json()["revision"] == first.json()["revision"]
    _decide(client, job["near"]["id"], "revoke")                 # a fact the pack cites changed
    changed = client.post(_url(job), headers=H(), json={})
    assert changed.status_code == 201 and changed.json()["id"] != first.json()["id"]
    assert changed.json()["data"]["input_sha256"] != first.json()["data"]["input_sha256"]
    forced = client.post(_url(job), headers=H(), json={"force": True})
    assert forced.status_code == 201 and forced.json()["id"] != changed.json()["id"]
    assert forced.json()["data"]["input_sha256"] == changed.json()["data"]["input_sha256"]
    assert client.post(_url(job), headers=H(), json={"producer": "other"}).status_code == 422
    assert client.post(_url(job), headers=H(), json={"stage": "offer"}).status_code == 422
    assert len(store.list_records(1, interview.PACK)) == 3


def test_new_pack_supersedes_the_old_one(client):
    job = _sent(client)
    old = _ok(client.post(_url(job), headers=H(), json={}), 201)
    new = _ok(client.post(_url(job), headers=H(), json={"force": True}), 201)
    stored = _ok(client.get(f"{W}/interview-packs/{old['id']}", headers=H()))
    assert stored["data"]["state"] == "superseded" and stored["data"]["superseded_by"] == new["id"]
    assert stored["data"]["questions"] == old["data"]["questions"]          # history keeps what it said
    assert _ok(client.get(_url(job), headers=H()))["id"] == new["id"]
    states = sorted(p["data"]["state"] for p in store.list_records(1, interview.PACK))
    assert states == ["current", "superseded"]
    other = _sent(client)                                        # another application's pack is its own
    _ok(client.post(_url(other), headers=H(), json={}), 201)
    assert _ok(client.get(_url(job), headers=H()))["data"]["state"] == "current"


def test_template_pack_makes_no_model_call(client, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("no model call for a template pack")

    monkeypatch.setattr(llm, "call_json", refuse)
    job = _sent(client)
    made = _ok(client.post(_url(job), headers=H(), json={"producer": "model"}), 201)
    data = made["data"]
    assert data["producer"] == "template" and data["fallback_reason"]
    assert data["model_call_id"] is None and data["fact_ids_sent"] == [] and data["company_notes"] is None
    again = client.post(_url(job), headers=H(), json={"producer": "template"})
    assert again.status_code == 200 and again.json()["id"] == made["id"]
    behavioural = _group(made, "behavioural")
    assert len(behavioural) == len(interview.BEHAVIOURAL) == 5
    assert all(q["basis"] == {"requirement_index": None, "section_id": None, "fact_ids": []} for q in behavioural)
    assert data["questions_to_ask"] == list(interview.QUESTIONS_TO_ASK) and len(data["questions_to_ask"]) == 5
    assert _group(made, "company") == []
    assert {q["group"] for q in data["questions"]} == set(interview.GROUPS) - {"company"}
    assert [q["id"] for q in data["questions"]] == [f"q{i}" for i in range(1, len(data["questions"]) + 1)]
    assert store.list_records(1, "model_call") == []
    text = str(made).lower()
    assert "probability" not in text and "score" not in text and "%" not in text


def test_no_grant_means_template_pack_and_blocked_feedback(client, owner_ctx, sdk):  # noqa: F811
    from forge_resume.main import _egress_blocked

    client.app.add_exception_handler(llm.EgressBlocked, _egress_blocked)
    job = _sent(client)
    made = _ok(client.post(_url(job), headers=H(), json={"producer": "model"}), 201)
    data = made["data"]
    assert data["producer"] == "template" and data["fallback_reason"] == "blocked_egress_not_configured"
    assert data["model_call_id"] is None and data["fact_ids_sent"] == []
    assert {q["group"] for q in data["questions"]} == set(interview.GROUPS) - {"company"}
    attempt = _ok(client.post(f"{W}/interview-packs/{made['id']}/attempts", headers=H(), json={
        "question_id": data["questions"][0]["id"], "answer": "I ran reviews for 4 teams.", "duration_seconds": 60,
        "revealed": False}), 201)
    blocked = client.post(f"{W}/interview-attempts/{attempt['id']}/feedback", headers=H())
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["detail"] == "blocked_egress_not_configured" and blocked.json()["message"]
    stored = store.get(1, interview.ATTEMPT, attempt["id"])
    assert (stored["revision"], stored["data"]) == (attempt["revision"], attempt["data"])
    assert stored["data"]["ai_feedback"] is None
    assert store.list_records(1, "model_call") == [] and sdk == []


def test_gap_question_has_no_invented_talking_point(client):
    job = _sent(client)
    pack = _ok(client.post(_url(job), headers=H(), json={}), 201)
    role = _group(pack, "role")
    assert [q["basis"]["requirement_index"] for q in role] == [0, 2, 3, 1]    # must first, then nice
    assert role[0]["text"] == "Tell me about a time you run incident reviews."
    assert [p["fact_ids"] for p in role[0]["talking_points"]] == [[job["fact"]["id"]]]
    for uncovered in role[1:3]:                                  # matched none, and not assessed
        assert uncovered["talking_points"] == [] and uncovered["basis"]["fact_ids"] == []
    assert [p["fact_ids"] for p in role[3]["talking_points"]] == [[job["near"]["id"]]]
    gaps = _group(pack, "gap")
    assert [q["basis"]["requirement_index"] for q in gaps] == [1, 2]
    assert gaps[1]["text"] == "This role asks for ten years of robotics. How would you approach it?"
    for q in gaps:
        assert q["talking_points"] == [] and q["note"] == "No fact of yours covers this."
    for q in pack["data"]["questions"]:
        for point in q["talking_points"]:
            assert point["fact_ids"] and point["text"]


def test_pack_never_uses_rejected_or_revoked_facts(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_unconfirmed_facts_in_fit", True)
    staged = _fact(client, "Planned quarterly platform releases with the release managers", decision=None)
    job = _sent(client, last_match=_match(3, "partial", [staged["id"]], "wording"))
    before = _ok(client.post(_url(job), headers=H(), json={}), 201)
    assert {job["fact"]["id"], job["near"]["id"], staged["id"]} <= _cited(before)       # the control
    assert "Planned quarterly platform releases" in str(before["data"]["questions"])
    _decide(client, staged["id"], "reject")
    _decide(client, job["near"]["id"], "revoke")
    _decide(client, job["fact"]["id"], "revoke")
    after = _ok(client.post(_url(job), headers=H(), json={}), 201)
    assert _cited(after) == set()
    questions = str(after["data"]["questions"])
    for text in ("Led incident reviews", NEAR_TEXT, "Planned quarterly platform releases"):
        assert text not in questions
    [line] = _group(after, "resume_line")                        # the sent line is still asked about
    assert "4 engineering teams" in line["text"] and line["talking_points"] == []


def test_pack_reports_stale_when_a_cited_fact_changes(client):
    job = _sent(client)
    pack = _ok(client.post(_url(job), headers=H(), json={}), 201)
    assert _ok(client.get(_url(job), headers=H()))["stale_reasons"] == []
    _decide(client, job["near"]["id"], "revoke")                 # cited by a match, not by the PDF
    reasons = _ok(client.get(f"{W}/interview-packs/{pack['id']}", headers=H()))["stale_reasons"]
    assert reasons == ["a cited fact changed"]
    _decide(client, job["fact"]["id"], "dispute")                # cited by the PDF too
    reasons = _ok(client.get(_url(job), headers=H()))["stale_reasons"]
    assert "a cited fact changed" in reasons and f"{job['fact']['id']}: evidence now disputed" in reasons
    assert store.get(1, interview.PACK, pack["id"])["revision"] == pack["revision"]    # reading changes nothing


def test_pack_uses_the_confirmation_that_was_sent(client):
    job = _sent(client)
    current = _ok(client.get(f"{W}/opportunities/{job['opp']['id']}", headers=H()))
    _ok(client.post(f"{W}/opportunities/{job['opp']['id']}/confirm", headers=H(current["revision"]),
                    json={"requirements": [{"text": "Own the robotics roadmap", "kind": "must"}]}))
    pack = _ok(client.post(_url(job), headers=H(), json={}), 201)
    sent = job["opp"]["data"]["confirmation"]["confirmation_id"]
    assert pack["data"]["opportunity"]["confirmation_id"] == sent
    assert "the JD was confirmed again after this PDF" in pack["stale_reasons"]
    role = _group(pack, "role")
    assert role[0]["text"] == "Tell me about a time you run incident reviews."
    assert [p["fact_ids"] for p in role[0]["talking_points"]] == [[job["fact"]["id"]]]   # from match_history
    assert "robotics roadmap" not in str(pack["data"])


def test_pack_routes_are_owner_scoped(client):
    job = _sent(client)
    pack = _ok(client.post(_url(job), headers=H(), json={}), 201)
    other = {"X-Test-User": "2"}
    assert client.post(_url(job), headers=other, json={}).status_code == 404
    assert client.get(_url(job), headers=other).status_code == 404
    assert client.get(f"{W}/interview-packs/{pack['id']}", headers=other).status_code == 404
    assert client.get(f"{W}/interview-packs/nope", headers=H()).status_code == 404


def test_next_step_prepares_the_interview(client):
    job = _sent(client, stage="applied")
    space = f"{W}/opportunities/{job['opp']['id']}/workspace"
    assert _ok(client.get(space, headers=H()))["next_step"]["code"] == "none"
    _ok(client.patch(f"{W}/applications/{job['app']['id']}", headers=H(job["app"]["revision"]),
                     json={"stage": "shortlisted"}))
    step = _ok(client.get(space, headers=H()))["next_step"]
    assert step == {"code": "prepare_interview", "reason": "Shortlisted. Build your interview pack.",
                    "href": f"#/opportunities/{job['opp']['id']}/interview", "blocked": None}
    assert "prepare_interview" in fit.STEP_CODES
    _ok(client.post(_url(job), headers=H(), json={}), 201)
    out = _ok(client.get(space, headers=H()))
    assert out["next_step"]["reason"] == "Continue your mock interview."
    assert [a["has_pack"] for a in out["applications"]] == [True]
    role = {"id": "op1", "data": {"confirmation": {"confirmation_id": "c1"}, "issues": []}}
    row = {"stage": "interviewing", "release_id": "x", "has_pack": False}
    assert fit.next_step(role, {"work": {"state": "assessed"}}, [], [row], True)["code"] == "prepare_interview"
    row = {"stage": "offer", "release_id": "x", "has_pack": True}
    assert fit.next_step(role, {"work": {"state": "assessed"}}, [], [row], True)["code"] == "none"


def test_next_step_finds_a_shortlisted_application_among_others():
    role = {"id": "op1", "data": {"confirmation": {"confirmation_id": "c1"}, "issues": []}}
    work = {"work": {"state": "assessed"}}
    rows = [{"stage": "rejected", "release_id": "x"}, {"stage": "shortlisted", "release_id": "y"}]
    assert fit.next_step(role, work, [], rows, True) == {
        "code": "prepare_interview", "reason": "Shortlisted. Build your interview pack.",
        "href": "#/opportunities/op1/interview", "blocked": None}
    rows = [{"stage": "applied", "release_id": "x", "has_pack": False},
            {"stage": "interviewing", "release_id": "y", "has_pack": True}]
    assert fit.next_step(role, work, [], rows, True)["reason"] == "Continue your mock interview."
    rows = [{"stage": "rejected", "release_id": "x", "has_pack": True}, {"stage": "offer", "release_id": "y"}]
    assert fit.next_step(role, work, [], rows, True)["code"] != "prepare_interview"


def test_main_app_mounts_the_pack_routes():
    from forge_resume.main import app

    response = TestClient(app).get(f"{W}/interview-packs/nope")
    assert response.status_code == 404 and response.json()["detail"] == "record not found"
