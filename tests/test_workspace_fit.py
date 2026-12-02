"""UC-09 S1.3: fit the owner confirms, shown as separate dimensions. No hiring probability, no ATS score."""
import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from forge_resume import auth, llm
from forge_resume import workspace_ai
from forge_resume import workspace_career as career
from forge_resume import workspace_fit as fit
from forge_resume import workspace_store as store
from forge_resume import workspace_tailor as tailor
from forge_resume.config import settings

W = "/api/workspace"
MASTER = [
    {"heading": "", "original_text": "# SAM RIVERA\nProgram Manager"},
    {"heading": "Professional Summary", "original_text": "Program manager who runs platform programs across four engineering teams."},
]


def _user(x_test_user: int = Header(default=1)):
    return auth.User(id=x_test_user, username=f"user{x_test_user}")


def H(revision=None):
    h = {"X-Test-User": "1"}
    if revision is not None:
        h["If-Match"] = f'"{revision}"'
    return h


@pytest.fixture
def client():
    app = FastAPI()
    for module in (career, tailor, fit, workspace_ai):
        app.include_router(module.build_router(_user))
    return TestClient(app)


def _fact(client, text, decision="approve"):
    made = client.post(f"{W}/evidence", headers=H(), json={"title": text[:40], "text": text}).json()
    if decision:
        made = client.post(f"{W}/evidence/{made['id']}/decision", headers=H(made["revision"]),
                           json={"decision": decision}).json()
    return made


def _role(client, requirements):
    opp = client.post(f"{W}/opportunities", headers=H(), json={
        "title": "TPM", "company": "Northwind", "jd": "Lead programs. Run incident reviews.",
        "lens": "technical-program-manager"}).json()
    return client.post(f"{W}/opportunities/{opp['id']}/confirm", headers=H(opp["revision"]),
                       json={"requirements": requirements}).json()


def _match(i, classification, fact_ids=(), gap="none"):
    return {"requirement_index": i, "fact_ids": list(fact_ids), "classification": classification,
            "reason": "owner says so", "gap_type": gap}


def test_requirement_kind_survives_confirmation(client):
    opp = client.post(f"{W}/opportunities", headers=H(), json={
        "title": "TPM", "company": "N", "jd": "Lead programs.", "lens": "technical-program-manager",
        "requirements": [{"text": "Lead programs", "kind": "must"}]}).json()
    assert opp["data"]["proposed_requirements"][0]["kind"] == "must"
    opp = client.post(f"{W}/opportunities/{opp['id']}/confirm", headers=H(opp["revision"]), json={
        "requirements": [{"text": "Lead programs", "kind": "must"}, {"text": "Write updates"}]}).json()
    assert [r["kind"] for r in opp["data"]["requirements"]] == ["must", "other"]
    assert [r["kind"] for r in opp["data"]["confirmation"]["requirements"]] == ["must", "other"]
    # A requirement stored before S1.3 has no kind and reads as "other".
    legacy = {"requirements": [{"index": 0, "text": "Old", "quote": None}], "matches": [],
              "confirmation": {"confirmation_id": "c1"}, "matches_confirmation_id": None}
    assert fit.fit_summary(legacy, None)["requirements"][0]["kind"] == "other"


def test_offline_proposals_never_claim_a_classification(client):
    _fact(client, "Led incident reviews for the platform and drove follow-ups to closure")
    opp = _role(client, [{"text": "Run incident reviews and drive follow-ups", "kind": "must"},
                         {"text": "Write director updates", "kind": "nice"}])
    out = client.post(f"{W}/opportunities/{opp['id']}/fit/propose", headers=H(), json={"producer": "offline"})
    assert out.status_code == 200, out.text
    body = out.json()
    items = body["opportunity"]["data"]["match_proposals"]["items"]
    assert len(items) == 2
    assert all(i["classification"] == "unknown" and i["reason"] == fit.OFFLINE_REASON for i in items)
    assert items[0]["candidate_fact_ids"]                      # keyword overlap found the fact
    assert body["opportunity"]["data"]["matches"] == []
    assert body["replayed"] is False and body["fit"]["work"]["state"] == "not_assessed"


