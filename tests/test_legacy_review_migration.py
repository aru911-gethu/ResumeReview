"""UC-01 acceptance: legacy review JSON -> unconfirmed opportunity + Resume Studio draft.

Oracle for docs/product/usecases/UC-01-legacy-review-migration.md (PRD TECHNICAL-DESIGN §13.2,
DELIVERY-PLAN A05.2, A22.1, A22.3). Synthetic data only. Do not edit to make an implementation pass.
"""

import hashlib
import json
import sys

import pytest

from forge_resume import cli, workspace_career, workspace_store as store
from forge_resume import legacy_reviews as lr
from forge_resume.config import settings

BASE = "\n".join([
    "JANE DOE",                                   # 0
    "Program Manager | jane@example.com",         # 1
    "",                                           # 2
    "PROFESSIONAL SUMMARY",                       # 3
    "Program manager for platform tooling.",      # 4
    "",                                           # 5
    "EXPERIENCE",                                 # 6
    "ExampleCo | Program Manager | 2020-2024",    # 7
    "• Led rollout of tool X to 3 teams.",        # 8
    "• Ran weekly reviews.",                      # 9
    "• Ran weekly reviews.",                      # 10
    "• Built the intake form.",                   # 11
])

ITEMS = [
    {"l": "Summary", "find": "Program manager for platform tooling.", "b": "Program manager for platform tooling.",
     "bs": 7.0, "a": "[[Program manager]] for platform tooling at scale.", "as": 8.0,
     "alts": [{"s": 7.5, "t": "Program manager, platform tooling."}], "why": "scale", "serves": [1], "q": "Scale?"},
    {"l": "Rollout", "find": "• Led rollout of tool X to 3 teams.", "b": "• Led rollout of tool X to 3 teams.",
     "bs": "7", "a": "• Led rollout of tool X to {n} teams.", "as": "8.4",
     "alts": [{"s": 8.2, "t": "• Led a 3-team rollout of tool X."}], "why": "w", "serves": [2]},
    {"l": "Reviews", "find": "• Ran weekly reviews.", "b": "• Ran weekly reviews.", "a": "• Ran weekly sponsor reviews."},
    {"l": "Missing", "find": "• Shipped Y.", "b": "• Shipped Y.", "a": "• Shipped product Y."},
    {"l": "New line", "find": None, "after": "• Built the intake form.", "a": "• Added line."},
    {"l": "Intake", "find": "• Built the intake form.", "b": "• Built the intake form.",
     "a": "• Built and launched the intake form.", "alts": []},
    {"l": "Headline", "find": "JANE DOE\nProgram Manager | jane@example.com",
     "b": "JANE DOE\nProgram Manager | jane@example.com",
     "a": "JANE DOE\nTechnical Program Manager | jane@example.com",
     "alts": [{"s": 8.0, "t": "JANE DOE\nTechnical Program Manager | jane@example.com"},
              {"s": 6.0, "t": "JANE DOE\nProgram Manager | jane@example.com"},
              {"s": 7.0, "t": "JANE DOE\nTPM | jane@example.com"}]},
    {"l": "Partial", "find": "rollout of tool X", "b": "rollout of tool X", "a": "launch of tool X"},
    {"l": "Overlap", "find": "• Led rollout of tool X to 3 teams.", "b": "• Led rollout of tool X to 3 teams.",
     "a": "• Drove rollout of tool X."},
]


def make_doc(decisions=None, role="PM", jd="We need a program manager.\nMust lead rollouts.", items=None):
    return {
        "job": {"id": "acme-pm", "company": "Acme", "title": "Senior PM", "role": role, "jd": jd},
        "profile": {"id": "p1", "base": BASE, "lens": role},
        "review": {"meta": {"before": 7.1, "now": 7.9, "cap": 8.8,
                            "reqs": [{"n": 1, "text": "Lead rollouts", "kind": "must"},
                                     {"n": 2, "text": "Run reviews", "kind": "nice"}]},
                   "items": ITEMS if items is None else items},
        "decisions": decisions,
    }


