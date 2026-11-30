"""M2 data isolation: two real users, each sees only their own profile, jobs and work-graph.

These use the real auth path (no dependency override), so they prove the cookie -> user -> row
scoping end to end.
"""

import pytest
from fastapi.testclient import TestClient

from forge_resume.ingest import Requirement, RequirementList
from forge_resume import auth
from forge_resume.main import app
from forge_resume.scoring import Answers, RequirementAnswer

pytestmark = pytest.mark.no_auth_override


@pytest.fixture
def fake_llm(monkeypatch):
    def fake(system, user, schema_model):
        if schema_model is RequirementList:
            return RequirementList(requirements=[Requirement(n=1, text="Python", kind="must")])
        if schema_model is Answers:
            return Answers(
                requirements=[RequirementAnswer(n=1, covered=True, evidence="x", skill="Python")],
                work=2,
                education=1,
                seniority_fit="match",
                location_fit="yes",
            )
        raise AssertionError(f"unexpected schema {schema_model}")

    monkeypatch.setattr("forge_resume.llm.call_json", fake)


def _signup(username):
    client = TestClient(app)
    user = auth.bootstrap_owner(username, "a-strong-pass") if auth.count_users() == 0 else auth.create_user(username, "a-strong-pass")
    resp = client.post("/api/auth/login", json={"username": username, "password": "a-strong-pass"})
    assert resp.status_code == 200
    return client, user.model_dump()


def test_two_users_get_distinct_ids_and_roles(fake_llm):
    _, arun = _signup("arun")
    _, sam = _signup("sam")
    assert arun["role"] == "admin" and arun["id"] == 1
    assert sam["role"] == "user" and sam["id"] == 2


def test_jobs_are_private_per_user(fake_llm):
    arun_client, _ = _signup("arun")
    sam_client, _ = _signup("sam")

    created = arun_client.post("/api/jobs", json={"jd": "Need Python", "title": "A", "company": "X"})
    assert created.status_code == 200
    job_id = created.json()["id"]

    # Arun sees his job; Sam sees none and cannot fetch Arun's by id.
    assert len(arun_client.get("/api/jobs").json()) == 1
    assert sam_client.get("/api/jobs").json() == []
    assert sam_client.get(f"/api/jobs/{job_id}").status_code == 404
    assert sam_client.post(f"/api/jobs/{job_id}/tailor").status_code == 404


def test_profiles_are_private_per_user(fake_llm):
    arun_client, _ = _signup("arun")
    sam_client, _ = _signup("sam")

    arun_client.post(
        "/api/profile",
        json={"basics": {"name": "Arun", "email": "a@x.com", "headline": "PM"},
              "experience": [], "projects": [], "skills": [], "facts": []},
    )
    assert arun_client.get("/api/profile").json()["basics"]["name"] == "Arun"
    # Sam never saved one -> empty profile, not Arun's.
    assert sam_client.get("/api/profile").json()["basics"]["name"] == ""


def test_routes_require_login(fake_llm):
    anon = TestClient(app)
    assert anon.get("/api/jobs").status_code == 401
    assert anon.get("/api/profile").status_code == 401
    assert anon.get("/api/graph").status_code == 401
    assert anon.get("/api/workgraph").status_code == 401
