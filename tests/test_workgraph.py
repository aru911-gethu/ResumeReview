"""Work graph store: offline, temp data dir."""

import networkx as nx
import pytest

from forge_resume import workgraph as wg
from forge_resume.config import settings


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


def _build():
    g = wg.load()
    wid = wg.add_work(g, "Payments Migration", "led")
    wg.add_fact(g, wid, "outcome", "Cut latency 40%")
    wg.add_fact(g, wid, "metric", "p99 120ms to 70ms", source="Grafana dashboard")
    wg.add_fact(g, wid, "stakeholder", "CFO Jane Doe")
    return g, wid


def _node_of_kind(g, kind):
    return next(n for n, data in g.nodes(data=True) if data.get("kind") == kind)


def test_load_empty_returns_only_me(tmp_data_dir):
    g = wg.load()
    assert isinstance(g, nx.DiGraph)
    assert g.is_directed()
    assert list(g.nodes) == [wg.ME]
    assert g.nodes[wg.ME]["kind"] == "me"
    assert list(g.edges) == []


def test_add_work_records_role_on_me_edge(tmp_data_dir):
    g = wg.load()
    wid = wg.add_work(g, "Payments Migration", "led")
    assert wid == "payments-migration"
    assert g.edges[wg.ME, wid]["rel"] == "led"
    assert g.nodes[wid]["kind"] == "work"
    assert wg.works(g) == [{"id": wid, "title": "Payments Migration", "role": "led"}]


def test_save_load_round_trip(tmp_data_dir):
    g, _ = _build()
    wg.save(g)
    assert (tmp_data_dir / "work_graph_default.json").exists()

    loaded = wg.load()
    assert set(loaded.nodes) == set(g.nodes)
    assert dict(loaded.nodes(data=True)) == dict(g.nodes(data=True))
    assert {(u, v): d for u, v, d in loaded.edges(data=True)} == {
        (u, v): d for u, v, d in g.edges(data=True)
    }
    assert loaded.edges[wg.ME, "payments-migration"]["rel"] == "led"
    stakeholder = _node_of_kind(loaded, "stakeholder")
    outcome = _node_of_kind(loaded, "outcome")
    assert loaded.nodes[stakeholder]["private"] is True
    assert loaded.nodes[outcome]["private"] is False


def test_evidence_excludes_private(tmp_data_dir):
    g, _ = _build()
    texts = wg.evidence(g)
    assert "Cut latency 40%" in texts
    assert "p99 120ms to 70ms" in texts
    assert "CFO Jane Doe" not in texts
    assert "Grafana dashboard" not in texts


def test_evidence_include_private(tmp_data_dir):
    g, _ = _build()
    texts = wg.evidence(g, include_private=True)
    assert len(texts) == 3
    assert "CFO Jane Doe" in texts


def test_summary_counts(tmp_data_dir):
    g, _ = _build()
    assert wg.summary(g) == {
        "me": 1,
        "work": 1,
        "outcome": 1,
        "metric": 1,
        "stakeholder": 1,
        "source": 1,
    }


def test_metric_source_edge(tmp_data_dir):
    g, _ = _build()
    metric = _node_of_kind(g, "metric")
    (source,) = list(g.successors(metric))
    assert g.nodes[source]["kind"] == "source"
    assert g.nodes[source]["text"] == "Grafana dashboard"


def test_invalid_role_raises(tmp_data_dir):
    g = wg.load()
    with pytest.raises(ValueError):
        wg.add_work(g, "X", "boss")


def test_invalid_kind_raises(tmp_data_dir):
    g = wg.load()
    wid = wg.add_work(g, "X", "built")
    with pytest.raises(ValueError):
        wg.add_fact(g, wid, "gossip", "t")
    with pytest.raises(ValueError):
        wg.add_fact(g, "nope", "outcome", "t")
