"""Stage 8 job store: create, list, save units, read back. Offline, temp data dir, no network."""

import pytest

from forge_resume import jobs
from forge_resume.config import settings
from forge_resume.ingest import Requirement, RequirementList
from forge_resume.scoring import Answers, RequirementAnswer
from forge_resume.tailor import Unit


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
        raise AssertionError(f"unexpected schema {schema_model}")

    monkeypatch.setattr("forge_resume.llm.call_json", fake)


def test_create_get_round_trip(tmp_data_dir, fake_llm):
    job = jobs.create_job("We need Python", title="Backend", company="Acme")
    assert job.id == 1
    assert job.title == "Backend"
    assert job.company == "Acme"
    assert job.raw_jd == "We need Python"
    assert 0 <= job.fit <= 100
    assert [r.n for r in job.requirements] == [1, 2]
    assert job.units == []

    got = jobs.get_job(job.id)
    assert got == job
    assert got.answers.requirements[0].evidence == "Built Python APIs"


def test_list_jobs_in_id_order(tmp_data_dir, fake_llm):
    assert jobs.list_jobs() == []
    for title in ["a", "b", "c"]:
        jobs.create_job("We need Python", title=title)
    listed = jobs.list_jobs()
    assert [j.title for j in listed] == ["a", "b", "c"]
    assert [j.id for j in listed] == sorted(j.id for j in listed)


def test_save_units_persists(tmp_data_dir, fake_llm):
    job = jobs.create_job("We need Python")
    other = jobs.create_job("We need Docker")
    units = [
        Unit(id="summary", label="Summary", text="Python dev", serves=[1], unverified=["10x"]),
        Unit(id="exp-0-b0", label="Acme", text="Built APIs", serves=[1, 2]),
    ]
    updated = jobs.save_units(job.id, units)
    assert updated.units == units
    assert jobs.get_job(job.id).units == units
    assert jobs.get_job(other.id).units == []


def test_get_job_missing_returns_none(tmp_data_dir):
    assert jobs.get_job(999) is None
    assert jobs.save_units(999, []) is None


def test_all_scored_returns_stored_pairs(tmp_data_dir, fake_llm):
    assert jobs.all_scored() == []
    first = jobs.create_job("We need Python")
    second = jobs.create_job("We need Docker")
    pairs = jobs.all_scored()
    assert len(pairs) == 2
    for pair, job_id in zip(pairs, [first.id, second.id]):
        reqs, answers = pair
        stored = jobs.get_job(job_id)
        assert reqs == stored.requirements
        assert answers == stored.answers
        assert isinstance(reqs, list)
        assert all(isinstance(r, Requirement) for r in reqs)
        assert isinstance(answers, Answers)
