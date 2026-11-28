"""Stage 7 skills graph: hand-built jobs, pure functions. Offline, no LLM."""

from forge_resume import graph
from forge_resume.ingest import Requirement
from forge_resume.scoring import Answers, RequirementAnswer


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


def _jobs():
    return [
        (
            [_req(1, "must"), _req(2, "must"), _req(3, "must")],
            _ans([(1, "python", True), (2, "SQL", True), (3, "kubernetes", False)]),
        ),
        (
            [_req(1, "must"), _req(2, "nice"), _req(3, "must")],
            _ans([(1, " Python ", True), (2, "sql", True), (3, "Kubernetes", False)]),
        ),
        (
            [_req(1, "must"), _req(2, "nice"), _req(3, "other")],
            _ans([(1, "python", True), (2, "golang", False), (3, "  ", False)]),
        ),
    ]


def test_best_at_python_first():
    rows = graph.best_at(graph.build_graph(_jobs()))
    assert rows[0]["skill"] == "python"
    assert rows[0]["jobs"] == 3
    skills = [r["skill"] for r in rows]
    assert "sql" in skills
    assert "kubernetes" not in skills
    assert "golang" not in skills


def test_gaps_must_before_nice():
    rows = graph.gaps(graph.build_graph(_jobs()))
    assert [r["skill"] for r in rows] == ["kubernetes", "golang"]
    assert rows[0]["must"] is True
    assert rows[0]["jobs"] == 2
    assert rows[1]["must"] is False
    skills = [r["skill"] for r in rows]
    assert "python" not in skills
    assert "sql" not in skills


def test_learn_next_beside_strength():
    rows = graph.learn_next(graph.build_graph(_jobs()))
    by_skill = {r["skill"]: r for r in rows}
    assert by_skill["kubernetes"]["jobs"] >= 2
    assert by_skill["golang"]["jobs"] == 1
    assert "python" not in by_skill
    assert "sql" not in by_skill


def test_empty_skill_creates_no_node():
    g = graph.build_graph(_jobs())
    skill_names = {data["name"] for _, data in g.nodes(data=True) if data["kind"] == "skill"}
    assert skill_names == {"python", "sql", "kubernetes", "golang"}
    assert all(name for name in skill_names)
    job_nodes = [n for n, data in g.nodes(data=True) if data["kind"] == "job"]
    skill_nodes = [n for n, data in g.nodes(data=True) if data["kind"] == "skill"]
    assert len(job_nodes) == 3
    assert len(skill_nodes) == 4


def test_case_and_spacing_merge():
    jobs = [
        ([_req(1, "must")], _ans([(1, "python", True)])),
        ([_req(1, "must")], _ans([(1, " Python ", True)])),
        ([_req(1, "must")], _ans([(1, "PYTHON", True)])),
    ]
    g = graph.build_graph(jobs)
    python_nodes = [n for n, data in g.nodes(data=True) if data["kind"] == "skill" and data["name"] == "python"]
    assert python_nodes == ["skill:python"]
    assert g.has_edge("job:1", "skill:python")


def test_deterministic():
    first = graph.build_graph(_jobs())
    second = graph.build_graph(_jobs())
    assert graph.best_at(first) == graph.best_at(second)
    assert graph.gaps(first) == graph.gaps(second)
    assert graph.learn_next(first) == graph.learn_next(second)


def test_edge_attributes():
    g = graph.build_graph(_jobs())
    assert g.edges["job:0", "skill:kubernetes"]["must"] is True
    assert g.edges["job:0", "skill:kubernetes"]["covered"] is False
    assert g.edges["job:2", "skill:golang"]["must"] is False
