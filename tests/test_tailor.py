"""Stage 5 tailor: units are assembled from a canned model reply with llm.call_json monkeypatched. Offline, no network."""

from forge_resume import llm
from forge_resume import tailor as tailor_mod
from forge_resume.ingest import Requirement
from forge_resume.profile import Basics, Experience, Profile, Project
from forge_resume.tailor import (
    SYSTEM_PROMPT,
    TailoredBullet,
    TailoredEntry,
    TailoredResume,
    TailoredSummary,
)


def _profile():
    return Profile(
        basics=Basics(name="Ada Dev", headline="Backend engineer"),
        experience=[
            Experience(
                role="Engineer",
                company="Acme",
                bullets=["Built Python APIs serving 40% more traffic"],
            ),
            Experience(
                role="Analyst",
                company="Beta",
                bullets=["Wrote SQL reports for finance", "Automated weekly dashboards"],
            ),
        ],
        projects=[Project(name="Forge", bullets=["Built a FastAPI service with Docker"])],
        skills=["Python", "FastAPI", "SQL", "Docker"],
    )


def _reqs():
    return [
        Requirement(n=1, text="Python", kind="must"),
        Requirement(n=2, text="FastAPI", kind="must"),
        Requirement(n=3, text="Docker", kind="nice"),
    ]


def _canned(
    exp_text="Built Python APIs serving 40% more traffic",
    skills=("Python", "FastAPI"),
    summary_serves=(1, 2),
    proj_serves=(2, 3),
):
    # Covers role 0 and the project; skips role 1 on purpose.
    return TailoredResume(
        summary=TailoredSummary(
            text="Backend engineer building Python and FastAPI services",
            serves=list(summary_serves),
        ),
        experience=[
            TailoredEntry(index=0, bullets=[TailoredBullet(text=exp_text, serves=[1])])
        ],
        projects=[
            TailoredEntry(
                index=0,
                bullets=[
                    TailoredBullet(text="Built a FastAPI service with Docker", serves=list(proj_serves))
                ],
            )
        ],
        skills=list(skills),
    )


def _patch(monkeypatch, canned):
    recorded = {}

    def fake(system, user, schema_model):
        recorded["system"] = system
        recorded["user"] = user
        recorded["schema_model"] = schema_model
        return canned

    monkeypatch.setattr(llm, "call_json", fake)
    return recorded


def test_units_in_order_with_serves(monkeypatch):
    recorded = _patch(monkeypatch, _canned())

    units = tailor_mod.tailor(_profile(), _reqs())

    assert [u.id for u in units] == ["summary", "exp-0", "exp-1", "proj-0", "skills"]
    by_id = {u.id: u for u in units}
    assert by_id["summary"].serves == [1, 2]
    assert by_id["exp-0"].serves == [1]
    assert by_id["proj-0"].serves == [2, 3]
    assert by_id["exp-0"].label == "Engineer, Acme"
    assert by_id["proj-0"].label == "Forge"

    assert recorded["system"] == SYSTEM_PROMPT
    assert recorded["schema_model"] is TailoredResume
    assert "<profile>" in recorded["user"]
    assert "<requirements>" in recorded["user"]
    assert "1. [must] Python" in recorded["user"]


def test_skipped_role_keeps_profile_bullets(monkeypatch):
    _patch(monkeypatch, _canned())

    units = {u.id: u for u in tailor_mod.tailor(_profile(), _reqs())}

    assert "- Wrote SQL reports for finance" in units["exp-1"].text
    assert "- Automated weekly dashboards" in units["exp-1"].text
    assert units["exp-1"].serves == []


def test_invented_number_flagged_only_in_its_unit(monkeypatch):
    _patch(monkeypatch, _canned(exp_text="Built Python APIs cutting latency 53%"))

    units = {u.id: u for u in tailor_mod.tailor(_profile(), _reqs())}

    assert "53%" in units["exp-0"].unverified
    assert units["exp-1"].unverified == []
    assert units["skills"].unverified == []


def test_skill_not_in_profile_dropped(monkeypatch):
    _patch(monkeypatch, _canned(skills=["Python", "Rust", "docker"]))

    units = {u.id: u for u in tailor_mod.tailor(_profile(), _reqs())}

    assert units["skills"].text == "Python, Docker"


def test_serves_outside_requirements_dropped(monkeypatch):
    _patch(monkeypatch, _canned(summary_serves=[1, 99], proj_serves=[7, 2]))

    units = {u.id: u for u in tailor_mod.tailor(_profile(), _reqs())}

    assert units["summary"].serves == [1]
    assert units["proj-0"].serves == [2]


def test_entry_index_out_of_range_ignored(monkeypatch):
    canned = _canned()
    canned.experience.append(
        TailoredEntry(index=5, bullets=[TailoredBullet(text="Led an invented team", serves=[1])])
    )
    _patch(monkeypatch, canned)

    units = tailor_mod.tailor(_profile(), _reqs())

    assert [u.id for u in units] == ["summary", "exp-0", "exp-1", "proj-0", "skills"]
    assert all("invented" not in u.text for u in units)