def test_propose_is_replayed_until_facts_or_confirmation_change(client):
    _fact(client, "Led incident reviews for the platform")
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    url = f"{W}/opportunities/{opp['id']}/fit/propose"
    first = client.post(url, headers=H(), json={"producer": "offline"}).json()
    second = client.post(url, headers=H(), json={"producer": "offline"}).json()
    assert second["replayed"] is True
    assert second["opportunity"]["revision"] == first["opportunity"]["revision"]
    _fact(client, "Wrote weekly program updates for directors")
    third = client.post(url, headers=H(), json={"producer": "offline"}).json()
    assert third["replayed"] is False
    current = client.get(f"{W}/opportunities/{opp['id']}", headers=H()).json()
    again = client.post(f"{W}/opportunities/{opp['id']}/confirm", headers=H(current["revision"]),
                        json={"requirements": [{"text": "Run incident reviews", "kind": "must"}]}).json()
    assert "match_proposals" not in again["data"]               # proposals belong to one confirmation
    fourth = client.post(url, headers=H(), json={"producer": "offline"}).json()
    assert fourth["replayed"] is False
    forced = client.post(url, headers=H(), json={"producer": "offline", "force": True}).json()
    assert forced["replayed"] is False


def test_model_proposals_are_cleaned(client, monkeypatch):
    good = _fact(client, "Led incident reviews for the platform")
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"},
                         {"text": "Set up LLM evaluation", "kind": "must"},
                         {"text": "Write updates", "kind": "nice"}])

    def fake(system, user, schema, *, purpose=None):
        assert purpose == "fit" and store._active.get() is None
        return schema(items=[
            {"requirement_index": 0, "classification": "direct", "fact_ids": [good["id"], "made-up"], "reason": "r" * 900},
            {"requirement_index": 0, "classification": "none", "reason": "repeat"},
            {"requirement_index": 9, "classification": "direct", "fact_ids": [good["id"]]},
            {"requirement_index": 1, "classification": "partial", "fact_ids": ["made-up"], "reason": "guess"},
        ])

    monkeypatch.setattr(llm, "call_json", fake)
    body = client.post(f"{W}/opportunities/{opp['id']}/fit/propose", headers=H(), json={"producer": "model"})
    assert body.status_code == 200, body.text
    proposals = body.json()["opportunity"]["data"]["match_proposals"]
    items = proposals["items"]
    assert [i["requirement_index"] for i in items] == [0, 1, 2]
    assert items[0]["classification"] == "direct" and items[0]["candidate_fact_ids"] == [good["id"]]
    assert len(items[0]["reason"]) == 500
    assert items[1]["classification"] == "unknown" and "(no usable fact cited)" in items[1]["reason"]
    assert items[1]["candidate_fact_ids"] == []
    assert items[2]["classification"] == "unknown" and items[2]["reason"] == "not assessed"
    assert proposals["producer"] == "model" and good["id"] in proposals["fact_ids_sent"]
    assert body.json()["opportunity"]["data"]["matches"] == []


def test_fit_summary_counts_and_coverage():
    data = {
        "requirements": [{"index": 0, "text": "a", "kind": "must"}, {"index": 1, "text": "b", "kind": "must"},
                         {"index": 2, "text": "c", "kind": "must"}, {"index": 3, "text": "d", "kind": "nice"},
                         {"index": 4, "text": "e", "kind": "nice"}],
        "confirmation": {"confirmation_id": "c1"}, "matches_confirmation_id": "c1",
        "matches": [
            {"requirement_index": 0, "classification": "direct", "gap_type": "none", "fact_ids": ["f1"],
             "fact_revisions": [{"evidence_id": "f1", "revision": 2, "approval_id": "a", "fact_sha256": "x"}]},
            {"requirement_index": 1, "classification": "partial", "gap_type": "wording", "fact_ids": ["f2"],
             "fact_revisions": [{"evidence_id": "f2", "revision": 1, "approval_id": None, "fact_sha256": "y",
                                 "status": "staged"}]},
            {"requirement_index": 2, "classification": "none", "gap_type": "missing-evidence", "fact_ids": [],
             "fact_revisions": []},
            {"requirement_index": 3, "classification": "direct", "gap_type": "none", "fact_ids": ["f1"],
             "fact_revisions": [{"evidence_id": "f1", "revision": 2, "approval_id": "a", "fact_sha256": "x"}]},
        ],
    }
    out = fit.fit_summary(data, None)
    assert out["counts"]["must"] == {"direct": 1, "partial": 1, "adjacent": 0, "none": 1, "unknown": 0}
    assert out["counts"]["nice"]["direct"] == 1 and out["counts"]["nice"]["unknown"] == 1
    assert out["counts"]["all"]["direct"] == 2
    assert out["coverage"]["must"] == 0.5                     # (1 + 0.5) / 3
    assert out["coverage"]["all"] == 0.62                     # (2 + 0.5) / 4
    assert out["state"] == "partly_assessed" and out["unknown"] == 1
    assert out["resting_on_unconfirmed_facts"] == 1
    assert out["requirements"][1]["unconfirmed_fact_ids"] == ["f2"]
    assert out["rubric"] == fit.FIT_RUBRIC and out["basis"] == fit.BASIS_TEXT
    assert "probability" not in str(sorted(out)) and "score" not in out
    assert fit.fit_summary(data, None) == out


