"""UC-04 acceptance: proofcv cards, bullets, tracker and master résumés -> workspace. Synthetic data only.

Oracle for docs/product/usecases/UC-04-proofcv-data.md.
"""

import json
import sys

import pytest
from fastapi.testclient import TestClient

from forge_resume import cli, legacy_proofcv as lpc, workspace_store as store
from forge_resume.main import app

CARD_A = """---
id: rca
public_title: Agentic Root-Cause Analysis
period: "2024 – 2025"
roles: [program, product]
tier: built
skills: [CrewAI, Python]
domains: [pricing]
metrics:
  - {id: E1, name: response_time, delta: "45 min to under 2", scope: pricing tickets, public: true}
  - {id: E2, name: adoption, delta: "100%", scope: analysts, public: true}
  - {id: E3, name: secret_cost, delta: "$1M", scope: internal, public: false}
status: active
---
## Detail

Analysts rebuilt each match failure by hand.

Rule gates ran before any model call.

## Private

Internal codename Falcon and team names.
"""

CARD_B = """---
id: coal
public_title: Coal India Operations
period: 2012 – 2018
roles: [program]
metrics:
  - {name: team, delta: "200 people", scope: open-cast mine, public: true}
---
## Private

Mine name and incident details.
"""

BULLETS = [
    {"id": "B-1", "card_id": "rca", "role_lens": "program", "text": "Cut response time from **45 min** to under 2.",
     "keywords": ["ai"], "source": "approved", "evidence_ids": [], "used_in": []},
    {"id": "B-2", "card_id": "rca", "role_lens": "product", "text": "Cut response time from **45 min** to under 2.",
     "keywords": [], "source": "approved", "evidence_ids": [], "used_in": []},
    {"id": "B-3", "card_id": "missing-card", "role_lens": "architect", "text": "Designed a graph layer.",
     "keywords": [], "source": "approved", "evidence_ids": [], "used_in": []},
]

TRACKER = [
    {"ts": "2026-10-03T10:00:00+00:00", "status": "tailored", "company": "Josh Talks", "title": "Program Manager", "url": "", "source": "miniapp", "salary_min_lpa": 30},
    {"ts": "2026-10-01T10:00:00+00:00", "status": "saved", "company": "Josh Talks", "title": "Program Manager", "url": "https://jobs.example/jt", "source": "miniapp"},
    {"ts": "2026-10-05T10:00:00+00:00", "status": "applied", "company": "Josh Talks ", "title": "Program Manager", "url": "", "source": "miniapp", "applied_at": "2026-10-05"},
    {"ts": "2026-10-02T10:00:00+00:00", "status": "tailored", "company": "Wati", "title": "Senior Product Manager", "url": "", "source": "telegram-refine"},
    {"ts": "2026-10-02T11:00:00+00:00", "status": "tailored", "company": "Cognizant", "title": "GenAi - Senior Architect", "url": "", "source": "cli-refine"},
    {"ts": "2026-10-01T09:00:00+00:00", "status": "tailored", "company": "Acme", "title": "TPM", "url": "", "source": "refine"},
]

MASTER = """# JANE DOE
Bengaluru | jane@example.com

## Professional Summary
Program manager for AI platforms.

## Skills
Python, SQL

## Professional Experience
### Program Manager (ExampleCo) || 2022 – Present
- Cut searches per match by **53%**.
- Built an evaluation platform.

### Analyst (OldCo) || 2018 – 2022
- Ran weekly reviews.

## Education** Example School** — MBA || 2018 – 2019
"""


@pytest.fixture
def proofcv(tmp_path):
    root = tmp_path / "proofcv"
    cards = root / "work_repo" / "cards"
    cards.mkdir(parents=True)
    (cards / "rca.md").write_text(CARD_A, encoding="utf-8")
    (cards / "coal.md").write_text(CARD_B, encoding="utf-8")
    (cards / "broken.md").write_text("no front matter here", encoding="utf-8")
    (root / "work_repo" / "bullets.jsonl").write_text("\n".join(json.dumps(b) for b in BULLETS) + "\n", encoding="utf-8")
    state = root / "data" / "state"
    state.mkdir(parents=True)
    (state / "tracker.jsonl").write_text("\n".join(json.dumps(t) for t in TRACKER) + "\n", encoding="utf-8")
    masters = root / "assets" / "resume_master"
    masters.mkdir(parents=True)
    (masters / "02_Sr_AI_Technical_Program_Manager.md").write_text(MASTER, encoding="utf-8")
    (masters / "02_Sr_AI_Technical_Program_Manager.bak.md").write_text("old", encoding="utf-8")
    (masters / "SCORECARD.md").write_text("not a resume", encoding="utf-8")
    return root


def evidence(path):
    return next(r for r in store.list_records(1, "evidence") if r["data"]["legacy"]["path"] == path)


def test_cards_migrate_public_parts_only(proofcv):
    report = lpc.migrate_proofcv(1, proofcv)
    rca = evidence("proofcv.cards.rca")["data"]
    assert rca["status"] == "staged" and rca["publication"] == "private" and rca["approval"] is None
    assert rca["fact"]["title"] == "Agentic Root-Cause Analysis"
    assert rca["source"]["text"] == "Analysts rebuilt each match failure by hand.\n\nRule gates ran before any model call."
    assert rca["fact"]["period"] == "2024 – 2025"
    assert rca["fact"]["metric_context"] == "response_time: 45 min to under 2 (pricing tickets); adoption: 100% (analysts)"
    assert rca["legacy"]["kind"] == "card" and rca["legacy"]["roles"] == ["program", "product"]
    assert rca["legacy"]["state"] == "legacy_unreviewed"
    everything = json.dumps([r["data"] for r in store.list_records(1, "evidence")])
    assert "Falcon" not in everything and "$1M" not in everything and "Mine name" not in everything
    coal = evidence("proofcv.cards.coal")["data"]
    assert coal["legacy"]["kind"] == "card_summary"
    assert coal["source"]["text"] == "Coal India Operations\nPeriod: 2012 – 2018\n- team: 200 people (open-cast mine)"
    assert {"field": "cards.private_sections", "reason": "private_stays_in_proofcv", "count": 2} in report["not_migrated"]
    assert {"field": "cards.private_metrics", "reason": "private_stays_in_proofcv", "count": 1} in report["not_migrated"]
    assert {"code": "invalid_card", "path": "proofcv.cards.broken"} in report["issues"]


