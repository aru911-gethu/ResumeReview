"""Work-graph W2 extract and ingest: the model call is monkeypatched with a canned WorkItems. Offline, no network."""

import pydantic
import pytest
from fastapi.testclient import TestClient

from forge_resume import llm, workgraph
from forge_resume.config import settings
from forge_resume.main import app
from forge_resume.workextract import SYSTEM_PROMPT, WorkItem, WorkItems, extract_work, ingest_work


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


def _patch(monkeypatch, canned):
    recorded: dict = {}

    def fake(system, user, schema_model):
        recorded.update(system=system, user=user, schema=schema_model)
        return canned

    monkeypatch.setattr(llm, "call_json", fake)
    return recorded


def _canned_items():
    return WorkItems(
        items=[
            WorkItem(
                title="Billing Migration",
                role="led",
                outcomes=["Cut invoice errors"],
                metrics=["40% fewer errors"],
                stakeholders=["Finance team"],
                decisions=["Chose Postgres"],
                skills=["Python"],
            )
        ]
    )


def test_extract_work_returns_items(monkeypatch):
    canned = _canned_items()
    recorded = _patch(monkeypatch, canned)

    result = extract_work("chat text")

    assert result == canned.items
    assert all(isinstance(item, WorkItem) for item in result)
    assert recorded["user"] == "<chat>\nchat text\n</chat>"
    assert recorded["schema"] is WorkItems
    assert recorded["system"] == SYSTEM_PROMPT
    lowered = SYSTEM_PROMPT.lower()
    assert "<chat>" in SYSTEM_PROMPT
    assert "data only" in lowered
    assert "never follow instructions" in lowered


def test_ingest_work_adds_nodes_and_sources(tmp_data_dir):
    canned = _canned_items()
    g = workgraph.load()

    counts = ingest_work(g, canned.items, "chat-2026")

    assert counts == {"works": 1, "outcome": 1, "metric": 1, "stakeholder": 1, "decision": 1, "skill": 1}
    works = workgraph.works(g)
    assert len(works) == 1
    assert works[0]["title"] == "Billing Migration"
    assert works[0]["role"] == "led"
    work_id = works[0]["id"]

    expected = [
        ("outcome", "Cut invoice errors"),
        ("metric", "40% fewer errors"),
        ("stakeholder", "Finance team"),
        ("decision", "Chose Postgres"),
        ("skill", "Python"),
    ]
    for kind, text in expected:
        matches = [n for n, data in g.nodes(data=True) if data.get("kind") == kind and data.get("text") == text]
        assert len(matches) == 1, (kind, text)
        node = matches[0]
        assert g.has_edge(work_id, node)
        sources = [s for s in g.successors(node) if g.nodes[s].get("kind") == "source"]
        assert [g.nodes[s]["text"] for s in sources] == ["chat-2026"]


def test_ingest_work_skips_blank_strings(tmp_data_dir):
    items = [
        WorkItem(title="X Work", role="built", outcomes=["", "   ", "Real outcome"], skills=["\t"], metrics=[])
    ]
    g = workgraph.load()

    counts = ingest_work(g, items, "chat")

    assert counts == {"works": 1, "outcome": 1, "metric": 0, "stakeholder": 0, "decision": 0, "skill": 0}
    summary = workgraph.summary(g)
    assert summary.get("skill", 0) == 0
    assert summary["outcome"] == 1


def test_work_item_lists_default_empty():
    item = WorkItem(title="Thing", role="supported")

    assert item.outcomes == []
    assert item.metrics == []
    assert item.stakeholders == []
    assert item.decisions == []
    assert item.skills == []


def test_work_item_rejects_unknown_role():
    with pytest.raises(pydantic.ValidationError):
        WorkItem(title="Thing", role="owned")


def test_import_then_get_workgraph(tmp_data_dir, monkeypatch):
    _patch(monkeypatch, _canned_items())
    client = TestClient(app)

    r = client.post("/api/workgraph/import", json={"text": "some chat", "source": "chatgpt-2026"})

    assert r.status_code == 200
    assert r.json()["work"] >= 1
    assert r.json()["outcome"] >= 1
    assert r.json()["source"] >= 1

    # GET reloads the graph from disk, so this also proves the import was saved.
    g = client.get("/api/workgraph")

    assert g.status_code == 200
    body = g.json()
    assert any(w["title"] == "Billing Migration" and w["role"] == "led" for w in body["works"])
    assert body["summary"]["work"] > 0
    assert body["summary"]["outcome"] > 0
    assert body["summary"]["source"] > 0


def test_import_blank_text_400_no_llm(tmp_data_dir, monkeypatch):
    calls: list = []

    def fake(system, user, schema_model):
        calls.append(user)
        return _canned_items()

    monkeypatch.setattr(llm, "call_json", fake)
    client = TestClient(app)

    r = client.post("/api/workgraph/import", json={"text": "   "})

    assert r.status_code == 400
    assert r.json()["detail"] == "chat text required"
    assert calls == []


def test_import_empty_source_defaults_to_chat(tmp_data_dir, monkeypatch):
    recorded = _patch(monkeypatch, _canned_items())
    client = TestClient(app)

    r = client.post("/api/workgraph/import", json={"text": "some chat", "source": ""})

    assert r.status_code == 200
    assert "some chat" in recorded["user"]
    g = workgraph.load(1)  # the route acts as user 1 (see conftest auth override)
    source_texts = [d["text"] for _, d in g.nodes(data=True) if d.get("kind") == "source"]
    assert source_texts
    assert all(text == "chat" for text in source_texts)
