"""UC-02 / UC-03 acceptance: legacy profile + work-graph -> staged Career Evidence; Today shows pending work.

Oracle for docs/product/usecases/UC-02-profile-and-workgraph-to-evidence.md. Synthetic data only.
"""

import hashlib
import json
import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient

from forge_resume import cli, legacy_profile as lp, profile, workgraph, workspace_store as store
from forge_resume.config import settings
from forge_resume.main import app

PROFILE = {
    "basics": {"name": "Jane Doe", "email": "jane@example.com", "headline": "Program Manager"},
    "experience": [
        {"company": "ExampleCo", "role": "Program Manager", "start_date": "2020", "end_date": "2024",
         "bullets": ["Led rollout of tool X to 3 teams.", "  ", "Ran weekly reviews."]},
        {"company": "OldCo", "role": "Analyst", "start_date": "2018", "end_date": None, "bullets": ["Built a report."]},
        {"company": "", "role": None, "start_date": None, "end_date": None, "bullets": ["Did a thing."]},
    ],
    "projects": [
        {"name": "Side tool", "description": "A local assistant.", "bullets": ["Saves 2 hours a week."]},
        {"name": "", "description": "", "bullets": []},
    ],
    "skills": ["Python", "", "SQL"],
    "facts": ["Speaks Tamil.", ""],
}


def items_by_path(result):
    return {item["path"]: item for item in result["items"]}


# --- plan_profile ----------------------------------------------------------------------------