def test_matches_from_an_older_confirmation_do_not_count(client):
    fact = _fact(client, "Led incident reviews for the platform")
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    opp = client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(opp["revision"]),
                      json={"matches": [_match(0, "direct", [fact["id"]])]}).json()
    assert client.get(f"{W}/opportunities/{opp['id']}/fit", headers=H()).json()["work"]["state"] == "assessed"
    client.post(f"{W}/opportunities/{opp['id']}/confirm", headers=H(opp["revision"]),
                json={"requirements": [{"text": "Run incident reviews", "kind": "must"}]})
    view = client.get(f"{W}/opportunities/{opp['id']}/fit", headers=H()).json()
    assert view["work"]["state"] == "not_assessed" and view["work"]["coverage"]["all"] is None
    # A stale record (matches tagged with an older confirmation) is ignored by the pure summary too.
    data = {"requirements": [{"index": 0, "text": "a", "kind": "must"}], "confirmation": {"confirmation_id": "new"},
            "matches_confirmation_id": "old", "matches": [_match(0, "direct", ["f"]) | {"fact_revisions": []}]}
    assert fit.fit_summary(data, None)["state"] == "not_assessed"


def test_salary_fit_states():
    target = {"salary": {"min": 3300000, "max": None, "currency": "INR", "pay_period": "year"}}
    listed = {"min": 3100000, "max": 3700000, "currency": "INR", "pay_period": "year", "basis": "employer_listed"}
    assert fit.salary_fit(listed, target)["state"] == "meets"
    assert fit.salary_fit({**listed, "max": 3200000}, target)["state"] == "below"
    assert fit.salary_fit({**listed, "min": 3400000, "max": None}, target)["state"] == "meets"
    assert fit.salary_fit(None, target) == {"state": "unknown", "reason": "pay not listed", "basis": None}
    assert fit.salary_fit({**listed, "basis": "unknown"}, target)["reason"] == "pay not listed"
    assert fit.salary_fit({**listed, "min": None, "max": None}, target)["reason"] == "pay not listed"
    assert fit.salary_fit(listed, None)["reason"] == "no target range set"
    assert fit.salary_fit(listed, {"salary": {"min": None, "max": 4000000, "currency": "INR",
                                              "pay_period": "year"}})["reason"] == "no target range set"
    assert fit.salary_fit({**listed, "currency": "USD"}, target)["state"] == "not_comparable"
    assert fit.salary_fit({**listed, "pay_period": "month"}, target)["state"] == "not_comparable"
    assert fit.salary_fit({**listed, "pay_period": None}, target)["state"] == "not_comparable"


