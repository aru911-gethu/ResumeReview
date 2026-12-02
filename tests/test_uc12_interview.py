"""UC-12 shortlist to mock interview end to end (oracle). Synthetic data only.

One walk, run twice: with AI off, and with the model mocked. Every repeatable action is clicked twice.
Steps refer to docs/product/usecases/UC-12-shortlist-to-interview.md.
"""
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

from forge_resume import llm, usersettings, workspace_ai, workspace_career as career, workspace_fit as fit
from forge_resume import workspace_home as home, workspace_store as store, workspace_tailor as tailor
from test_workspace_career import FakeRenderer
from test_workspace_fit import MASTER, H, W, _fact, _match, _patch_line, _release, _role, _user

LINE = "Program manager who runs incident reviews across 4 engineering teams."
NO_HIRING_ODDS = ("score", "probability", "readiness", "percent", "likelihood")


def _client(monkeypatch):
    from forge_resume import workspace_interview  # lands in S3.2

    fake = FakeRenderer()
    monkeypatch.setattr(career, "_renderer", lambda: fake)
    app = FastAPI()
    for module in (career, tailor, fit, home, workspace_ai, workspace_interview):
        app.include_router(module.build_router(_user))
    return TestClient(app)


def _ok(response, *codes):
    assert response.status_code in (codes or (200, 201)), response.text
    return response.json()


def _today(client):
    return [q["kind"] for q in _ok(client.get(f"{W}/summary", headers=H()))["queue"]]


def _revisions():
    return {kind: {r["id"]: r["revision"] for r in store.list_records(1, kind)}
            for kind in (career.RESUME, career.EVIDENCE, career.RELEASE)}


def _keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


