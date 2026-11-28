"""Stage 8 web API: job, profile and graph routes via TestClient. Offline, temp data dir, no network."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import forge_resume.main
from forge_resume.config import settings
from forge_resume.ingest import Requirement, RequirementList
from forge_resume.main import app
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
        raise AssertionError(f"unexpected schema {schema_model}")

    monkeypatch.setattr("forge_resume.llm.call_json", fake)


@pytest.fixture
def client(tmp_data_dir, fake_llm):
    client = TestClient(app)
    resp = client.post("/api/profile", json=PROFILE)
    assert resp.status_code == 200
    return client


def test_create_job(client):
    resp = client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == 1
    assert isinstance(body["fit"], int)
    assert 0 <= body["fit"] <= 100
    assert body["title"] == "Backend"
    assert body["company"] == "Acme"


def test_list_jobs(client):
    created = client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"}).json()
    resp = client.get("/api/jobs")
    assert resp.status_code == 200
    listed = resp.json()
    assert len(listed) == 1
    assert listed[0] == {"id": 1, "title": "Backend", "company": "Acme", "fit": created["fit"]}
    assert set(listed[0]) == {"id", "title", "company", "fit"}


def test_get_job(client):
    client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"})
    resp = client.get("/api/jobs/1")
    assert resp.status_code == 200
    body = resp.json()
    assert "fit" in body
    assert len(body["requirements"]) > 0
    assert body["units"] == []


def test_tailor_job(client):
    client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"})
    resp = client.post("/api/jobs/1/tailor")
    assert resp.status_code == 200
    units = resp.json()
    assert len(units) > 0
    for unit in units:
        assert {"id", "label", "text", "serves", "unverified"} <= set(unit)
    assert any(unit["serves"] for unit in units)

    job = client.get("/api/jobs/1").json()
    assert job["units"] == units


def test_graph(client):
    client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"})
    resp = client.get("/api/graph")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"best_at", "gaps", "learn_next"}
    for key in ("best_at", "gaps", "learn_next"):
        assert isinstance(body[key], list)
    assert "python" in [item["skill"] for item in body["best_at"]]
    assert "docker" in [item["skill"] for item in body["gaps"]]


def test_missing_job_404(client):
    assert client.get("/api/jobs/999").status_code == 404
    assert client.post("/api/jobs/999/tailor").status_code == 404


def test_profile_round_trip(client):
    resp = client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json() == PROFILE


def test_profile_empty_when_none_saved(tmp_data_dir):
    resp = TestClient(app).get("/api/profile")
    assert resp.status_code == 200
    assert resp.json() == {
        "basics": {"name": "", "email": "", "headline": ""},
        "experience": [],
        "projects": [],
        "skills": [],
        "facts": [],
    }


def test_health_still_ok():
    resp = TestClient(app).get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "app": "forge_resume"}


WEB_DIR = Path(forge_resume.main.__file__).parent / "web"


def test_index_served():
    resp = TestClient(app).get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert 'id="nav"' in resp.text
    assert 'id="app"' in resp.text
    assert "/app.js" in resp.text


def test_app_js_served():
    resp = TestClient(app).get("/app.js")
    assert resp.status_code == 200
    assert "javascript" in resp.headers["content-type"]
    for element_id in (
        "jd",
        "title",
        "company",
        "add-btn",
        "job-list",
        "tailor-btn",
        "units",
        "reqs",
        "graph-best",
        "graph-gaps",
        "graph-learn",
        "refine-input",
        "refine-btn",
        "refine-reply",
        "refine-edits",
    ):
        assert element_id in resp.text
    assert "/api/jobs" in resp.text
    assert "/api/graph" in resp.text
    assert "/refine" in resp.text
    assert "/unit" in resp.text


def test_style_css_served():
    resp = TestClient(app).get("/style.css")
    assert resp.status_code == 200


def test_api_works_with_mount(client):
    assert client.get("/health").json() == {"status": "ok", "app": "forge_resume"}

    listed = client.get("/api/jobs")
    assert listed.status_code == 200
    assert listed.headers["content-type"].startswith("application/json")
    assert listed.json() == []

    client.post("/api/jobs", json={"jd": "We need Python", "title": "Backend", "company": "Acme"})
    assert client.get("/api/jobs/1").status_code == 200
    assert client.get("/api/graph").status_code == 200

    missing = client.get("/api/jobs/999")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/json")


def test_web_files_are_ascii():
    for name in ("index.html", "app.js"):
        text = (WEB_DIR / name).read_text(encoding="utf-8")
        text.encode("ascii")
