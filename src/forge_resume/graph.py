"""Stage 7: skills graph across scored jobs; pure code, no LLM."""

from __future__ import annotations

import networkx as nx

from forge_resume import ingest, scoring


def _norm(skill: str) -> str:
    return " ".join(skill.split()).casefold()


def build_graph(scored_jobs: list[tuple[list[ingest.Requirement], scoring.Answers]]) -> nx.Graph:
    graph = nx.Graph()
    for i, (requirements, answers) in enumerate(scored_jobs):
        job = f"job:{i}"
        graph.add_node(job, kind="job", bipartite=0)
        kind_by_n = {r.n: r.kind for r in requirements}
        for a in answers.requirements:
            name = _norm(a.skill)
            if not name:
                continue
            skill = f"skill:{name}"
            if not graph.has_node(skill):
                graph.add_node(skill, kind="skill", bipartite=1, name=name)
            must = kind_by_n.get(a.n) == "must"
            covered = a.covered
            if graph.has_edge(job, skill):
                # The same skill appeared twice in one job: keep the strongest reading.
                old = graph.edges[job, skill]
                must = old["must"] or must
                covered = old["covered"] or covered
            graph.add_edge(job, skill, must=must, covered=covered)
    return graph


def _skill_nodes(graph: nx.Graph) -> list[str]:
    return sorted(n for n, data in graph.nodes(data=True) if data["kind"] == "skill")


def _job_edges(graph: nx.Graph, skill: str) -> list[dict]:
    return [graph.edges[skill, job] for job in graph.neighbors(skill)]


def _job_has_strength(graph: nx.Graph, job: str) -> bool:
    return any(data["covered"] for _, _, data in graph.edges(job, data=True))


def best_at(graph: nx.Graph) -> list[dict]:
    rows = []
    for node in _skill_nodes(graph):
        edges = _job_edges(graph, node)
        jobs = sum(1 for e in edges if e["covered"])
        if jobs == 0:
            continue
        rows.append({"skill": graph.nodes[node]["name"], "jobs": jobs, "demand": len(edges)})
    return sorted(rows, key=lambda r: (-r["jobs"], -r["demand"], r["skill"]))


def gaps(graph: nx.Graph) -> list[dict]:
    rows = []
    for node in _skill_nodes(graph):
        edges = _job_edges(graph, node)
        if any(e["covered"] for e in edges):
            continue
        rows.append(
            {
                "skill": graph.nodes[node]["name"],
                "jobs": len(edges),
                "demand": len(edges),
                "must": any(e["must"] for e in edges),
            }
        )
    return sorted(rows, key=lambda r: (not r["must"], -r["jobs"], r["skill"]))


def learn_next(graph: nx.Graph) -> list[dict]:
    rows = []
    for node in _skill_nodes(graph):
        edges = _job_edges(graph, node)
        if any(e["covered"] for e in edges):
            continue
        # Bipartite co-occurrence: count this skill's jobs that also hold a covered skill.
        jobs = sum(1 for job in graph.neighbors(node) if _job_has_strength(graph, job))
        if jobs == 0:
            continue
        rows.append({"skill": graph.nodes[node]["name"], "jobs": jobs, "demand": len(edges)})
    return sorted(rows, key=lambda r: (-r["jobs"], -r["demand"], r["skill"]))