def test_compensation_and_preferences_routes(client):
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    bad = client.put(f"{W}/opportunities/{opp['id']}/compensation", headers=H(opp["revision"]),
                     json={"min": 5, "max": 4, "currency": "inr", "pay_period": "year"})
    assert bad.status_code == 422
    put = client.put(f"{W}/opportunities/{opp['id']}/compensation", headers=H(opp["revision"]),
                     json={"min": 3100000, "max": 3700000, "currency": "inr", "pay_period": "year",
                           "basis": "employer_listed"})
    assert put.status_code == 200, put.text
    assert put.json()["data"]["compensation"]["currency"] == "INR"
    assert client.put(f"{W}/opportunities/{opp['id']}/compensation", headers=H(opp["revision"]),
                      json={"min": 1}).status_code == 412
    assert client.get(f"{W}/preferences", headers=H()).json() is None
    made = client.put(f"{W}/preferences", headers=H(), json={
        "salary": {"min": 3300000, "currency": "INR", "pay_period": "year"}})
    assert made.status_code == 200, made.text
    assert client.put(f"{W}/preferences", headers=H(), json={"salary": None}).status_code == 428
    again = client.put(f"{W}/preferences", headers=H(made.json()["revision"]), json={
        "salary": {"min": 3300000, "currency": "INR", "pay_period": "year"}})
    assert again.status_code == 200
    view = client.get(f"{W}/opportunities/{opp['id']}/fit", headers=H()).json()
    assert view["salary"]["state"] == "meets"
    assert set(view) >= {"opportunity_id", "revision", "work", "salary", "freshness", "proposals", "issues"}
    assert view["freshness"]["jd_received_at"]


def test_unconfirmed_fact_in_match_needs_the_setting(client, monkeypatch):
    staged = _fact(client, "Set up an offline evaluation set for an LLM feature", decision=None)
    opp = _role(client, [{"text": "Set up LLM evaluation", "kind": "must"}])
    body = {"matches": [_match(0, "partial", [staged["id"]], "wording")]}
    refused = client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(opp["revision"]), json=body)
    assert refused.status_code == 409
    monkeypatch.setattr(settings, "allow_unconfirmed_facts_in_fit", True)
    saved = client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(opp["revision"]), json=body)
    assert saved.status_code == 200, saved.text
    ref = saved.json()["data"]["matches"][0]["fact_revisions"][0]
    assert ref["status"] == "staged" and ref["approval_id"] is None
    view = client.get(f"{W}/opportunities/{opp['id']}/fit", headers=H()).json()
    assert view["work"]["resting_on_unconfirmed_facts"] == 1
    rejected = _fact(client, "Something false", decision="reject")
    refused = client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(saved.json()["revision"]),
                          json={"matches": [_match(0, "direct", [rejected["id"]])]})
    assert refused.status_code == 409


def test_approved_match_reference_is_unchanged_with_the_setting_off(client):
    fact = _fact(client, "Led incident reviews for the platform")
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    saved = client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(opp["revision"]),
                        json={"matches": [_match(0, "direct", [fact["id"]])]}).json()
    ref = saved["data"]["matches"][0]["fact_revisions"][0]
    assert set(ref) == {"evidence_id", "revision", "approval_id", "fact_sha256"}


def test_no_prompt_ever_contains_compensation_or_preferences(client, monkeypatch):
    _fact(client, "Led incident reviews across four engineering teams for the platform")
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    client.put(f"{W}/opportunities/{opp['id']}/compensation", headers=H(opp["revision"]),
               json={"min": 4747474, "max": 4747474, "currency": "INR", "pay_period": "year",
                     "basis": "employer_listed", "note": "band 4747474"})
    client.put(f"{W}/preferences", headers=H(), json={"salary": {"min": 5858585, "currency": "INR",
                                                                  "pay_period": "year"}})
    seen = []

    def fake(system, user, schema, *, purpose=None):
        seen.append(system + "\n" + user)
        if purpose == "fit":
            return schema(items=[])
        if purpose == "tailor":
            return schema(proposals=[])
        return schema(versions=["Ran incident reviews across four engineering teams."], fact_ids=[])

    monkeypatch.setattr(llm, "call_json", fake)
    assert client.post(f"{W}/opportunities/{opp['id']}/fit/propose", headers=H(),
                       json={"producer": "model"}).status_code == 200
    master = store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    draft = client.post(f"{W}/resumes/from-master", headers=H(),
                        json={"opportunity_id": opp["id"], "master_id": master["id"]}).json()
    assert client.post(f"{W}/resumes/{draft['id']}/tailor", headers=H()).status_code == 200
    line = next(s for s in draft["data"]["sections"] if s["kind"] == "line")
    assert client.post(f"{W}/resumes/{draft['id']}/sections/{line['id']}/suggest", headers=H(),
                       json={"mode": "more"}).status_code == 200
    assert len(seen) == 3
    for text in seen:
        assert "4747474" not in text and "5858585" not in text