def test_profile_plan_maps_each_fact_without_inventing():
    result = lp.plan_profile(PROFILE, legacy_user_id=1)
    by_path = items_by_path(result)
    assert list(by_path) == [
        "profile.experience[0].bullets[0]", "profile.experience[0].bullets[2]", "profile.experience[1].bullets[0]",
        "profile.experience[2].bullets[0]", "profile.projects[0]", "profile.facts[0]", "profile.skills"]
    first = by_path["profile.experience[0].bullets[0]"]
    assert first["kind"] == "experience_bullet"
    assert first["body"] == {"title": "ExampleCo", "text": "Led rollout of tool X to 3 teams.",
                             "official_title": "Program Manager", "period": "2020 – 2024",
                             "contribution": None, "mechanism": None, "outcome": None, "metric_context": None,
                             "publication": "private"}
    assert first["legacy"]["fields"] == {"company": "ExampleCo", "role": "Program Manager",
                                         "start_date": "2020", "end_date": "2024"}
    assert first["legacy"]["state"] == "legacy_unreviewed" and first["legacy"]["source"] == "profile"
    assert by_path["profile.experience[1].bullets[0]"]["body"]["period"] is None
    assert by_path["profile.experience[2].bullets[0]"]["body"]["title"] == "Experience 3"
    assert by_path["profile.experience[2].bullets[0]"]["body"]["official_title"] is None
    assert by_path["profile.projects[0]"]["body"]["text"] == "A local assistant.\nSaves 2 hours a week."
    assert by_path["profile.projects[0]"]["body"]["title"] == "Side tool"
    assert by_path["profile.facts[0]"]["body"]["title"] == "Profile fact"
    assert by_path["profile.skills"]["body"]["text"] == "Python\nSQL"
    assert by_path["profile.skills"]["kind"] == "skills"
    issues = {(i["code"], i["path"]) for i in result["issues"]}
    assert ("period_incomplete", "profile.experience[1]") in issues
    assert ("empty_item", "profile.projects[1]") in issues
    assert ("period_incomplete", "profile.experience[0]") not in issues
    assert result["not_migrated"] == [{"field": "basics", "reason": "contact_details_stay_in_account"}]
    canonical = json.dumps(PROFILE, sort_keys=True, ensure_ascii=False)
    assert first["legacy"]["origin_sha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- plan_workgraph --------------------------------------------------------------------------

def make_graph():
    g = workgraph.load(1)
    wid = workgraph.add_work(g, "Matcher release", "led")
    outcome = workgraph.add_fact(g, wid, "outcome", "Cut wrong matches 20%.", source="chat about release")
    metric = workgraph.add_fact(g, wid, "metric", "20% over 3 months")
    stake = workgraph.add_fact(g, wid, "stakeholder", "Director of Ops")
    g.add_node("skill-orphan", kind="skill", text="Graph DBs", private=False)
    return g, {"outcome": outcome, "metric": metric, "stakeholder": stake}


def test_workgraph_plan_maps_facts_under_their_work():
    g, ids = make_graph()
    import networkx as nx
    data = nx.node_link_data(g, edges="edges")
    result = lp.plan_workgraph(data, legacy_user_id=1)
    by_path = items_by_path(result)
    outcome = by_path[f"workgraph.{ids['outcome']}"]
    assert outcome["body"]["title"] == "Matcher release" and outcome["body"]["text"] == "Cut wrong matches 20%."
    assert outcome["body"]["outcome"] == "Cut wrong matches 20%." and outcome["body"]["metric_context"] is None
    assert outcome["body"]["publication"] == "private" and outcome["kind"] == "outcome"
    assert outcome["legacy"]["proposed_contribution"] == "led"
    assert outcome["legacy"]["graph_source"] == "chat about release"
    assert outcome["legacy"]["source"] == "workgraph" and outcome["legacy"]["private"] is False
    metric = by_path[f"workgraph.{ids['metric']}"]
    assert metric["body"]["metric_context"] == "20% over 3 months" and metric["body"]["outcome"] is None
    assert metric["legacy"]["graph_source"] is None
    stake = by_path[f"workgraph.{ids['stakeholder']}"]
    assert stake["legacy"]["private"] is True and stake["body"]["publication"] == "private"
    assert "workgraph.skill-orphan" not in by_path
    assert ("orphan_fact", "workgraph.skill-orphan") in {(i["code"], i["path"]) for i in result["issues"]}


# --- migrate_profile -------------------------------------------------------------------------

def seed_profile(user_id=1, data=PROFILE):
    profile.init_db()
    with sqlite3.connect(settings.data_dir / "forge.db") as conn:
        conn.execute("DELETE FROM profiles WHERE user_id = ?", (user_id,))
        conn.execute("INSERT INTO profiles (user_id, data) VALUES (?, ?)", (user_id, json.dumps(data)))


def evidence_of(owner):
    return store.list_records(owner, "evidence")


def test_migrate_creates_staged_private_evidence_for_owner_only():
    seed_profile()
    g, ids = make_graph()
    workgraph.save(g, 1)
    graph_bytes = (settings.data_dir / "work_graph_1.json").read_bytes()
    report = lp.migrate_profile(1, 1)
    assert report["dry_run"] is False and report["quarantined"] == [] and report["skipped"] == []
    paths = [c["path"] for c in report["created"]]
    assert "profile.experience[0].bullets[0]" in paths and f"workgraph.{ids['outcome']}" in paths
    assert len(paths) == 7 + 3
    records = evidence_of(1)
    assert len(records) == 10 and evidence_of(2) == []
    for rec in records:
        data = rec["data"]
        assert data["status"] == "staged" and data["publication"] == "private"
        assert data["approval"] is None and data["processing"] == "local_only"
        assert data["legacy"]["state"] == "legacy_unreviewed"
        assert data["source"]["text"] and data["source_sha256"] == store.content_hash(data["source"]["text"])
    bullet = next(r for r in records if r["data"]["legacy"]["path"] == "profile.experience[0].bullets[0]")
    assert bullet["data"]["fact"]["official_title"] == "Program Manager"
    assert bullet["data"]["fact"]["period"] == "2020 – 2024"
    assert report["not_migrated"] == [{"field": "basics", "reason": "contact_details_stay_in_account"}]
    assert (settings.data_dir / "work_graph_1.json").read_bytes() == graph_bytes  # source untouched


def test_migrate_is_idempotent_and_new_text_is_staged_again():
    seed_profile()
    lp.migrate_profile(1, 1)
    again = lp.migrate_profile(1, 1)
    assert again["created"] == [] and len(again["skipped"]) == 7
    assert {s["reason"] for s in again["skipped"]} == {"already_migrated"}
    changed = json.loads(json.dumps(PROFILE))
    changed["facts"][0] = "Speaks Tamil and English."
    seed_profile(data=changed)
    third = lp.migrate_profile(1, 1)
    assert [c["path"] for c in third["created"]] == ["profile.facts[0]"]
    assert len(evidence_of(1)) == 8


def test_dry_run_missing_profile_and_ambiguous_graph():
    seed_profile()
    report = lp.migrate_profile(1, 1, dry_run=True)
    assert report["dry_run"] is True and len(report["created"]) == 7
    assert all(c["evidence_id"] is None for c in report["created"])
    assert evidence_of(1) == []
    (settings.data_dir / "work_graph.json").write_text("{}", encoding="utf-8")
    (settings.data_dir / "work_graph_5.json").write_text("{not json", encoding="utf-8")
    other = lp.migrate_profile(1, 5)
    assert other["created"] == []
    assert {"field": "profile", "reason": "no_legacy_profile"} in other["not_migrated"]
    assert {"file": "work_graph.json", "reason": "ambiguous_owner"} in other["quarantined"]
    assert {"file": "work_graph_5.json", "reason": "unreadable_json"} in other["quarantined"]


def test_cli_prints_json_report(monkeypatch, capsys):
    seed_profile()
    monkeypatch.setattr(sys, "argv", ["forge", "migrate-profile", "--legacy-user", "1", "--owner", "1", "--dry-run"])
    cli.main()
    report = json.loads(capsys.readouterr().out)
    assert report["dry_run"] is True and len(report["created"]) == 7
    assert evidence_of(1) == []


def test_migrated_evidence_uses_normal_approval_flow():
    seed_profile()
    lp.migrate_profile(1, 1)
    rec = next(r for r in evidence_of(1) if r["data"]["legacy"]["path"] == "profile.facts[0]")
    client = TestClient(app)
    r = client.post(f"/api/workspace/evidence/{rec['id']}/decision", json={"decision": "approve"},
                    headers={"If-Match": f'"{rec["revision"]}"'})
    assert r.status_code == 200
    after = store.get(1, "evidence", rec["id"])["data"]
    assert after["status"] == "approved" and after["legacy"] == rec["data"]["legacy"]


# --- UC-03 Today -----------------------------------------------------------------------------

def test_today_lists_pending_migrated_work():
    seed_profile()
    lp.migrate_profile(1, 1)
    store.create(1, "opportunity", {"status": "unconfirmed", "title": "A", "company": "B"})
    store.create(1, "opportunity", {"status": "confirmed", "title": "C", "company": "D"})
    sections = [{"id": "a", "decision": None, "needs_resolution": True},
                {"id": "b", "decision": None, "needs_resolution": False},
                {"id": "c", "decision": "keep"}]
    store.create(1, "resume", {"sections": sections, "release": None})
    store.create(1, "resume", {"sections": [{"id": "x", "decision": None}], "release": None})
    store.create(1, "resume", {"sections": [{"id": "y", "decision": None}], "release": {"id": "rel"}})
    body = TestClient(app).get("/api/workspace/summary").json()
    assert body["pending_role_confirmations"] == 1
    assert body["undecided_sections"] == 3
    assert body["sections_needing_resolution"] == 1
    labels = [(a["label"], a["href"]) for a in body["next_actions"]]
    assert labels[:3] == [
        ("Review 7 staged career facts", "#/evidence"),
        ("Confirm the job description for 1 role", "#/opportunities"),
        ("Decide 3 sections across 2 drafts (1 need you to pick again)", "#/resumes"),
    ]
    assert ("Paste a job description", "#/opportunities") not in labels
