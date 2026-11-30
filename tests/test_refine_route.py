"""Stage 6 refine and manual-edit routes via TestClient. Offline, temp data dir, fake LLM."""

import pytest
from fastapi.testclient import TestClient

from forge_resume.config import settings
from forge_resume.ingest import Requirement, RequirementList
from forge_resume.main import app
from forge_resume.refine import ProposedEdit, RefineAnswer
from forge_resume.scoring import Answers, RequirementAnswer
from forge_resume.tailor import TailoredBullet, TailoredEntry, TailoredResume, TailoredSummary

PROFILE = {
    "basics": {"name": "Ada", "email": "ada@example.com", "headline": "Python developer"},
    "experience": [
        {
            "role": "Engineer",
            "company": "Acme",
            "start_date": "2021-01",
            "end_date": "Present",
            "bullets": ["Built Python APIs"],
        }
    ],
    "projects": [],
    "skills": ["Python"],
    "facts": [],
}

EDIT_TEXT = "Python developer building APIs at Acme"

EDIT = RefineAnswer(
    reply="Made it punchier.",
    edits=[ProposedEdit(unit_id="summary", text=EDIT_TEXT, serves=[1])],
    declined=False,
)
DECLINED = RefineAnswer(reply="I need a fact the profile lacks.", edits=[], declined=True)

# The refine answer the fake LLM returns; each test may switch it.
REFINE = {}


@pytest.fixture(autouse=True)
def default_refine_answer():
    REFINE["answer"] = EDIT


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


@pytest.fixture
def fake_llm(monkeypatch):
    def fake(system, user, schema_model):
        if schema_model is RequirementList:
            return RequirementList(
                requirements=[
                    Requirement(n=1, text="Python", kind="must"),
                    Requirement(n=2, text="Docker", kind="nice"),
                ]
            )
        if schema_model is Answers:
            return Answers(
                requirements=[
                    RequirementAnswer(n=1, covered=True, evidence="Built Python APIs", skill="Python"),
                    RequirementAnswer(n=2, covered=False, evidence="", skill="Docker"),
                ],
                work=2,
                education=1,
                seniority_fit="match",
                location_fit="yes",
            )
        if schema_model is TailoredResume:
            return TailoredResume(
                summary=TailoredSummary(text="Python developer", serves=[1]),
                experience=[
                    TailoredEntry(
                        index=0,
                        bullets=[TailoredBullet(text="Built Python APIs", serves=[1])],
                    )
                ],
                skills=["Python"],
            )
        if schema_model is RefineAnswer:
            return REFINE["answer"]
        raise AssertionError(f"unexpected schema {schema_model}")

    monkeypatch.setattr("forge_resume.llm.call_json", fake)


@pytest.fixture
def client(tmp_data_dir, fake_llm):
    client = TestClient(app)
    resp = client.post("/api/profile", json=PROFILE)
    assert resp.status_code == 200
    return client


def tailored(client):
    client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"})
    resp = client.post("/api/jobs/1/tailor")
    assert resp.status_code == 200
    return resp.json()


def summary_text(units):
    return next(u["text"] for u in units if u["id"] == "summary")


def test_refine_applies_edit(client):
    units = tailored(client)
    old = summary_text(units)

    resp = client.post(
        "/api/jobs/1/refine",
        json={"request": "make summary punchier", "history": [{"role": "user", "content": "hi"}]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reply"] == "Made it punchier."
    assert body["declined"] is False
    assert body["edits"] == [{"unit_id": "summary", "previous_text": old, "new_text": EDIT_TEXT}]
    assert summary_text(body["units"]) == EDIT_TEXT

    saved = client.get("/api/jobs/1").json()
    assert summary_text(saved["units"]) == EDIT_TEXT


def test_unit_restores_previous_text(client):
    units = tailored(client)
    old = summary_text(units)
    client.post("/api/jobs/1/refine", json={"request": "make summary punchier"})

    resp = client.post("/api/jobs/1/unit", json={"unit_id": "summary", "text": old})
    assert resp.status_code == 200
    restored = resp.json()
    assert restored["text"] == old
    assert restored["id"] == "summary"

    saved = client.get("/api/jobs/1").json()
    assert summary_text(saved["units"]) == old


def test_declined_refine_leaves_units_unchanged(client):
    tailored(client)
    before = client.get("/api/jobs/1").json()["units"]
    REFINE["answer"] = DECLINED

    resp = client.post("/api/jobs/1/refine", json={"request": "claim a PhD"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["declined"] is True
    assert body["reply"] == "I need a fact the profile lacks."
    assert body["edits"] == []

    assert client.get("/api/jobs/1").json()["units"] == before


def test_missing_job_and_bad_state(client):
    assert client.post("/api/jobs/999/refine", json={"request": "x"}).status_code == 404
    assert client.post("/api/jobs/999/unit", json={"unit_id": "summary", "text": "x"}).status_code == 404

    client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"})
    assert client.post("/api/jobs/1/refine", json={"request": "x"}).status_code == 400


def test_unit_unknown_id_404(client):
    tailored(client)
    resp = client.post("/api/jobs/1/unit", json={"unit_id": "nope", "text": "x"})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "unit not found"


def test_unit_flags_invented_number(client):
    tailored(client)
    resp = client.post(
        "/api/jobs/1/unit",
        json={"unit_id": "summary", "text": "Python developer who improved speed by 42%"},
    )
    assert resp.status_code == 200
    unverified = resp.json()["unverified"]
    assert unverified
    assert any("42" in item for item in unverified)

    saved = client.get("/api/jobs/1").json()
    saved_summary = next(u for u in saved["units"] if u["id"] == "summary")
    assert any("42" in item for item in saved_summary["unverified"])


def test_legacy_finalize_blocks_unapproved_fabricated_unit(client):
    tailored(client)
    edited = client.post(
        "/api/jobs/1/unit",
        json={"unit_id": "summary", "text": "Improved performance by 999%"},
    )
    assert edited.status_code == 200
    assert edited.json()["unverified"]
    response = client.post("/api/jobs/1/finalize")
    assert response.status_code == 409
    assert response.json()["detail"].startswith("legacy_finalize_disabled")
    assert response.headers["content-type"].startswith("application/json")
