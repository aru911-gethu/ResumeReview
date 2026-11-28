"""Stage 10a extras: echo check and upskill plan. Offline, no LLM."""

import pytest
from fastapi.testclient import TestClient

from forge_resume import echo, graph, upskill
from forge_resume import jobs as jobs_mod
from forge_resume.config import settings
from forge_resume.ingest import Requirement, RequirementList
from forge_resume.main import app
from forge_resume.scoring import Answers, RequirementAnswer
from forge_resume.tailor import Unit


def _ans(items):
    return Answers(
        requirements=[RequirementAnswer(n=n, covered=covered, evidence="", skill=skill) for n, skill, covered in items],
        work=0,
        education=0,
        seniority_fit="match",
        location_fit="yes",
    )


def _req(n, kind):
    return Requirement(n=n, text=f"req {n}", kind=kind)


def test_echo_flags_shared_long_word():
    result = echo.echo_check("Worked with stakeholders daily", "Partner with stakeholders")
    assert result == ["stakeholders"]


def test_echo_ignores_stoplist_word():
    assert "experience" in echo.STOPLIST
    result = echo.echo_check("Five years of experience", "Seeking experience in analytics")
    assert result == []


def test_echo_ignores_short_and_one_sided_words():
    result = echo.echo_check("Built data pipelines", "data kubernetes")
    assert result == []


def test_echo_unique_first_seen_order():
    result = echo.echo_check(
        "Stakeholders alignment roadmap stakeholders",
        "roadmap alignment stakeholders",
    )
    assert result == ["stakeholders", "alignment", "roadmap"]


def test_upskill_plan_returns_gaps_and_learn_next():
    jobs = [
        ([_req(1, "must"), _req(2, "must")], _ans([(1, "python", True), (2, "kubernetes", False)])),
        ([_req(1, "must"), _req(2, "must")], _ans([(1, "python", True), (2, "kubernetes", False)])),
    ]
    plan = upskill.upskill_plan(jobs)
    assert isinstance(plan["gaps"], list)
    assert isinstance(plan["learn_next"], list)
    assert "kubernetes" in [r["skill"] for r in plan["gaps"]]
    assert "kubernetes" in [r["skill"] for r in plan["learn_next"]]
    g = graph.build_graph(jobs)
    assert plan == {"gaps": graph.gaps(g), "learn_next": graph.learn_next(g)}


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


@pytest.fixture
def client(tmp_data_dir, monkeypatch):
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
    return TestClient(app)


def test_echo_route_returns_shared_word(client):
    job = jobs_mod.create_job("We need stakeholders who love Python", "Backend", "Acme")
    jobs_mod.save_units(job.id, [Unit(id="s1", label="Summary", text="Aligned stakeholders weekly")])
    resp = client.get(f"/api/jobs/{job.id}/echo")
    assert resp.status_code == 200
    assert resp.json() == ["stakeholders"]


def test_echo_route_no_units_empty(client):
    job = jobs_mod.create_job("We need stakeholders who love Python", "Backend", "Acme")
    resp = client.get(f"/api/jobs/{job.id}/echo")
    assert resp.status_code == 200
    assert resp.json() == []


def test_echo_route_missing_job_404(client):
    resp = client.get("/api/jobs/999/echo")
    assert resp.status_code == 404


def test_upskill_route_keys(client):
    jobs_mod.create_job("We need Python", "Backend", "Acme")
    resp = client.get("/api/upskill")
    assert resp.status_code == 200
    body = resp.json()
    assert "gaps" in body and "learn_next" in body
    assert isinstance(body["gaps"], list)
    assert isinstance(body["learn_next"], list)