FORGE_DECISIONS = {
    "choices": {"0": "a", "1": "0", "5": "custom", "6": "ai-0", "9": "a", "x": "b", "2": "a"},
    "custom": {"5": "• Built the intake form in 2 weeks."},
}


def plan(doc, name="a.json"):
    return lr.plan_review(doc, file_name=name, legacy_user_id=1, source_sha256="f" * 64)


def sections_by_id(resume):
    return {s["id"]: s for s in resume["sections"]}


def issue_set(issues):
    return {(i["code"], i.get("item_index")) for i in issues}


# --- plan_review: sections and anchors -------------------------------------------------------

def test_sections_are_line_based_ordered_and_lossless():
    resume = plan(make_doc())["resume"]
    assert [s["id"] for s in resume["sections"]] == ["rv-6", "base-3", "rv-0", "base-6", "rv-1", "base-9", "rv-5"]
    joined = "\n".join(s["original_text"] for s in resume["sections"])
    assert [l for l in joined.split("\n") if l.strip()] == [l for l in BASE.split("\n") if l.strip()]
    by_id = sections_by_id(resume)
    assert by_id["rv-6"]["original_text"] == "JANE DOE\nProgram Manager | jane@example.com"
    assert by_id["base-3"]["original_text"] == "PROFESSIONAL SUMMARY"
    assert by_id["base-6"]["original_text"] == "EXPERIENCE\nExampleCo | Program Manager | 2020-2024"
    assert by_id["base-9"]["original_text"] == "• Ran weekly reviews.\n• Ran weekly reviews."
    for s in resume["sections"]:
        assert s["heading"] == "" and s["fact_ids"] == [] and s["decision"] is None
    assert by_id["base-3"]["alternatives"] == [] and by_id["base-3"]["legacy"] is None
    assert by_id["base-3"]["needs_resolution"] is False


def test_unanchored_items_are_reported_and_kept_as_unplaced_suggestions():
    result = plan(make_doc())
    issues = issue_set(result["issues"])
    assert ("anchor_ambiguous", 2) in issues
    assert ("anchor_not_found", 3) in issues
    assert ("new_line_not_migrated", 4) in issues
    assert ("anchor_not_line_aligned", 7) in issues
    assert ("anchor_overlap", 8) in issues
    unplaced = result["resume"]["legacy"]["unplaced_suggestions"]
    assert [u["item_index"] for u in unplaced] == [2, 3, 4, 7, 8]
    assert unplaced[2] == {"item_index": 4, "label": "New line", "find": None, "after": "• Built the intake form.",
                           "text": "• Added line.", "reason": "new_line_not_migrated"}
    assert unplaced[0]["reason"] == "anchor_ambiguous"


def test_alternatives_are_stored_as_text_with_scores_and_placeholders():
    by_id = sections_by_id(plan(make_doc())["resume"])
    assert by_id["rv-0"]["alternatives"] == [
        {"id": "rec", "text": "Program manager for platform tooling at scale.", "score": 8.0,
         "origin": "legacy_recommended", "needs_input": False},
        {"id": "alt-0", "text": "Program manager, platform tooling.", "score": 7.5,
         "origin": "legacy_alternative", "needs_input": False},
    ]
    rollout = by_id["rv-1"]["alternatives"]
    assert rollout[0] == {"id": "rec", "text": "• Led rollout of tool X to {n} teams.", "score": 8.4,
                          "origin": "legacy_recommended", "needs_input": True}
    assert rollout[1]["id"] == "alt-0" and rollout[1]["needs_input"] is False
    # duplicate of rec and equal-to-original are dropped; ids keep the original alt index
    assert [a["id"] for a in by_id["rv-6"]["alternatives"]] == ["rec", "alt-2"]
    legacy = by_id["rv-0"]["legacy"]
    assert legacy["item_index"] == 0 and legacy["label"] == "Summary" and legacy["question"] == "Scale?"
    assert legacy["base_score"] == 7.0 and legacy["serves"] == [1]
    assert by_id["rv-1"]["legacy"]["base_score"] == 7.0


