"""Resume Studio P0 (offline): master -> line drafts, AI proposals as alternatives, job link intake, preview."""
import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from forge_resume import auth, discovery_fetch, llm
from forge_resume import workspace_career as career
from forge_resume import workspace_store as store
from forge_resume import workspace_tailor as tailor

MASTER = [
    {"heading": "", "original_text": "# ARUN NAKKEERAN\nTechnical Program Manager\nChennai • a@b.c"},
    {"heading": "Professional Summary", "original_text": "Scaled matching to **64M+** matches a year across 15 marketplaces."},
    {"heading": "Skills", "original_text": "@ Program | Roadmaps, Risk\n@ AI | LLM evals"},
    {"heading": "Professional Experience", "original_text":
        "Program Manager || Feb 2022 – Present\n> Amazon, Chennai\n- Cut defect fix time from 90 to under 10 minutes.\n- Led 3 teams."},
]


def _user(x_test_user: int = Header(default=1)):
    return auth.User(id=x_test_user, username=f"user{x_test_user}")


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(career.build_router(_user))
    app.include_router(tailor.build_router(_user))
    return TestClient(app)


def H(revision=None):
    h = {"X-Test-User": "1"}
    if revision is not None:
        h["If-Match"] = f'"{revision}"'
    return h


def _setup(client):
    fact = client.post("/api/workspace/evidence", headers=H(), json={
        "title": "Amazon", "text": "Cut price-defect fix time from 90 to under 10 minutes with agentic triage across 15 marketplaces"}).json()
    opp = client.post("/api/workspace/opportunities", headers=H(), json={
        "title": "TPM", "company": "Acme", "jd": "Own LLM evaluation and agentic triage.", "lens": "technical-program-manager"}).json()
    opp = client.post(f"/api/workspace/opportunities/{opp['id']}/confirm", headers=H(opp["revision"]),
                      json={"requirements": [{"text": "LLM evaluation"}]}).json()
    master = store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    return fact, opp, master


def test_split_master_keeps_fixed_blocks_and_one_line_per_bullet():
    parts = tailor.split_master(MASTER)
    assert [(p["kind"], p["heading"]) for p in parts] == [
        ("header", ""), ("line", "Professional Summary"), ("skills", "Skills"),
        ("role", "Professional Experience"), ("line", ""), ("line", "")]
    assert parts[3]["text"] == "Program Manager || Feb 2022 – Present\n> Amazon, Chennai"


def test_draft_from_master_starts_kept_and_ready(client):
    _, opp, master = _setup(client)
    response = client.post("/api/workspace/resumes/from-master", headers=H(),
                           json={"opportunity_id": opp["id"], "master_id": master["id"]})
    assert response.status_code == 201, response.text
    draft = response.json()
    assert draft["data"]["title"] == "Acme · TPM"
    assert all(s["decision"] == "keep" for s in draft["data"]["sections"])
    assert draft["data"]["gate"]["ready"] is True
    # the printed text is unchanged from the master
    assert "\n".join(s["selected_text"] for s in draft["data"]["sections"]).count("- ") == 2


def test_suggest_stores_ai_versions_with_facts_and_answer_becomes_staged_fact(client, monkeypatch):
    fact, opp, master = _setup(client)
    draft = client.post("/api/workspace/resumes/from-master", headers=H(),
                        json={"opportunity_id": opp["id"], "master_id": master["id"]}).json()
    seen = {}

    def fake(system, user, schema, *, purpose=None):
        seen["purpose"], seen["user"] = purpose, user
        return schema(versions=["Cut price-defect fix time from 90 to under 10 minutes via agentic triage."],
                      fact_ids=[fact["id"], "not-a-fact"])

    monkeypatch.setattr(llm, "call_json", fake)
    url = f"/api/workspace/resumes/{draft['id']}/sections/m-5/suggest"
    out = client.post(url, headers=H(), json={"mode": "more"}).json()
    assert seen["purpose"] == "suggest" and "<job_description>" in seen["user"]
    section = next(s for s in out["resume"]["data"]["sections"] if s["id"] == "m-5")
    assert section["alternatives"][0]["fact_ids"] == [fact["id"]] and section["alternatives"][0]["origin"] == "ai"
    assert section["decision"] == "keep"  # nothing is selected for you

    assert client.post(url, headers=H(), json={"mode": "answer", "answer": "My CTC is 40 LPA"}).status_code == 422
    out = client.post(url, headers=H(), json={"mode": "answer", "answer": "Triage covered 15 marketplaces"}).json()
    staged = [e for e in client.get("/api/workspace/evidence", headers=H()).json() if e["data"]["source"]["text"] == "Triage covered 15 marketplaces"]
    assert staged and staged[0]["data"]["status"] == "staged" and staged[0]["data"]["publication"] == "private"


