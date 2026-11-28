"""Guard-level evidence test: extra_facts supports numbers the profile lacks. Offline."""

from forge_resume import llm, workgraph
from forge_resume.guard import fact_sources, unverified_facts
from forge_resume.ingest import Requirement
from forge_resume.profile import Basics, Experience, Profile
from forge_resume.refine import ProposedEdit, RefineAnswer, refine
from forge_resume.tailor import TailoredBullet, TailoredEntry, TailoredResume, Unit, tailor


def _profile():
    return Profile(
        basics=Basics(name="Jane Doe", headline="Backend engineer"),
        experience=[
            Experience(
                role="Engineer",
                company="Acme",
                start_date="2021-03",
                bullets=["Built APIs"],
            )
        ],
        skills=["Python"],
    )


def test_extra_facts_support_a_number():
    profile = _profile()
    without = fact_sources(profile)
    assert "37%" in unverified_facts("Cut costs 37%", without)
    with_extra = fact_sources(profile, extra_facts=["Cut cloud costs by 37%"])
    assert unverified_facts("Cut costs 37%", with_extra) == []


def test_no_extra_facts_same_as_default():
    profile = _profile()
    base = fact_sources(profile)
    same = fact_sources(profile, "", None)
    assert same.words == base.words
    assert same.numbers == base.numbers


def _run(monkeypatch):
    captured = {}

    def fake(system, user, schema_model):
        captured["system"] = system
        captured["user"] = user
        return TailoredResume(
            experience=[
                TailoredEntry(
                    index=0,
                    bullets=[TailoredBullet(text="Cut latency 42% for APIs", serves=[1])],
                )
            ]
        )

    monkeypatch.setattr(llm, "call_json", fake)
    units = tailor(_profile(), [Requirement(n=1, text="Python", kind="must")])
    return units, captured


def test_work_graph_fact_backs_number(monkeypatch):
    g = workgraph.load()
    w = workgraph.add_work(g, "API speedup", "led")
    workgraph.add_fact(g, w, "outcome", "Reduced API latency by 42% after caching", private=False)
    workgraph.save(g)

    units, captured = _run(monkeypatch)

    exp0 = next(u for u in units if u.id == "exp-0")
    assert "42%" not in exp0.unverified
    assert "Reduced API latency by 42% after caching" in captured["user"]
    assert "<evidence>" in captured["user"]
    assert "Additional verified facts the candidate may use" in captured["user"]
    assert "<evidence>" in captured["system"]


def test_empty_work_graph_flags_number(monkeypatch):
    units, captured = _run(monkeypatch)

    exp0 = next(u for u in units if u.id == "exp-0")
    assert "42%" in exp0.unverified
    assert "<evidence>" not in captured["user"]


def test_private_stakeholder_fact_excluded(monkeypatch):
    g = workgraph.load()
    w = workgraph.add_work(g, "API speedup", "led")
    workgraph.add_fact(g, w, "outcome", "Reduced API latency by 42% after caching", private=False)
    workgraph.add_fact(g, w, "stakeholder", "Reported to CFO Jane Roe")
    workgraph.save(g)

    assert "Reported to CFO Jane Roe" not in workgraph.evidence(workgraph.load())

    _, captured = _run(monkeypatch)

    assert "Jane Roe" not in captured["user"]
    assert "<evidence>" in captured["user"]


def _refine(monkeypatch):
    def fake(system, user, schema_model):
        return RefineAnswer(
            reply="ok",
            edits=[ProposedEdit(unit_id="exp-0", text="Cut API latency 42% with caching", serves=[1])],
        )

    monkeypatch.setattr(llm, "call_json", fake)
    units = [Unit(id="exp-0", label="Engineer at Acme", text="Built APIs")]
    return refine(units, [Requirement(n=1, text="Python", kind="must")], _profile(), "make it stronger")


def test_refine_work_graph_fact_backs_number(monkeypatch):
    g = workgraph.load()
    w = workgraph.add_work(g, "API speedup", "led")
    workgraph.add_fact(g, w, "outcome", "Reduced API latency by 42% after caching", private=False)
    workgraph.save(g)

    result = _refine(monkeypatch)

    assert len(result.edits) == 1
    assert "42%" not in result.edits[0].unverified


def test_refine_empty_work_graph_flags_number(monkeypatch):
    result = _refine(monkeypatch)

    assert len(result.edits) == 1
    assert "42%" in result.edits[0].unverified