# --- legacy choices --------------------------------------------------------------------------

def test_forge_choices_resolve_or_need_resolution_without_inventing_text():
    result = plan(make_doc(FORGE_DECISIONS))
    by_id = sections_by_id(result["resume"])
    assert by_id["rv-0"]["selected_text"] == "Program manager for platform tooling at scale."
    assert by_id["rv-0"]["legacy"]["choice"] == {"raw": "a", "resolution": "resolved",
                                                 "text": "Program manager for platform tooling at scale."}
    assert by_id["rv-1"]["selected_text"] == "• Led a 3-team rollout of tool X."
    assert by_id["rv-5"]["selected_text"] == "• Built the intake form in 2 weeks."
    # A05.2: AI text was never stored -> needs_resolution, no invented text, not a decision
    rv6 = by_id["rv-6"]
    assert rv6["needs_resolution"] is True
    assert rv6["legacy"]["choice"] == {"raw": "ai-0", "resolution": "needs_resolution", "text": None}
    assert rv6["selected_text"] == rv6["original_text"]
    assert all(s["decision"] is None for s in result["resume"]["sections"])
    issues = issue_set(result["issues"])
    assert ("choice_for_missing_item", 9) in issues
    assert ("choice_for_missing_item", 2) in issues  # item 2 is not anchored
    assert ("corrupt_choice", None) in issues        # key "x"


def test_stored_ai_text_and_placeholder_and_corrupt_value():
    decisions = {"choices": {"0": "ai-1", "1": "a", "5": 42}, "custom": {},
                 "ai": {"0": ["first", "Program manager for tooling, at scale."]}}
    result = plan(make_doc(decisions))
    by_id = sections_by_id(result["resume"])
    assert by_id["rv-0"]["selected_text"] == "Program manager for tooling, at scale."
    assert by_id["rv-0"]["legacy"]["choice"]["resolution"] == "resolved"
    assert by_id["rv-1"]["needs_resolution"] is True          # rec has {n}
    assert by_id["rv-1"]["selected_text"] == "• Led rollout of tool X to 3 teams."
    assert by_id["rv-5"]["needs_resolution"] is True          # A22.3 corrupt value
    assert by_id["rv-5"]["legacy"]["choice"]["text"] is None
    issues = issue_set(result["issues"])
    assert ("placeholder_unfilled", 1) in issues
    assert ("corrupt_choice", 5) in issues


def test_vercel_flags_only_resolve_when_unambiguous():
    decisions = {"st": {"0": {"c": True}, "1": {"c": True, "alt": 0}, "5": {"c": False},
                        "6": {"c": True, "v": "yes"}, "9": {"c": True}}}
    result = plan(make_doc(decisions))
    by_id = sections_by_id(result["resume"])
    assert by_id["rv-0"]["selected_text"] == "Program manager for platform tooling at scale."
    assert by_id["rv-0"]["legacy"]["choice"]["resolution"] == "inferred_from_legacy_flag"
    assert by_id["rv-1"]["needs_resolution"] is True
    assert by_id["rv-5"]["selected_text"] == "• Built the intake form."
    assert by_id["rv-5"]["legacy"]["choice"]["resolution"] == "inferred_from_legacy_flag"
    assert by_id["rv-6"]["needs_resolution"] is True
    assert ("choice_for_missing_item", 9) in issue_set(result["issues"])


def test_no_decisions_and_unrecognised_decisions():
    by_id = sections_by_id(plan(make_doc(None))["resume"])
    assert by_id["rv-0"]["selected_text"] == by_id["rv-0"]["original_text"]
    assert by_id["rv-0"]["legacy"]["choice"] == {"raw": None, "resolution": "no_legacy_decision", "text": None}
    assert by_id["rv-0"]["needs_resolution"] is False
    result = plan(make_doc(["not", "a", "dict"]))
    assert ("corrupt_decisions", None) in issue_set(result["issues"])
    anchored = [s for s in result["resume"]["sections"] if s["id"].startswith("rv-")]
    assert anchored and all(s["needs_resolution"] for s in anchored)


