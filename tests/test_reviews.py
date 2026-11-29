"""Imported reviews: list/get, path-traversal guard, and the LLM-backed suggest endpoint (mocked)."""

import json

import pytest
from fastapi.testclient import TestClient

from forge_resume import reviews
from forge_resume.config import settings
from forge_resume.main import app

REVIEW = {
    "job": {"id": "acme-pm", "company": "Acme", "title": "PM", "role": "PM", "jd": "We need a PM."},
    "profile": {"base": "ARUN NAKKEERAN\nPROFESSIONAL SUMMARY\n• Did a thing.", "lens": "PM"},
    "review": {
        "meta": {"before": 7.0, "now": 7.5, "cap": 9.0, "ceiling": "x"},
        "items": [
            {"l": "Summary bullet", "find": "• Did a thing.", "b": "• Did a thing.", "bs": 7.0,
             "a": "• Did a measurable thing.", "as": 8.5, "why": "stronger", "q": "How measurable?"},
        ],
    },
    "decisions": None,
}


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    d = tmp_path / "reviews" / "1"
    d.mkdir(parents=True)
    (d / "acme-pm.json").write_text(json.dumps(REVIEW), encoding="utf-8")
    return tmp_path


def test_list_and_get(tmp_data_dir):
    client = TestClient(app)
    lst = client.get("/api/reviews").json()
    assert len(lst) == 1
    assert lst[0] == {"id": "acme-pm", "company": "Acme", "title": "PM", "role": "PM",
                      "before": 7.0, "now": 7.5, "cap": 9.0, "lines": 1}
    full = client.get("/api/reviews/acme-pm")
    assert full.status_code == 200
    assert full.json()["review"]["items"][0]["a"] == "• Did a measurable thing."


def test_missing_and_traversal(tmp_data_dir):
    client = TestClient(app)
    assert client.get("/api/reviews/nope").status_code == 404
    assert client.get("/api/reviews/..%2f..%2fetc").status_code in (400, 404)


def test_save_decision(tmp_data_dir):
    client = TestClient(app)
    r = client.post("/api/reviews/acme-pm/decision", json={"decisions": {"choices": {"0": "a"}}})
    assert r.status_code == 200
    assert reviews.get_review(1, "acme-pm")["decisions"]["choices"]["0"] == "a"


def test_suggest_more(tmp_data_dir, monkeypatch):
    monkeypatch.setattr(reviews.llm, "call_json",
                        lambda system, user, schema: reviews.LineVersions(versions=["• Did it twice.", "• Did it well."]))
    client = TestClient(app)
    r = client.post("/api/reviews/acme-pm/suggest", json={"index": 0, "mode": "more"})
    assert r.status_code == 200
    assert r.json()["versions"] == ["• Did it twice.", "• Did it well."]


def test_suggest_answer_passes_answer(tmp_data_dir, monkeypatch):
    seen = {}

    def fake(system, user, schema):
        seen["user"] = user
        return reviews.LineVersions(versions=["• Did a thing, saving 5 hours."])

    monkeypatch.setattr(reviews.llm, "call_json", fake)
    client = TestClient(app)
    r = client.post("/api/reviews/acme-pm/suggest", json={"index": 0, "mode": "answer", "answer": "saved 5 hours"})
    assert r.status_code == 200
    assert "saved 5 hours" in seen["user"]


def test_suggest_no_model_is_400(tmp_data_dir, monkeypatch):
    def boom(system, user, schema):
        raise RuntimeError("ANTHROPIC_API_KEY is not set")

    monkeypatch.setattr(reviews.llm, "call_json", boom)
    client = TestClient(app)
    r = client.post("/api/reviews/acme-pm/suggest", json={"index": 0, "mode": "more"})
    assert r.status_code == 400
