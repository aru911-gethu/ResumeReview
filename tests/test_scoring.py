"""Stage 3 scoring: fit_percent is pure and deterministic; score_fit with the LLM monkeypatched. Offline, no network."""

import pytest
from pydantic import ValidationError

from forge_resume import scoring
from forge_resume.ingest import Requirement
from forge_resume.profile import Profile
from forge_resume.scoring import Answers, RequirementAnswer


def _reqs():
    return [
        Requirement(n=1, text="5+ years of Python", kind="must"),
        Requirement(n=2, text="FastAPI", kind="must"),
        Requirement(n=3, text="SQL", kind="must"),
        Requirement(n=4, text="Docker", kind="nice"),
        Requirement(n=5, text="Kubernetes", kind="nice"),
    ]


def _answers(covered_ns, work=3, education=3, seniority="match", location="yes"):
    return Answers(
        requirements=[
            RequirementAnswer(
                n=n,
                covered=n in covered_ns,
                evidence="x" if n in covered_ns else "",
                skill="s",
            )
            for n in range(1, 6)
        ],
        work=work,
        education=education,
        seniority_fit=seniority,
        location_fit=location,
    )


def test_all_musts_covered_high():
    score = scoring.fit_percent(_answers({1, 2, 3, 4, 5}), _reqs())

    assert score >= 80


def test_musts_uncovered_low():
    weak = _answers({4, 5}, work=0, education=0, seniority="under", location="no")
    strong = _answers({1, 2, 3, 4, 5})

    assert scoring.fit_percent(weak, _reqs()) <= 30
    assert scoring.fit_percent(weak, _reqs()) < scoring.fit_percent(strong, _reqs())


def test_deterministic():
    answers = _answers({1, 3, 4})

    first = scoring.fit_percent(answers, _reqs())
    second = scoring.fit_percent(answers, _reqs())

    assert first == second
    assert isinstance(first, int)


def test_uncovered_must_worse_than_uncovered_nice():
    reqs = [
        Requirement(n=1, text="must one", kind="must"),
        Requirement(n=2, text="nice two", kind="nice"),
        Requirement(n=3, text="must three", kind="must"),
    ]

    def answers_covering(covered_ns):
        return Answers(
            requirements=[
                RequirementAnswer(n=n, covered=n in covered_ns, evidence="", skill="s")
                for n in (1, 2, 3)
            ],
            work=2,
            education=2,
            seniority_fit="match",
            location_fit="maybe",
        )

    score_a = scoring.fit_percent(answers_covering({2, 3}), reqs)
    score_b = scoring.fit_percent(answers_covering({1, 3}), reqs)

    assert score_a < score_b


def test_clamps_to_0_and_100():
    best = _answers({1, 2, 3, 4, 5})
    worst = _answers(set(), work=0, education=0, seniority="under", location="no")

    assert scoring.fit_percent(best, _reqs()) == 100
    assert scoring.fit_percent(worst, _reqs()) == 0

    with_unknown = best.model_copy(
        update={
            "requirements": best.requirements
            + [RequirementAnswer(n=99, covered=True, evidence="x", skill="s")]
        }
    )
    assert scoring.fit_percent(with_unknown, _reqs()) == 100

    missing = Answers(
        requirements=[],
        work=0,
        education=0,
        seniority_fit="under",
        location_fit="no",
    )
    assert scoring.fit_percent(missing, _reqs()) == scoring.fit_percent(worst, _reqs())
    assert 0 <= scoring.fit_percent(missing, _reqs()) <= 100


def test_score_fit_uses_llm_call_json(monkeypatch):
    profile = Profile(skills=["Python", "FastAPI"])
    canned = _answers({1, 2, 3, 4, 5})
    recorded = {}

    def fake(system, user, schema_model):
        recorded["system"] = system
        recorded["user"] = user
        recorded["schema_model"] = schema_model
        return canned

    monkeypatch.setattr("forge_resume.llm.call_json", fake)

    result = scoring.score_fit(profile, _reqs())

    assert result is canned
    assert recorded["schema_model"] is scoring.Answers
    assert recorded["system"] == scoring.SYSTEM_PROMPT
    assert "<profile>" in recorded["user"]
    assert "<requirements>" in recorded["user"]
    assert "5+ years of Python" in recorded["user"]
    assert "FastAPI" in recorded["user"]
    assert "1. [must] 5+ years of Python" in recorded["user"]


def test_answers_rejects_work_above_3():
    with pytest.raises(ValidationError):
        Answers(
            requirements=[],
            work=4,
            education=0,
            seniority_fit="match",
            location_fit="yes",
        )
