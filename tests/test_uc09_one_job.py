"""UC-09 one job end to end (oracle). Synthetic fixtures only: tests/fixtures/uc09/.

One walk, run twice: with AI off, and with the model mocked. Passes since UC-09 S1.9 (marks removed, S1.10 step 1). Every repeatable action is clicked twice.
Steps refer to docs/product/usecases/UC-09-one-job-end-to-end.md.
"""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from forge_resume import auth, llm
from forge_resume import workspace_career as career
from forge_resume import workspace_store as store
from forge_resume import workspace_tailor as tailor

from test_workspace_career import FakeRenderer

FIXTURES = Path(__file__).parent / "fixtures" / "uc09"
REQUIREMENTS = [
    ("Lead programs that span at least three engineering teams.", "must"),
    ("Build and track roadmaps, milestones and risks for a platform program.", "must"),
    ("Run incident reviews and drive the follow-up work to closure.", "must"),
    ("Set up evaluation of machine learning or LLM features before launch.", "must"),
    ("Report program health to directors with clear written updates.", "nice"),
    ("Improve a delivery process and show the measured result.", "other"),
]
CHANGED_SUMMARY = ("Program manager who runs platform programs across engineering teams and set up "
                   "an offline evaluation set for an LLM feature before launch.")


def _user(x_test_user: int = Header(default=1)):
    return auth.User(id=x_test_user, username=f"user{x_test_user}")


def H(revision=None):
    h = {"X-Test-User": "1"}
    if revision is not None:
        h["If-Match"] = f'"{revision}"'
    return h


def _client(monkeypatch):
    from forge_resume import workspace_ai, workspace_fit, workspace_home  # workspace_fit lands in S1.3

    fake = FakeRenderer()
    monkeypatch.setattr(career, "_renderer", lambda: fake)
    app = FastAPI()
    for module in (career, tailor, workspace_fit, workspace_home, workspace_ai):
        app.include_router(module.build_router(_user))
    return TestClient(app), fake


def _ok(response, *codes):
    assert response.status_code in (codes or (200, 201)), response.text
    return response.json()