def test_bullets_keep_text_and_skip_duplicates(proofcv):
    report = lpc.migrate_proofcv(1, proofcv)
    b1 = evidence("proofcv.bullets.B-1")["data"]
    assert b1["source"]["text"] == "Cut response time from **45 min** to under 2."
    assert b1["fact"]["title"] == "Agentic Root-Cause Analysis" and b1["status"] == "staged"
    assert b1["legacy"]["role_lens"] == "program" and b1["legacy"]["proofcv_status"] == "approved"
    assert evidence("proofcv.bullets.B-3")["data"]["fact"]["title"] == "missing-card"
    assert {"path": "proofcv.bullets.B-2", "reason": "duplicate_text"} in report["skipped"]


def test_tracker_groups_jobs_with_history_and_no_salary(proofcv):
    report = lpc.migrate_proofcv(1, proofcv, exclude_companies=("acme",))
    opps = {r["data"]["legacy"]["path"]: r["data"] for r in store.list_records(1, "opportunity")}
    assert set(opps) == {"proofcv.tracker.josh talks|program manager", "proofcv.tracker.wati|senior product manager",
                         "proofcv.tracker.cognizant|genai - senior architect"}
    jt = opps["proofcv.tracker.josh talks|program manager"]
    assert jt["company"] == "Josh Talks" and jt["title"] == "Program Manager"
    assert jt["status"] == "unconfirmed" and jt["confirmation"] is None and jt["requirements"] == []
    assert jt["lens"] == "technical-program-manager" and jt["url"] == "https://jobs.example/jt"
    assert [h["status"] for h in jt["legacy"]["history"]] == ["saved", "tailored", "applied"]
    assert jt["legacy"]["last_status"] == "applied" and jt["legacy"]["applied_at"] == "2026-10-05"
    assert "salary" not in json.dumps(jt)
    assert opps["proofcv.tracker.wati|senior product manager"]["lens"] == "technical-product-manager"
    assert opps["proofcv.tracker.cognizant|genai - senior architect"]["lens"] is None
    assert {"code": "lens_unknown", "path": "proofcv.tracker.cognizant|genai - senior architect"} in report["issues"]
    assert {"path": "proofcv.tracker.acme|tpm", "reason": "excluded_company"} in report["skipped"]
    assert {"field": "tracker.salary", "reason": "salary_not_copied", "count": 1} in report["not_migrated"]
    assert store.list_records(1, "application") == []


def test_master_resume_sections(proofcv):
    lpc.migrate_proofcv(1, proofcv)
    masters = store.list_records(1, "master_resume")
    assert len(masters) == 1
    m = masters[0]["data"]
    assert m["name"] == "Sr AI Technical Program Manager" and m["lens"] == "technical-program-manager"
    assert m["source"]["file"] == "02_Sr_AI_Technical_Program_Manager.md" and m["source"]["text"] == MASTER
    assert [(s["id"], s["heading"]) for s in m["sections"]] == [
        ("m-1", ""), ("m-2", "Professional Summary"), ("m-3", "Skills"), ("m-4", "Professional Experience"),
        ("m-5", ""), ("m-6", "Education")]
    texts = [s["original_text"] for s in m["sections"]]
    assert texts[0] == "JANE DOE\nBengaluru | jane@example.com"
    assert texts[3].startswith("Program Manager (ExampleCo) || 2022 – Present\n- Cut searches")
    assert texts[4] == "Analyst (OldCo) || 2018 – 2022\n- Ran weekly reviews."
    assert texts[5] == "Example School** — MBA || 2018 – 2019"
    body = TestClient(app).get("/api/workspace/masters").json()
    assert [r["data"]["name"] for r in body] == ["Sr AI Technical Program Manager"]


def test_idempotent_dry_run_and_cli(proofcv, monkeypatch, capsys):
    dry = lpc.migrate_proofcv(1, proofcv, dry_run=True)
    assert dry["dry_run"] is True and all(c["id"] is None for c in dry["created"])
    assert store.list_records(1, "evidence") == [] and store.list_records(1, "master_resume") == []
    first = lpc.migrate_proofcv(1, proofcv)
    counts = {k: len(store.list_records(1, k)) for k in ("evidence", "opportunity", "master_resume")}
    assert counts == {"evidence": 4, "opportunity": 4, "master_resume": 1}
    assert {c["kind"] for c in first["created"]} == {"evidence", "opportunity", "master_resume"}
    again = lpc.migrate_proofcv(1, proofcv)
    assert again["created"] == []
    assert {s["reason"] for s in again["skipped"]} <= {"already_migrated", "duplicate_text"}
    assert {k: len(store.list_records(1, k)) for k in counts} == counts
    monkeypatch.setattr(sys, "argv", ["forge", "migrate-proofcv", "--path", str(proofcv), "--owner", "1",
                                      "--exclude-company", "Acme", "--dry-run"])
    cli.main()
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] is True
    assert store.list_records(2, "evidence") == []