def walk(client, prompts):
    # 1. a released PDF sent with an application the owner confirmed
    fact = _fact(client, "Led incident reviews across 4 engineering teams for the platform")
    _fact(client, "My current CTC is 40 LPA", decision=None)
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"},
                         {"text": "Ten years of robotics", "kind": "must"}])
    opp = _ok(client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(opp["revision"]), json={"matches": [
        _match(0, "direct", [fact["id"]]), _match(1, "none", [], "real-experience")]}))
    master = store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    draft = _ok(client.post(f"{W}/resumes/from-master", headers=H(), json={"opportunity_id": opp["id"], "master_id": master["id"]}))
    draft = _patch_line(client, draft, LINE, [fact["id"]])
    rel = _release(client, draft)
    app_rec = _ok(client.post(f"{W}/applications", headers=H(), json={
        "opportunity_id": opp["id"], "resume_id": draft["id"], "release_id": rel["id"], "stage": "applied",
        "confirm_applied": True}))
    sent_release, sent_package = store.get(1, career.RELEASE, rel["id"]), app_rec["data"]["package"]
    assert client.post(f"{W}/applications/{app_rec['id']}/interview-pack", headers=H(), json={}).status_code == 409

    # 2. the owner records the shortlist; nothing changes a stage on its own
    app_rec = _ok(client.patch(f"{W}/applications/{app_rec['id']}", headers=H(app_rec["revision"]),
                               json={"stage": "shortlisted"}))
    assert app_rec["data"]["stage"] == "shortlisted"
    space = _ok(client.get(f"{W}/opportunities/{opp['id']}/workspace", headers=H()))
    assert space["next_step"]["code"] == "prepare_interview"
    assert "interview_prep" in _today(client)

    # 3. the pack, from the PDF that was sent, twice; an edit to the draft afterwards does not change it
    _patch_line(client, draft, "Program manager who leads 9 platform teams.", [fact["id"]])
    vendor = _fact(client, "Coordinated 7 vendor teams during the platform migration")
    newer = _release(client, _patch_line(client, draft, "Program manager who coordinated 7 vendor teams.", [vendor["id"]]))
    url = f"{W}/applications/{app_rec['id']}/interview-pack"
    before = _revisions()
    assert set(before[career.RELEASE]) == {rel["id"], newer["id"]} and set(before[career.RESUME]) == {draft["id"]}
    made = client.post(url, headers=H(), json={"producer": "template"})
    again = client.post(url, headers=H(), json={"producer": "template"})
    assert (made.status_code, again.status_code) == (201, 200)
    pack = made.json()
    assert pack["created"] is True and again.json()["created"] is False and again.json()["id"] == pack["id"]
    data = pack["data"]
    assert data["release_id"] == rel["id"] and data["producer"] == "template" and data["model_call_id"] is None
    groups = {q["group"] for q in data["questions"]}
    assert {"role", "resume_line", "gap", "behavioural"} <= groups
    lines = [q for q in data["questions"] if q["group"] == "resume_line"]
    assert lines and "4 engineering teams" in lines[0]["text"] and "9 platform" not in str(data)
    gap = next(q for q in data["questions"] if q["group"] == "gap")
    assert gap["talking_points"] == []
    for q in data["questions"]:
        for point in q["talking_points"]:
            assert point["fact_ids"]
    assert "40 LPA" not in str(data)
    assert data["pdf_sha256"] == rel["data"]["pdf_sha256"] != newer["data"]["pdf_sha256"]
    for q in lines:
        assert q["basis"]["fact_ids"] == [fact["id"]] and q["talking_points"]
        assert all(p["fact_ids"] == [fact["id"]] for p in q["talking_points"])
    assert "7 vendor" not in str(pack)
    if prompts is not None:                         # AI only: one call for a model pack; the practice uses it
        model = client.post(url, headers=H(), json={"producer": "model"})
        model_again = client.post(url, headers=H(), json={"producer": "model"})
        assert (model.status_code, model_again.status_code) == (201, 200) and len(prompts) == 1
        pack = model.json()
        assert model_again.json()["id"] == pack["id"] and model_again.json()["created"] is False
        data = _ok(client.get(url, headers=H()))["data"]
        assert data["producer"] == "model" and data["release_id"] == rel["id"] and data["model_call_id"] is None
        assert data["fact_ids_sent"] == re.findall(r"^\[(\S+)\] \((?:confirmed|unconfirmed)\)", prompts[0], re.M)
        assert fact["id"] in data["fact_ids_sent"]
        sent_lines = prompts[0].split("<resume_lines>\n", 1)[1].split("\n</resume_lines>", 1)[0]
        assert "4 engineering teams" in sent_lines and "7 vendor" not in sent_lines and "9 platform" not in sent_lines
        for q in (q for q in data["questions"] if q["group"] == "resume_line"):
            assert q["basis"]["fact_ids"] == [fact["id"]] and q["talking_points"]
            assert all(p["fact_ids"] == [fact["id"]] for p in q["talking_points"])
        assert "resume_line" in {q["group"] for q in data["questions"]} and "7 vendor" not in str(data)

    # 4. the mock interview: attempts are append-only; the owner's own review works with AI off
    assert "interview_prep" in _today(client)
    first_q = data["questions"][0]["id"]
    one = _ok(client.post(f"{W}/interview-packs/{pack['id']}/attempts", headers=H(), json={
        "question_id": first_q, "answer": "I ran reviews for 4 teams and cut repeat incidents by 30 percent.",
        "duration_seconds": 90, "revealed": False}), 201)
    two = _ok(client.post(f"{W}/interview-packs/{pack['id']}/attempts", headers=H(), json={
        "question_id": first_q, "answer": "Second try.", "duration_seconds": 30, "revealed": True}), 201)
    assert (one["data"]["sequence"], two["data"]["sequence"]) == (1, 2)
    reviewed = _ok(client.post(f"{W}/interview-attempts/{one['id']}/self-review", headers=H(one["revision"]),
                               json={"verdict": "ok", "note": "mention the timeline"}))
    assert reviewed["data"]["self_review"]["verdict"] == "ok"
    listed = _ok(client.get(f"{W}/interview-packs/{pack['id']}/attempts", headers=H()))
    assert [a["id"] for a in listed] == [one["id"], two["id"]]

    # 5. AI only: feedback once per click, the server flags a number no fact supports, no pay in the prompt
    if prompts is not None:
        out = _ok(client.post(f"{W}/interview-attempts/{one['id']}/feedback", headers=H()))
        claims = out["data"]["ai_feedback"]["unsupported_claims"]
        assert any("30" in c["quote"] for c in claims)
        assert "40 LPA" not in "\n".join(prompts) and "CTC" not in "\n".join(prompts)
        again = _ok(client.post(f"{W}/interview-attempts/{one['id']}/feedback", headers=H()))
        assert out["replayed"] is False and again["replayed"] is True and len(prompts) == 2
        stored = _ok(client.get(f"{W}/interview-packs/{pack['id']}/attempts", headers=H()))[0]["data"]["ai_feedback"]
        assert again["data"]["ai_feedback"] == stored == out["data"]["ai_feedback"]
        assert stored["model_call_id"] is None and stored["fact_ids_sent"] == [fact["id"]]

    # 6. an answer becomes a fact only on request, staged and private
    saved = _ok(client.post(f"{W}/interview-attempts/{one['id']}/save-as-fact", headers=H(),
                            json={"title": "Repeat incidents", "text": "Cut repeat incidents for 4 teams."}))
    assert saved["data"]["status"] == "staged" and saved["data"]["publication"] == "private"
    saved_again = client.post(f"{W}/interview-attempts/{one['id']}/save-as-fact", headers=H(),
                              json={"title": "Repeat incidents", "text": "Cut repeat incidents for 4 teams."})
    assert saved_again.status_code == 200 and saved_again.json()["id"] == saved["id"]
    after = _revisions()
    assert after[career.EVIDENCE].pop(saved["id"]) and after == before
    other = {"X-Test-User": "2"}
    assert client.get(f"{W}/interview-packs/{pack['id']}", headers=other).status_code == 404
    assert client.get(f"{W}/interview-packs/{pack['id']}/attempts", headers=other).status_code == 404
    assert client.post(f"{W}/interview-attempts/{two['id']}/self-review", headers={**H(two["revision"]), **other},
                       json={"verdict": "ok"}).status_code == 404
    shown = [made.json(), pack, _ok(client.get(f"{W}/interview-packs/{pack['id']}", headers=H())),
             _ok(client.get(f"{W}/interview-packs/{pack['id']}/attempts", headers=H()))]
    assert [k for k in _keys(shown) if any(word in k.lower() for word in NO_HIRING_ODDS)] == []

    # 7. the stage is still the owner's; Today no longer asks for interview prep once practice started
    final = _ok(client.get(f"{W}/applications/{app_rec['id']}", headers=H()))
    assert final["data"]["stage"] == "shortlisted" and len(final["data"]["history"]) == len(app_rec["data"]["history"])
    assert final["data"]["package"] == sent_package
    released = store.get(1, career.RELEASE, rel["id"])
    assert (released["revision"], released["data"]) == (sent_release["revision"], sent_release["data"])
    kinds = [q["kind"] for q in _ok(client.get(f"{W}/summary", headers=H()))["queue"]]
    assert "interview_prep" not in kinds


