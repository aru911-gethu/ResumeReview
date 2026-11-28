import pytest
from fastapi.testclient import TestClient

from forge_resume import ingest, interview, jobs, research, scoring
from forge_resume.config import settings
from forge_resume.interview import InterviewPrep
from forge_resume.main import app
from forge_resume.profile import Profile
from forge_resume.research import CompanyResearch

CANNED = CompanyResearch(
    company="Acme",
    mission="Make anvils.",
    recent_news=["Opened a new plant."],
    culture_notes=["Fast paced."],
    talking_points=["Ask about roadmap."],
)

CANNED_PREP = InterviewPrep(
    star_stories=[{"situation": "s", "task": "t", "action": "a", "result": "r"}],
    likely_questions=["Tell me about yourself.", "Why this role?"],
    questions_to_ask=["What does success look like in 90 days?"],
)


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


@pytest.fixture
def fake_llm(tmp_data_dir, monkeypatch):
    calls = {"n": 0, "user": None}

    def fake(system, user, schema_model):
        calls["n"] += 1
        calls["user"] = user
        if schema_model is CompanyResearch:
            return CANNED
        if schema_model is InterviewPrep:
            return CANNED_PREP
        if schema_model is ingest.RequirementList:
            return ingest.RequirementList(
                requirements=[
                    ingest.Requirement(n=1, text="Python", kind="must"),
                    ingest.Requirement(n=2, text="Docker", kind="nice"),
                ]
            )
        if schema_model is scoring.Answers:
            return scoring.Answers(
                requirements=[
                    scoring.RequirementAnswer(n=1, covered=True, evidence="Built Python APIs", skill="Python"),
                    scoring.RequirementAnswer(n=2, covered=False, evidence="", skill="Docker"),
                ],
                work=2,
                education=1,
                seniority_fit="match",
                location_fit="yes",
            )
        raise AssertionError(f"unexpected schema {schema_model}")

    monkeypatch.setattr("forge_resume.llm.call_json", fake)
    return calls


def test_company_research_returns_model(fake_llm):
    r = research.company_research("Acme")
    assert r == CANNED
    assert r.mission == "Make anvils."
    assert r.recent_news == ["Opened a new plant."]
    assert r.culture_notes == ["Fast paced."]
    assert r.talking_points == ["Ask about roadmap."]
    assert fake_llm["n"] == 1


def test_research_for_caches(fake_llm):
    a = research.research_for("Acme")
    b = research.research_for("Acme")
    assert a == b
    assert fake_llm["n"] == 1


def test_research_cache_case_insensitive(fake_llm):
    research.research_for("Acme")
    research.research_for("ACME")
    assert fake_llm["n"] == 1


def test_get_research_missing_returns_none(tmp_data_dir):
    assert research.get_research("Nobody") is None


def _job():
    return jobs.Job(
        id=1,
        title="Engineer",
        company="Acme",
        raw_jd="RAWJD-MARKER-7731 full job description text",
        requirements=[ingest.Requirement(n=1, text="Python experience", kind="must")],
        answers=scoring.Answers(
            requirements=[
                scoring.RequirementAnswer(n=1, covered=True, evidence="used Python", skill="Python")
            ],
            work=2,
            education=1,
            seniority_fit="match",
            location_fit="yes",
        ),
        fit=50,
    )


def test_interview_prep_returns_stories_and_questions(fake_llm):
    p = interview.interview_prep(_job(), Profile())
    assert p.star_stories
    assert set(p.star_stories[0]) == {"situation", "task", "action", "result"}
    assert p.likely_questions
    assert p.questions_to_ask
    assert fake_llm["n"] == 1


def test_interview_prompt_tags_data(fake_llm):
    interview.interview_prep(_job(), Profile())
    u = fake_llm["user"]
    assert "<profile>" in u
    assert "<requirements>" in u
    assert "Python experience" in u
    assert "RAWJD-MARKER-7731" not in u


def test_research_route(fake_llm):
    client = TestClient(app)
    r = client.get("/api/companies/Acme/research")
    assert r.status_code == 200
    assert r.json()["company"] == CANNED.company
    assert r.json() == CANNED.model_dump()


def test_interview_route_missing_job_404(fake_llm):
    client = TestClient(app)
    r = client.post("/api/jobs/999/interview")
    assert r.status_code == 404


def test_interview_route_ok(fake_llm):
    job = jobs.create_job("We need Python", title="Backend", company="Acme")
    client = TestClient(app)
    r = client.post(f"/api/jobs/{job.id}/interview")
    assert r.status_code == 200
    body = r.json()
    assert body["star_stories"] == CANNED_PREP.model_dump()["star_stories"]
    assert body["star_stories"]
    assert body["likely_questions"]
    assert body["questions_to_ask"]