def walk(client, prompts: list[str] | None):
    """The 13 steps of UC-09. `prompts` is None with AI off, else the list the fake model appends to."""
    W = "/api/workspace"
    facts = {}
    # 1. facts and decisions
    for f in json.loads((FIXTURES / "facts.json").read_text(encoding="utf-8")):
        made = _ok(client.post(f"{W}/evidence", headers=H(), json={
            "title": f["title"], "text": f["text"], "publication": f["publication"]}))
        if f["decision"]:
            made = _ok(client.post(f"{W}/evidence/{made['id']}/decision", headers=H(made["revision"]),
                                   json={"decision": f["decision"]}))
        facts[f["key"]] = made
    status = {k: v["data"]["status"] for k, v in facts.items()}
    assert status == {"f1": "approved", "f2": "approved", "f3": "approved", "f4": "approved",
                      "f5": "staged", "f6": "staged", "f7": "rejected", "f8": "staged"}

    # 2. the role, confirmed with requirement kinds
    jd = (FIXTURES / "jd.txt").read_text(encoding="utf-8")
    opp = _ok(client.post(f"{W}/opportunities", headers=H(), json={
        "title": "Technical Program Manager", "company": "Northwind Robotics", "jd": jd,
        "lens": "technical-program-manager"}))
    opp = _ok(client.post(f"{W}/opportunities/{opp['id']}/confirm", headers=H(opp["revision"]), json={
        "requirements": [{"text": t, "kind": k} for t, k in REQUIREMENTS]}))
    assert [r["kind"] for r in opp["data"]["requirements"]] == [k for _, k in REQUIREMENTS]
    oid = opp["id"]

    # 3. pay: stored, never in a prompt
    opp = _ok(client.put(f"{W}/opportunities/{oid}/compensation", headers=H(opp["revision"]),
                         json={"min": 3100000, "max": 3700000, "currency": "INR", "pay_period": "year",
                               "basis": "employer_listed"}))
    prefs = client.get(f"{W}/preferences", headers=H()).json()
    _ok(client.put(f"{W}/preferences", headers=H(prefs["revision"] if prefs else None),
                   json={"salary": {"min": 3300000, "currency": "INR", "pay_period": "year"}}))

    # 4. offline fit proposals, twice
    first = _ok(client.post(f"{W}/opportunities/{oid}/fit/propose", headers=H(), json={"producer": "offline"}))
    items = first["fit"]["proposals"]["items"]
    assert items and all(p["classification"] == "unknown" for p in items)
    second = _ok(client.post(f"{W}/opportunities/{oid}/fit/propose", headers=H(), json={"producer": "offline"}))
    assert second["replayed"] is True

    # 5. the owner's classification
    ids = {k: v["id"] for k, v in facts.items()}
    owner_matches = [
        {"requirement_index": 0, "fact_ids": [ids["f1"]], "classification": "direct", "reason": "4 teams", "gap_type": "none"},
        {"requirement_index": 1, "fact_ids": [], "classification": "unknown", "reason": "not confirmed yet", "gap_type": "missing-evidence"},
        {"requirement_index": 2, "fact_ids": [ids["f3"]], "classification": "direct", "reason": "reviews", "gap_type": "none"},
        {"requirement_index": 3, "fact_ids": [], "classification": "none", "reason": "eval fact is unconfirmed", "gap_type": "missing-evidence"},
        {"requirement_index": 4, "fact_ids": [ids["f4"]], "classification": "direct", "reason": "updates", "gap_type": "none"},
        {"requirement_index": 5, "fact_ids": [ids["f2"]], "classification": "partial", "reason": "lead time", "gap_type": "wording"},
    ]
    opp = _ok(client.get(f"{W}/opportunities/{oid}", headers=H()))
    _ok(client.post(f"{W}/opportunities/{oid}/matches", headers=H(opp["revision"]), json={"matches": owner_matches}))
    fit = _ok(client.get(f"{W}/opportunities/{oid}/fit", headers=H()))
    counts = fit["work"]["counts"]["all"]
    assert counts["direct"] == 3 and counts["partial"] == 1
    assert counts["none"] == 1 and counts["unknown"] == 1
    assert fit["salary"]["state"] == "meets"

    # 6. draft from the master, twice
    master = store.create(1, "master_resume", {"name": "TPM", "sections": json.loads(
        (FIXTURES / "master.json").read_text(encoding="utf-8"))})
    body = {"opportunity_id": oid, "master_id": master["id"]}
    made = client.post(f"{W}/resumes/from-master", headers=H(), json=body)
    again = client.post(f"{W}/resumes/from-master", headers=H(), json=body)
    assert (made.status_code, again.status_code) == (201, 200)
    assert made.json()["id"] == again.json()["id"]
    assert made.json()["created"] is True and again.json()["created"] is False
    rid = made.json()["id"]

    # 7. AI only: tailor twice, one model call
    if prompts is not None:
        out1 = _ok(client.post(f"{W}/resumes/{rid}/tailor", headers=H()))
        out2 = _ok(client.post(f"{W}/resumes/{rid}/tailor", headers=H()))
        assert len(prompts) == 1 and out2["replayed"] is True
        alts = [a for s in out1["resume"]["data"]["sections"] for a in s.get("alternatives", []) if a.get("origin") == "ai"]
        assert alts and all("serves" in a for a in alts)
        sent = "\n".join(prompts)
        assert facts["f7"]["data"]["source"]["text"] not in sent
        assert "40 LPA" not in sent and "3100000" not in sent and "3300000" not in sent
        assert "3700000" not in sent                    # the employer-listed pay maximum from step 3
        assert "<job_description>\n" in sent and "\n</job_description>" in sent
        assert "<fit_matrix>\n[R0]" in sent and "\n</fit_matrix>" in sent
        assert out1["fit_basis"] == "matches"
        stored_alts = [a for s in store.get(1, career.RESUME, rid)["data"]["sections"]
                       for a in s.get("alternatives", []) if a.get("origin") == "ai"]
        # The model said index 3; its saved gap is missing-evidence, which is not a blocked gap.
        assert [a["serves"] for a in stored_alts] == [[3]]

    # 8. pick one changed line that cites f5
    draft = _ok(client.get(f"{W}/resumes/{rid}", headers=H()))
    sections = []
    for s in draft["data"]["sections"]:
        row = {k: s[k] for k in ("id", "heading", "original_text")}
        if s["original_text"].startswith("Program manager who runs"):
            row.update(selected_text=CHANGED_SUMMARY, fact_ids=[ids["f5"]], decision="edit")
        else:
            row.update(selected_text=s["original_text"], fact_ids=[], decision="keep")
        sections.append(row)
    draft = _ok(client.patch(f"{W}/resumes/{rid}", headers=H(draft["revision"]), json={"sections": sections}))
    assert draft["data"]["gate"]["ready"] is True, draft["data"]["gate"]
    assert "review_notes" in draft["data"] and "release_blockers" in draft["data"]

    # 9. candidate and release
    cand = _ok(client.post(f"{W}/resumes/{rid}/candidate", headers=H(draft["revision"]), json={}))
    draft = _ok(client.get(f"{W}/resumes/{rid}", headers=H()))
    cand_id = cand.get("id") or draft["data"]["candidates"][0]["id"]
    rel = _ok(client.post(f"{W}/resumes/{rid}/release", headers=H(draft["revision"]), json={"candidate_id": cand_id}))
    f5_ref = next(r for r in rel["data"]["fact_refs"] if r["evidence_id"] == ids["f5"])
    assert f5_ref["status"] == "staged" and f5_ref["approval_id"] is None
    draft = _ok(client.get(f"{W}/resumes/{rid}", headers=H()))

    # 10. application, prepared then applied
    app_rec = _ok(client.post(f"{W}/applications", headers=H(), json={
        "opportunity_id": oid, "resume_id": rid, "release_id": rel["id"], "stage": "prepared"}))
    app_rec = _ok(client.patch(f"{W}/applications/{app_rec['id']}", headers=H(app_rec["revision"]),
                               json={"stage": "applied", "confirm_applied": True}))
    assert app_rec["data"]["stage"] == "applied"

    # 11. the job workspace says there is nothing left to do
    space = _ok(client.get(f"{W}/opportunities/{oid}/workspace", headers=H()))
    assert space["next_step"]["code"] == "none"

    # 12. the trace links requirement -> fact -> line -> release -> application
    trace = _ok(client.get(f"{W}/opportunities/{oid}/trace", headers=H()))
    text = json.dumps(trace)
    for needle in (ids["f5"], rid, rel["id"], app_rec["id"]):
        assert needle in text

    # 13. rejecting f5 makes the release stale and puts it first in the queue
    f5 = _ok(client.get(f"{W}/evidence/{ids['f5']}", headers=H()))
    _ok(client.post(f"{W}/evidence/{ids['f5']}/decision", headers=H(f5["revision"]), json={"decision": "reject"}))
    draft = _ok(client.get(f"{W}/resumes/{rid}", headers=H()))
    assert draft["data"]["releases"][-1]["stale_reasons"]
    summary = _ok(client.get(f"{W}/summary", headers=H()))
    assert summary["queue"][0]["kind"] == "release_stale"


