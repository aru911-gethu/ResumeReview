"""Work-graph gap questions: offline, temp data dir."""

import pytest
from fastapi.testclient import TestClient

from forge_resume import workgraph as wg
from forge_resume import workquestions as wq
from forge_resume.config import settings
from forge_resume.main import app


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


def _kinds(questions):
    return [q["kind"] for q in questions]


def test_no_facts_yields_four_questions(tmp_data_dir):
    g = wg.load()
    wid = wg.add_work(g, "Payments Migration", "led")
    questions = wq.gap_questions(g)
    assert _kinds(questions) == ["outcome", "metric", "stakeholder", "decision"]
    for q in questions:
        assert q["work_id"] == wid
        assert "Payments Migration" in q["question"]
        assert set(q) == {"work_id", "kind", "question"}


def test_skill_fact_does_not_satisfy(tmp_data_dir):
    g = wg.load()
    wid = wg.add_work(g, "Payments Migration", "led")
    wg.add_fact(g, wid, "skill", "Python")
    assert _kinds(wq.gap_questions(g)) == ["outcome", "metric", "stakeholder", "decision"]


def test_apply_answer_removes_that_question(tmp_data_dir):
    g = wg.load()
    wid = wg.add_work(g, "Payments Migration", "led")
    nid = wq.apply_answer(g, wid, "metric", "p99 120ms to 70ms")
    assert nid in g
    assert g.nodes[nid]["kind"] == "metric"
    assert g.nodes[nid]["text"] == "p99 120ms to 70ms"
    remaining = wq.gap_questions(g)
    assert _kinds(remaining) == ["outcome", "stakeholder", "decision"]
    assert len(remaining) == 3


def test_all_four_kinds_yield_none(tmp_data_dir):
    g = wg.load()
    wid = wg.add_work(g, "Payments Migration", "led")
    wg.add_fact(g, wid, "outcome", "Cut latency 40%")
    wg.add_fact(g, wid, "metric", "p99 120ms to 70ms")
    wg.add_fact(g, wid, "stakeholder", "CFO Jane Doe")
    wg.add_fact(g, wid, "decision", "Moved to a staged cutover")
    assert wq.gap_questions(g) == []


def test_empty_graph(tmp_data_dir):
    assert wq.gap_questions(wg.load()) == []


def test_apply_answer_bad_kind_raises(tmp_data_dir):
    g = wg.load()
    wid = wg.add_work(g, "Payments Migration", "led")
    with pytest.raises(ValueError):
        wq.apply_answer(g, wid, "bogus", "text")


@pytest.fixture
def client(tmp_data_dir):
    return TestClient(app)


def _seed(title="Payments Migration"):
    g = wg.load(1)  # the route acts as user 1 (see conftest auth override)
    wid = wg.add_work(g, title, "led")
    wg.save(g, 1)
    return wid


def _snapshot():
    g = wg.load(1)
    return wg.summary(g), set(g.nodes)


def test_route_get_questions(client):
    wid = _seed()
    r = client.get("/api/workgraph/questions")
    assert r.status_code == 200
    body = r.json()
    assert [q["kind"] for q in body] == ["outcome", "metric", "stakeholder", "decision"]
    assert len(body) == 4
    assert all(q["work_id"] == wid for q in body)


def test_route_answer_outcome_persists(client):
    wid = _seed()
    r = client.post(
        "/api/workgraph/answer",
        json={"work_id": wid, "kind": "outcome", "text": "  Cut latency 40%  "},
    )
    assert r.status_code == 200
    assert r.json()["outcome"] == 1
    facts = [d["text"] for _, d in wg.load(1).nodes(data=True) if d.get("kind") == "outcome"]
    assert facts == ["Cut latency 40%"]
    r = client.get("/api/workgraph/questions")
    assert [q["kind"] for q in r.json()] == ["metric", "stakeholder", "decision"]


def test_route_answer_unknown_work(client):
    wid = _seed()
    before = _snapshot()
    r = client.post(
        "/api/workgraph/answer",
        json={"work_id": "nope", "kind": "outcome", "text": "x"},
    )
    assert r.status_code == 400
    assert isinstance(r.json()["detail"], str) and r.json()["detail"]
    assert _snapshot() == before
    assert [q["kind"] for q in client.get("/api/workgraph/questions").json()] == [
        "outcome",
        "metric",
        "stakeholder",
        "decision",
    ]
    assert all(q["work_id"] == wid for q in client.get("/api/workgraph/questions").json())


def test_route_answer_bad_kind(client):
    wid = _seed()
    before = _snapshot()
    r = client.post(
        "/api/workgraph/answer",
        json={"work_id": wid, "kind": "bogus", "text": "x"},
    )
    assert r.status_code == 400
    assert _snapshot() == before
    assert len(client.get("/api/workgraph/questions").json()) == 4


def test_route_answer_blank_text(client):
    wid = _seed()
    before = _snapshot()
    r = client.post(
        "/api/workgraph/answer",
        json={"work_id": wid, "kind": "outcome", "text": "   "},
    )
    assert r.status_code == 400
    assert r.json()["detail"] == "answer text required"
    assert _snapshot() == before
    assert len(client.get("/api/workgraph/questions").json()) == 4