def test_shortlist_to_mock_interview_ai_off(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("no model call with AI off")

    monkeypatch.setattr(llm, "call_json", refuse)
    walk(_client(monkeypatch), None)


def test_shortlist_to_mock_interview_ai_mocked(monkeypatch):
    prompts: list[str] = []
    calls: dict[str, int] = {}

    def fake(system, user, schema, *, purpose=None):
        assert store._active.get() is None and purpose in ("interview", "interview_feedback")
        prompts.append(system + "\n" + user)
        calls[purpose] = calls.get(purpose, 0) + 1
        if purpose == "interview":
            led = re.search(r"^\[(\S+)\] \(confirmed\) Led incident reviews", user, re.M).group(1)
            point = {"text": "Led incident reviews across 4 engineering teams", "fact_ids": [led]}
            return schema.model_validate({"questions": [
                {"group": "role", "text": "How did you run incident reviews across 4 engineering teams?",
                 "requirement_index": 0, "fact_ids": [led], "talking_points": [point]},
                {"group": "resume_line", "text": "Walk me through the 4 engineering teams on your résumé.",
                 "section_id": "m-2", "fact_ids": [led], "talking_points": [point]}]})
        return schema.model_validate({"covered_points": [], "missing_points": [], "unsupported_claims": [],
                                      "suggestions": ["Say what you measured."], "fact_ids": []})

    monkeypatch.setattr(llm, "call_json", fake)
    monkeypatch.setattr(usersettings, "get_api_key", lambda uid: "owner-key")
    client = _client(monkeypatch)
    _ok(client.put(f"{W}/ai", headers=H(), json={
        "enabled": True, "purposes": ["interview", "interview_feedback"],
        "data_classes": ["jd_public", "career_private", "answers"], "daily_request_cap": 5, "daily_token_cap": 100_000}))
    walk(client, prompts)
    assert calls == {"interview": 1, "interview_feedback": 1}