def test_tailor_proposes_for_lines_only_and_skips_unknown_sections(client, monkeypatch):
    fact, opp, master = _setup(client)
    draft = client.post("/api/workspace/resumes/from-master", headers=H(),
                        json={"opportunity_id": opp["id"], "master_id": master["id"]}).json()

    def fake(system, user, schema, *, purpose=None):
        assert purpose == "tailor" and "[m-1]" not in user and "[m-5]" in user
        return schema(proposals=[
            {"section_id": "m-5", "text": "Cut defect fix time from 90 to under 10 minutes with agentic triage.",
             "why": "LLM triage", "question": "How many tickets a week?", "fact_ids": [fact["id"]]},
            {"section_id": "m-1", "text": "ignored header rewrite"}])

    monkeypatch.setattr(llm, "call_json", fake)
    out = client.post(f"/api/workspace/resumes/{draft['id']}/tailor", headers=H()).json()
    assert out["proposed"] == 1
    section = next(s for s in out["resume"]["data"]["sections"] if s["id"] == "m-5")
    assert section["alternatives"][0]["question"] == "How many tickets a week?"


def test_picking_an_ai_line_is_ready_but_an_invented_number_blocks(client):
    fact, opp, master = _setup(client)
    draft = client.post("/api/workspace/resumes/from-master", headers=H(),
                        json={"opportunity_id": opp["id"], "master_id": master["id"]}).json()

    def save(text):
        sections = [{k: s[k] for k in ("id", "heading", "original_text", "selected_text", "fact_ids", "decision")}
                    for s in draft["data"]["sections"]]
        for s in sections:
            if s["id"] == "m-5":
                s.update(selected_text=text, decision="accept", fact_ids=[])
        return client.patch(f"/api/workspace/resumes/{draft['id']}", headers=H(draft["revision"]),
                            json={"sections": sections}).json()

    good = save("- Cut price-defect fix time from 90 to under 10 minutes with agentic triage.")
    assert good["data"]["gate"]["ready"] is True
    assert next(s for s in good["data"]["sections"] if s["id"] == "m-5")["fact_ids"] == [fact["id"]]
    draft = good
    bad = save("- Cut price-defect fix time from 90 to under 5 minutes with agentic triage.")
    assert [r["code"] for r in bad["data"]["gate"]["reasons"]] == ["ungrounded_number"]


def test_read_link_uses_linkedin_guest_view(client, monkeypatch):
    calls = {}
    page = ('<html><h2 class="top-card-layout__title">Senior TPM</h2><a class="topcard__org-name-link">Acme</a>'
            "<div>" + "Own the AI platform roadmap. " * 30 + "</div><script>x()</script></html>")

    def fake_get(url, **kwargs):
        calls["url"], calls["hosts"] = url, kwargs["allowed_hosts"]
        return page.encode()

    monkeypatch.setattr(discovery_fetch, "safe_get", fake_get)
    out = client.post("/api/workspace/opportunities/read-link", headers=H(),
                      json={"url": "https://www.linkedin.com/jobs/view/senior-tpm-at-acme-4405801999/"}).json()
    assert calls["url"] == "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4405801999"
    assert out["title"] == "Senior TPM" and out["company"] == "Acme" and out["read_via"] == "linkedin_guest"
    assert "x()" not in out["jd"] and "AI platform roadmap" in out["jd"]
    assert client.post("/api/workspace/opportunities/read-link", headers=H(),
                       json={"url": "http://example.com/job"}).status_code == 422


def test_read_link_login_wall_asks_for_text(client, monkeypatch):
    monkeypatch.setattr(discovery_fetch, "safe_get", lambda url, **k: b"<html>Sign in</html>")
    monkeypatch.setattr(tailor.settings, "firecrawl_key", "")
    response = client.post("/api/workspace/opportunities/read-link", headers=H(), json={"url": "https://jobs.example.com/1"})
    assert response.status_code == 422 and "paste the job text" in response.json()["detail"]


def test_public_page_fetch_still_blocks_private_addresses():
    with pytest.raises(discovery_fetch.FetchError) as error:
        discovery_fetch._check("https://127.0.0.1/job", None)
    assert error.value.code == "private_address"


def test_preview_is_the_pdf_template(client):
    response = client.post("/api/workspace/preview-html", headers=H(), json={"sections": [
        {"id": "h", "heading": "", "selected_text": "# ARUN\nTPM\nChennai"},
        {"id": "s", "heading": "Skills", "selected_text": "@ AI | <script>alert(1)</script>"}]})
    assert response.status_code == 200
    body = response.text
    assert '<p class="name">ARUN</p>' in body and "<h2>SKILLS</h2>" in body
    assert "<script>" not in body and "script-src 'none'" in response.headers["content-security-policy"]
