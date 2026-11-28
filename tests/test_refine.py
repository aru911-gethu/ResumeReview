"""Stage 6 refine: edits are built from a canned model reply with llm.call_json monkeypatched. Offline, no network."""

from forge_resume import llm
from forge_resume import refine as refine_mod
from forge_resume.ingest import Requirement
from forge_resume.profile import Basics, Experience, Profile
from forge_resume.refine import SYSTEM_PROMPT, ProposedEdit, RefineAnswer
from forge_resume.tailor import Unit


def _profile():
    return Profile(
        basics=Basics(name="Ada Dev", headline="Backend engineer"),
        experience=[
            Experience(
                role="Engineer",
                company="Acme",
                bullets=["Built Python APIs serving 40% more traffic"],
            )
        ],
        skills=["Python", "FastAPI", "SQL", "Docker"],
    )


def _reqs():
    return [
        Requirement(n=1, text="Python", kind="must"),
        Requirement(n=2, text="FastAPI", kind="must"),
        Requirement(n=3, text="Docker", kind="nice"),
    ]


def _units():
    return [
        Unit(id="summary", label="Summary", text="Backend engineer"),
        Unit(id="exp-0", label="Engineer, Acme", text="- Built Python APIs serving 40% more traffic"),
        Unit(id="skills", label="Skills", text="Python, FastAPI, SQL, Docker"),
    ]


def _patch(monkeypatch, canned):
    recorded = {}

    def fake(system, user, schema_model):
        recorded["system"] = system
        recorded["user"] = user
        recorded["schema_model"] = schema_model
        return canned

    monkeypatch.setattr(llm, "call_json", fake)
    return recorded


def test_summary_rewrite_one_edit(monkeypatch):
    new_text = "Backend engineer building Python and FastAPI services"
    recorded = _patch(
        monkeypatch,
        RefineAnswer(
            reply="Done",
            edits=[ProposedEdit(unit_id="summary", text=new_text, serves=[1, 2, 99])],
        ),
    )

    result = refine_mod.refine(_units(), _reqs(), _profile(), "Make the summary punchier")

    assert len(result.edits) == 1
    edit = result.edits[0]
    assert edit.unit_id == "summary"
    assert edit.previous_text == "Backend engineer"
    assert edit.new_text == new_text
    assert edit.serves == [1, 2]
    assert edit.unverified == []
    assert result.declined is False
    assert result.reply == "Done"

    assert recorded["system"] == SYSTEM_PROMPT
    assert recorded["schema_model"] is RefineAnswer


def test_declined_when_fact_missing(monkeypatch):
    _patch(
        monkeypatch,
        RefineAnswer(
            reply="Your profile has no Kubernetes experience.",
            edits=[ProposedEdit(unit_id="summary", text="Kubernetes engineer")],
            declined=True,
        ),
    )

    result = refine_mod.refine(_units(), _reqs(), _profile(), "Add Kubernetes to the summary")

    assert result.declined is True
    assert result.reply == "Your profile has no Kubernetes experience."
    assert result.edits == []


def test_invented_number_flagged(monkeypatch):
    _patch(
        monkeypatch,
        RefineAnswer(
            reply="Done",
            edits=[
                ProposedEdit(
                    unit_id="exp-0",
                    text="- Built Python APIs cutting latency 75%",
                    serves=[1],
                )
            ],
        ),
    )

    result = refine_mod.refine(_units(), _reqs(), _profile(), "Mention latency")

    assert len(result.edits) == 1
    assert "75%" in result.edits[0].unverified


def test_unknown_unit_dropped(monkeypatch):
    _patch(
        monkeypatch,
        RefineAnswer(
            reply="Done",
            edits=[
                ProposedEdit(unit_id="exp-9", text="Invented"),
                ProposedEdit(unit_id="skills", text="Python, FastAPI"),
            ],
        ),
    )

    result = refine_mod.refine(_units(), _reqs(), _profile(), "Trim the skills")

    assert len(result.edits) == 1
    assert result.edits[0].unit_id == "skills"


def test_unchanged_text_skipped(monkeypatch):
    _patch(
        monkeypatch,
        RefineAnswer(
            reply="Done",
            edits=[ProposedEdit(unit_id="summary", text="Backend engineer")],
        ),
    )

    assert refine_mod.refine(_units(), _reqs(), _profile(), "Rewrite the summary").edits == []

    _patch(
        monkeypatch,
        RefineAnswer(
            reply="Done",
            edits=[ProposedEdit(unit_id="summary", text="  Backend engineer  ")],
        ),
    )

    assert refine_mod.refine(_units(), _reqs(), _profile(), "Rewrite the summary").edits == []


def test_user_message_contents(monkeypatch):
    recorded = _patch(monkeypatch, RefineAnswer(reply="ok"))

    refine_mod.refine(
        _units(),
        _reqs(),
        _profile(),
        "Make the summary punchier",
        history=[
            {"role": "user", "content": "tighten it"},
            {"role": "assistant", "content": "ok, tightened"},
        ],
    )

    user = recorded["user"]
    for expected in (
        "Make the summary punchier",
        "summary",
        "exp-0",
        "skills",
        "tighten it",
        "ok, tightened",
        "1. [must] Python",
        "<units>",
        "<requirements>",
        "<profile>",
        "<history>",
        "<request>",
    ):
        assert expected in user