# --- records ---------------------------------------------------------------------------------

def test_opportunity_and_resume_records_are_unconfirmed_and_unreviewed():
    result = plan(make_doc(), name="acme.json")
    opp, resume = result["opportunity"], result["resume"]
    assert opp["title"] == "Senior PM" and opp["company"] == "Acme"   # added after the UC-01 experiment
    assert opp["status"] == "unconfirmed" and opp["confirmation"] is None and opp["requirements"] == []
    assert opp["lens"] == "technical-product-manager"
    assert opp["jd"]["text"] == make_doc()["job"]["jd"]
    assert opp["jd"]["sha256"] == store.content_hash(make_doc()["job"]["jd"])
    assert opp["jd"]["untrusted"] is True and opp["jd"]["immutable"] is True
    assert opp["proposed_requirements"] == [{"index": 0, "text": "Lead rollouts", "quote": None},
                                            {"index": 1, "text": "Run reviews", "quote": None}]
    assert opp["url"] is None and opp["url_fetched"] is False and opp["discovery_origin"] is None
    assert opp["matches"] == [] and opp["confirmations"] == [] and opp["match_history"] == []
    assert opp["legacy"]["source"] == "review_json" and opp["legacy"]["file"] == "acme.json"
    assert opp["legacy"]["source_sha256"] == "f" * 64 and opp["legacy"]["legacy_user_id"] == 1
    assert resume["title"] == "Acme — Senior PM"
    assert resume["status"] == "legacy_unreviewed" and resume["quality"] == "unevaluated"
    assert resume["release"] is None and resume["releases"] == []
    assert resume["opportunity"] == {"id": None, "confirmation_id": None,
                                     "jd_sha256": opp["jd"]["sha256"], "lens": "technical-product-manager"}
    assert resume["legacy"]["scores"] == {"before": 7.1, "now": 7.9, "cap": 8.8,
                                          "basis": "legacy_estimate_not_evaluated"}
    assert resume["legacy"]["issues"] == result["issues"]


def test_lens_mapping_missing_jd_and_whole_file_errors():
    tpm = plan(make_doc(role="TPM", jd=""))
    assert tpm["opportunity"]["lens"] == "technical-program-manager"
    assert ("jd_missing", None) in issue_set(tpm["issues"])
    with pytest.raises(lr.LegacyReviewError) as failure:
        plan(make_doc(role="Designer"))
    assert failure.value.reason == "unknown_lens"
    broken = make_doc()
    del broken["profile"]["base"]
    with pytest.raises(lr.LegacyReviewError) as failure:
        plan(broken)
    assert failure.value.reason == "invalid_structure"


# --- migrate_reviews: writes, idempotency, ownership -----------------------------------------