# --- UC-09 S1.7: one screen per job --------------------------------------------------------------


def _role_dict(confirmed=True, issues=()):
    return {"id": "op1", "data": {"confirmation": {"confirmation_id": "c1"} if confirmed else None,
                                  "issues": [{"message": m} for m in issues]}}


def _draft_dict(**over):
    row = {"id": "r1", "current": True, "undecided": 0, "gate_ready": True, "release_blockers": 0,
           "first_reason": None, "release_id": None, "release_current": False, "candidate": None}
    return {**row, **over}


FIT_NONE = {"work": {"state": "not_assessed"}}
FIT_DONE = {"work": {"state": "assessed"}}


def test_next_step_walks_the_job():
    ns = fit.next_step
    cases = [
        (ns(_role_dict(confirmed=False), FIT_NONE, [], [], True), "confirm_jd", "#/opportunities/op1/fit"),
        (ns(_role_dict(issues=["listing changed"]), FIT_DONE, [_draft_dict()], [{"stage": "applied", "release_id": "x"}], True),
         "none", "#/opportunities/op1/history"),
        (ns(_role_dict(issues=["listing changed"]), FIT_DONE, [], [], True), "resolve_stale", "#/opportunities/op1/fit"),
        (ns(_role_dict(), FIT_NONE, [], [], True), "assess_fit", "#/opportunities/op1/fit"),
        (ns(_role_dict(), FIT_DONE, [], [], True), "create_draft", "#/resumes/new/op1"),
        (ns(_role_dict(), FIT_DONE, [_draft_dict(release_id="rel1", release_current=True)], [], True),
         "record_application", "#/opportunities/op1/apply"),
        (ns(_role_dict(), FIT_DONE, [_draft_dict(release_id="rel1", release_current=True)],
            [{"stage": "prepared", "release_id": "rel1"}], True), "record_application", "#/opportunities/op1/apply"),
        (ns(_role_dict(), FIT_DONE, [_draft_dict(undecided=2, gate_ready=False)], [], True), "review_draft", "#/resumes/r1"),
        (ns(_role_dict(), FIT_DONE, [_draft_dict(candidate={"id": "c", "status": "validated"})], [], True),
         "approve_pdf", "#/resumes/r1/preview"),
        (ns(_role_dict(), FIT_DONE, [_draft_dict()], [], True), "render_pdf", "#/resumes/r1/preview"),
    ]
    for step, code, href in cases:
        assert (step["code"], step["href"]) == (code, href), step
        assert step["code"] in fit.STEP_CODES
    assert cases[1][0]["reason"] == "Application recorded as applied."
    assert cases[5][0]["reason"] != cases[6][0]["reason"]
    assert cases[7][0]["reason"] == "2 lines need a decision"
    blocked = ns(_role_dict(), FIT_DONE, [_draft_dict()], [], False)
    assert blocked["code"] == "render_pdf" and blocked["blocked"] == "renderer_unavailable"
    assert ns(_role_dict(), FIT_DONE, [_draft_dict()], [], True)["blocked"] is None
    stale_blocker = ns(_role_dict(), FIT_DONE, [_draft_dict(release_blockers=1, first_reason="confirm f5")], [], True)
    assert stale_blocker["code"] == "review_draft" and stale_blocker["reason"] == "confirm f5"


def _job_client(monkeypatch):
    from test_workspace_career import FakeRenderer
    from forge_resume import workspace_home

    fake = FakeRenderer()
    monkeypatch.setattr(career, "_renderer", lambda: fake)
    app = FastAPI()
    for module in (career, tailor, fit, workspace_ai, workspace_home):
        app.include_router(module.build_router(_user))
    return TestClient(app)