def test_one_job_end_to_end_ai_off(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("no model call with AI off")

    monkeypatch.setattr(llm, "call_json", refuse)
    client, _ = _client(monkeypatch)
    walk(client, None)


def test_one_job_end_to_end_ai_mocked(monkeypatch):
    prompts: list[str] = []

    def fake(system, user, schema, *, purpose=None):
        assert store._active.get() is None
        prompts.append(system + "\n" + user)
        if purpose == "tailor":
            return schema(proposals=[{
                "section_id": "m-2", "text": CHANGED_SUMMARY, "why": "evaluation requirement",
                "question": "Which feature was evaluated?", "fact_ids": [], "requirement_indexes": [3]}])
        return schema.model_validate({})

    monkeypatch.setattr(llm, "call_json", fake)
    client, _ = _client(monkeypatch)
    walk(client, prompts)


def test_docs_say_the_walk_passes_and_list_its_settings():
    from forge_resume.config import Settings

    root = Path(__file__).resolve().parents[1]
    usecase = (root / "docs/product/usecases/UC-09-one-job-end-to-end.md").read_text(encoding="utf-8")
    header = usecase.split("## Goal")[0]
    assert "Passes since S1.9" in header and "xfail(strict=True)" not in header
    readme = (root / "README.md").read_text(encoding="utf-8")
    for name in ("require_confirmed_facts_for_release", "allow_unconfirmed_facts_in_fit"):
        default = str(Settings.model_fields[name].default).lower()
        assert f"| `FORGE_{name.upper()}` | `{default}` |" in readme
