"""Work graph: the career evidence store beneath the resume. Pure code, no LLM, no network.

A networkx DiGraph persisted as node_link JSON at settings.data_dir/'work_graph.json'; the path
is read at call time so tests can redirect it. Edges: ME -> work (rel=role), work -> fact,
fact -> source. Stakeholder facts are private by default and never appear in evidence() unless
include_private is True.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

import networkx as nx

from forge_resume.config import settings

ME = "me"
ROLES = {"led", "built", "co-led", "supported"}
FACT_KINDS = {"outcome", "stakeholder", "skill", "metric", "decision"}


def _path(user_id: int | str = "default") -> Path:
    # One work-graph file per user, so each person's evidence stays separate.
    return settings.data_dir / f"work_graph_{user_id}.json"


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "work"


def _new_id(g: nx.DiGraph, prefix: str) -> str:
    while True:
        node_id = f"{prefix}-{uuid.uuid4().hex[:8]}"
        if node_id not in g:
            return node_id


def load(user_id: int | str = "default") -> nx.DiGraph:
    path = _path(user_id)
    if not path.exists():
        g = nx.DiGraph()
        g.add_node(ME, kind="me")
        return g
    data = json.loads(path.read_text(encoding="utf-8"))
    return nx.node_link_graph(data, directed=True, multigraph=False, edges="edges")


def save(g: nx.DiGraph, user_id: int | str = "default") -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    _path(user_id).write_text(
        json.dumps(nx.node_link_data(g, edges="edges"), indent=2), encoding="utf-8"
    )


def add_work(g: nx.DiGraph, title: str, role: str) -> str:
    if role not in ROLES:
        raise ValueError(f"role must be one of {sorted(ROLES)}, got {role!r}")
    if ME not in g:
        g.add_node(ME, kind="me")
    wid = _slug(title)
    g.add_node(wid, kind="work", title=title)
    g.add_edge(ME, wid, rel=role)
    return wid


def add_fact(
    g: nx.DiGraph,
    work_id: str,
    kind: str,
    text: str,
    private: bool | None = None,
    source: str = "",
) -> str:
    if kind not in FACT_KINDS:
        raise ValueError(f"kind must be one of {sorted(FACT_KINDS)}, got {kind!r}")
    if work_id not in g or g.nodes[work_id].get("kind") != "work":
        raise ValueError(f"{work_id!r} is not a work node")
    if private is None:
        private = kind == "stakeholder"
    fid = _new_id(g, kind)
    g.add_node(fid, kind=kind, text=text, private=bool(private))
    g.add_edge(work_id, fid)
    if source:
        sid = _new_id(g, "source")
        g.add_node(sid, kind="source", text=source)
        g.add_edge(fid, sid)
    return fid


def evidence(g: nx.DiGraph, include_private: bool = False) -> list[str]:
    texts = []
    for _, data in g.nodes(data=True):
        if data.get("kind") not in FACT_KINDS:
            continue
        if include_private or data.get("private") is False:
            texts.append(data["text"])
    return texts


def works(g: nx.DiGraph) -> list[dict]:
    return [
        {
            "id": n,
            "title": data["title"],
            "role": g.edges[ME, n]["rel"] if g.has_edge(ME, n) else "",
        }
        for n, data in g.nodes(data=True)
        if data.get("kind") == "work"
    ]


def summary(g: nx.DiGraph) -> dict[str, int]:
    counts: dict[str, int] = {}
    for _, data in g.nodes(data=True):
        kind = data.get("kind")
        if kind is None:
            continue
        counts[kind] = counts.get(kind, 0) + 1
    return counts