def _released_job(client):
    fact = _fact(client, "Led incident reviews across four engineering teams for the platform")
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    opp = client.post(f"{W}/opportunities/{opp['id']}/matches", headers=H(opp["revision"]),
                      json={"matches": [_match(0, "direct", [fact["id"]])]}).json()
    master = store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    draft = client.post(f"{W}/resumes/from-master", headers=H(),
                        json={"opportunity_id": opp["id"], "master_id": master["id"]}).json()
    cand = client.post(f"{W}/resumes/{draft['id']}/candidate", headers=H(draft["revision"]), json={})
    assert cand.status_code == 201, cand.text
    draft = client.get(f"{W}/resumes/{draft['id']}", headers=H()).json()
    rel = client.post(f"{W}/resumes/{draft['id']}/release", headers=H(draft["revision"]),
                      json={"candidate_id": cand.json()["id"]})
    assert rel.status_code == 201, rel.text
    return opp, draft, rel.json()


def test_next_step_ignores_drafts_of_an_older_confirmation(monkeypatch):
    client = _job_client(monkeypatch)
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    master = store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    client.post(f"{W}/resumes/from-master", headers=H(), json={"opportunity_id": opp["id"], "master_id": master["id"]})
    current = client.get(f"{W}/opportunities/{opp['id']}", headers=H()).json()
    client.post(f"{W}/opportunities/{opp['id']}/confirm", headers=H(current["revision"]),
                json={"requirements": [{"text": "Run incident reviews", "kind": "must"}]})
    job = client.get(f"{W}/opportunities/{opp['id']}/workspace", headers=H()).json()
    assert [d["current"] for d in job["drafts"]] == [False]
    assert job["next_step"]["code"] in ("assess_fit", "create_draft")


def test_edit_after_release_asks_for_a_new_render(monkeypatch):
    client = _job_client(monkeypatch)
    opp, draft, rel = _released_job(client)
    job = client.get(f"{W}/opportunities/{opp['id']}/workspace", headers=H()).json()
    assert job["next_step"]["code"] == "record_application" and job["drafts"][0]["changed_since_release"] is False
    draft = client.get(f"{W}/resumes/{draft['id']}", headers=H()).json()
    sections = [{"id": s["id"], "heading": s["heading"], "original_text": s["original_text"],
                 "selected_text": s["selected_text"], "fact_ids": [], "decision": s["decision"] or "keep"}
                for s in draft["data"]["sections"]]
    sections[1]["heading"] = "Summary"                      # a standard heading: changes the document only
    client.patch(f"{W}/resumes/{draft['id']}", headers=H(draft["revision"]), json={"sections": sections})
    job = client.get(f"{W}/opportunities/{opp['id']}/workspace", headers=H()).json()
    assert job["drafts"][0]["changed_since_release"] is True
    assert job["next_step"]["code"] in ("render_pdf", "review_draft")
    assert [r["release_id"] for r in job["releases"]] == [rel["id"]]


def test_job_workspace_is_read_only(monkeypatch):
    client = _job_client(monkeypatch)
    opp, _, _ = _released_job(client)
    kinds = (career.EVIDENCE, career.OPPORTUNITY, career.RESUME, career.CANDIDATE, career.RELEASE,
             career.APPLICATION, fit.PREFERENCES, "model_call")
    before = {k: [(r["id"], r["revision"]) for r in store.list_records(1, k)] for k in kinds}
    for _ in range(3):
        assert client.get(f"{W}/opportunities/{opp['id']}/workspace", headers=H()).status_code == 200
    after = {k: [(r["id"], r["revision"]) for r in store.list_records(1, k)] for k in kinds}
    assert after == before


def test_job_workspace_is_owner_scoped(monkeypatch):
    client = _job_client(monkeypatch)
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    other = client.get(f"{W}/opportunities/{opp['id']}/workspace", headers={"X-Test-User": "2"})
    assert other.status_code == 404
    assert client.get(f"{W}/opportunities/nope/workspace", headers=H()).status_code == 404


def test_job_workspace_download_url_serves_the_release(monkeypatch):
    client = _job_client(monkeypatch)
    opp, _, rel = _released_job(client)
    job = client.get(f"{W}/opportunities/{opp['id']}/workspace", headers=H()).json()
    row = job["releases"][0]
    assert row["download_url"].startswith("/api/workspace/resumes/") and row["unconfirmed_fact_ids"] == []
    pdf = client.get(row["download_url"], headers=H())
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    import hashlib
    assert hashlib.sha256(pdf.content).hexdigest() == rel["data"]["pdf_sha256"]
