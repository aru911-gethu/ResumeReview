"""Stage 1: profile save/load round-trip through SQLite. Offline, temp data dir, no network."""

import pytest

from forge_resume.config import settings
from forge_resume.profile import (
    Basics,
    Experience,
    Profile,
    Project,
    db_path,
    load_profile,
    save_profile,
)


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path


def _sample_profile() -> Profile:
    return Profile(
        basics=Basics(name="Ada Lovelace", email="ada@example.com", headline="Backend engineer"),
        experience=[
            Experience(
                role="Senior Engineer",
                company="Acme",
                start_date="2021-03",
                end_date="Present",
                bullets=["Led API migration", "Mentored two engineers"],
            ),
            Experience(
                role="Engineer",
                company="Initech",
                start_date="2018-06",
                end_date="2021-02",
                bullets=["Built reporting pipeline"],
            ),
        ],
        projects=[
            Project(
                name="forge-resume",
                description="Resume tailoring tool",
                bullets=["Built FastAPI service"],
            )
        ],
        skills=["Python", "SQL"],
        facts=["Speaks Spanish"],
    )


def test_save_then_load_round_trips(tmp_data_dir):
    sample = _sample_profile()
    save_profile(sample)
    assert (tmp_data_dir / "forge.db").exists()
    assert db_path() == tmp_data_dir / "forge.db"
    assert load_profile() == sample


def test_load_returns_none_on_empty_db(tmp_data_dir):
    assert load_profile() is None


def test_save_twice_overwrites(tmp_data_dir):
    save_profile(_sample_profile())
    second = Profile(basics=Basics(name="Grace Hopper"), skills=["COBOL"])
    save_profile(second)
    loaded = load_profile()
    assert loaded == second
    assert loaded.experience == []