def write_legacy(user_id, name, payload):
    folder = settings.data_dir / "reviews" / str(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8"))
    return path


@pytest.fixture
def legacy_files():
    paths = [
        write_legacy(1, "a.json", make_doc(FORGE_DECISIONS)),
        write_legacy(1, "c.json", make_doc({"st": {"0": {"c": True}}})),
        write_legacy(1, "d.json", make_doc(None, role="TPM", jd="")),
        write_legacy(1, "bad.json", b"{not json"),
        write_legacy(1, "e.json", make_doc(role="Designer")),
        write_legacy(2, "other.json", make_doc()),
    ]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def test_migrate_writes_owner_scoped_records_and_quarantines(legacy_files):
    report = lr.migrate_reviews(1, 1)
    assert report["dry_run"] is False
    assert [m["file"] for m in report["migrated"]] == ["a.json", "c.json", "d.json"]
    assert report["quarantined"] == [{"file": "bad.json", "reason": "unreadable_json"},
                                     {"file": "e.json", "reason": "unknown_lens"}]
    assert report["skipped"] == []
    resumes = store.list_records(1, "resume")
    opportunities = store.list_records(1, "opportunity")
    assert len(resumes) == 3 and len(opportunities) == 3
    assert store.list_records(2, "resume") == [] and store.list_records(2, "opportunity") == []
    entry = report["migrated"][0]
    resume = store.get(1, "resume", entry["resume_id"])
    assert resume["data"]["opportunity"]["id"] == entry["opportunity_id"]
    assert resume["data"]["legacy"]["source_sha256"] == legacy_files["a.json"]
    assert {i["file"] for i in report["issues"]} >= {"a.json", "d.json"}
    assert ("jd_missing", None) in {(i["code"], i.get("item_index")) for i in report["issues"] if i["file"] == "d.json"}
    # sources untouched
    for name, digest in legacy_files.items():
        folder = settings.data_dir / "reviews" / ("2" if name == "other.json" else "1")
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest


def test_migrate_is_idempotent(legacy_files):
    lr.migrate_reviews(1, 1)
    again = lr.migrate_reviews(1, 1)
    assert again["migrated"] == []
    assert again["skipped"] == [{"file": "a.json", "reason": "already_migrated"},
                                {"file": "c.json", "reason": "already_migrated"},
                                {"file": "d.json", "reason": "already_migrated"}]
    assert len(store.list_records(1, "resume")) == 3


def test_dry_run_writes_nothing_and_missing_folder_is_empty(legacy_files):
    report = lr.migrate_reviews(1, 1, dry_run=True)
    assert report["dry_run"] is True
    assert [(m["file"], m["opportunity_id"], m["resume_id"]) for m in report["migrated"]] == [
        ("a.json", None, None), ("c.json", None, None), ("d.json", None, None)]
    assert store.list_records(1, "resume") == [] and store.list_records(1, "opportunity") == []
    empty = lr.migrate_reviews(1, 99)
    assert empty["migrated"] == [] and empty["skipped"] == [] and empty["quarantined"] == []


def test_cli_prints_json_report(legacy_files, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["forge", "migrate-reviews", "--legacy-user", "1", "--owner", "1", "--dry-run"])
    cli.main()
    report = json.loads(capsys.readouterr().out)
    assert report["dry_run"] is True and len(report["migrated"]) == 3
    assert store.list_records(1, "resume") == []


# --- Resume Studio keeps migrated data and blocks release ------------------------------------

def test_migrated_draft_is_not_ready_and_patch_keeps_alternatives(legacy_files):
    report = lr.migrate_reviews(1, 1)
    resume = store.get(1, "resume", report["migrated"][0]["resume_id"])
    readiness = workspace_career._readiness(1, resume)
    codes = {r["code"] for r in readiness["reasons"]}
    assert readiness["ready"] is False and {"opportunity_changed", "undecided"} <= codes

    sections = resume["data"]["sections"]
    rv6 = next(s for s in sections if s["id"] == "rv-6")
    patch_sections = []
    for s in sections:
        if s["id"] == "rv-6":
            patch_sections.append(workspace_career.SectionPatch(
                id=s["id"], heading=s["heading"], original_text=s["original_text"],
                selected_text=rv6["alternatives"][0]["text"], fact_ids=[], decision="accept"))
        else:
            patch_sections.append(workspace_career.SectionPatch(
                id=s["id"], heading=s["heading"], original_text=s["original_text"],
                selected_text=s["selected_text"], fact_ids=[], decision="defer"))
    updated = workspace_career._patch_resume(1, resume["id"], resume["revision"],
                                             workspace_career.ResumePatch(sections=patch_sections))
    after = {s["id"]: s for s in updated["data"]["sections"]}
    assert after["rv-6"]["selected_text"] == "JANE DOE\nTechnical Program Manager | jane@example.com"
    assert after["rv-6"]["decision"] == "accept"
    assert after["rv-6"]["needs_resolution"] is False
    assert after["rv-6"]["alternatives"] == rv6["alternatives"]
    assert after["rv-6"]["legacy"] == rv6["legacy"]
    assert updated["data"]["legacy"] == resume["data"]["legacy"]
