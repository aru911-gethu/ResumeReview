# UC-02 Legacy profile and work-graph into Career Evidence

PRD refs: TECHNICAL-DESIGN §13.2 step 4 (profiles → staged CE claims; work graph → works and `legacy_unreviewed`
claims), CE-01, CE-02, CE-07, OP-10. Acceptance: DELIVERY-PLAN A22.1 (owner scoping, ambiguous file quarantined),
A38.1 (staged, not approved). Oracle: `tests/test_legacy_profile_migration.py`.

## Goal
Every fact in the legacy profile (`forge.db` table `profiles`) and in the legacy work-graph file becomes one
**staged, private** Career Evidence record for a chosen owner. It is the same record shape the Career Evidence
screen creates, so the normal approve, reject and dispute flow applies. Nothing is approved, inferred or invented.
Legacy sources are only read.

## Interface (new module `src/forge_resume/legacy_profile.py`)
- `plan_profile(profile: dict, *, legacy_user_id: int) -> {"items", "issues", "not_migrated"}`
- `plan_workgraph(graph: dict, *, legacy_user_id: int) -> {"items", "issues", "not_migrated"}`
  Each item is `{"path", "kind", "body": dict, "legacy": dict}`. `body` holds valid `EvidenceIn` fields.
- `migrate_profile(owner, legacy_user_id, *, dry_run=False) -> report` with keys `dry_run`,
  `created: [{"path", "evidence_id"}]`, `skipped: [{"path", "reason"}]`, `not_migrated: [{"field", "reason"}]`,
  `quarantined: [{"file", "reason"}]` and `issues`.
- CLI: `forge migrate-profile --legacy-user N --owner M [--dry-run]` prints the report as JSON.
- `workspace_career._create_evidence(owner, body, extra=None)`: `extra` keys are merged into the record data.
  This is the only change to existing code.

## Profile mapping (paths are the stable idempotency keys)
| Legacy | Path | Evidence |
|---|---|---|
| `experience[i].bullets[j]` (non-blank) | `profile.experience[i].bullets[j]` | `title` = company (blank → `Experience <i+1>`), `text` = bullet, `official_title` = role or `None`, `period` = `"<start> – <end>"` only when both dates exist, else `None` |
| `projects[i]` | `profile.projects[i]` | `title` = name (blank → `Project <i+1>`), `text` = non-blank of description then bullets, joined by `\n` |
| `facts[i]` (non-blank) | `profile.facts[i]` | `title` = `"Profile fact"`, `text` = fact |
| `skills` (non-blank entries) | `profile.skills` | one record, `title` = `"Skills (earlier profile)"`, `text` = skills joined by `\n` |
| `basics` | — | not migrated: `{"field": "basics", "reason": "contact_details_stay_in_account"}` |

- An experience with exactly one date adds issue `period_incomplete` with path `profile.experience[i]`.
- A project with no text adds issue `empty_item` with that path and is not created.
- `contribution`, `mechanism`, `outcome` and `metric_context` stay `None`. Everything has `publication: "private"`.

## Work-graph mapping
Read `data_dir/work_graph_<legacy_user_id>.json` (node-link JSON). An unsuffixed `work_graph.json` is never
migrated: quarantined `{"file": "work_graph.json", "reason": "ambiguous_owner"}`. Unreadable JSON → quarantined
`unreadable_json`. Missing file → nothing.
Each node whose `kind` is a fact kind (`outcome`, `stakeholder`, `skill`, `metric`, `decision`), with path
`workgraph.<node id>`, becomes evidence with `title` = the parent work node's `title` and `text` = the fact text.
`outcome` kind → `outcome` = text; `metric` kind → `metric_context` = text; other fields `None`. A fact with no work
parent adds issue `orphan_fact` and is not created.

## Legacy block (`extra={"legacy": ...}`)
`{"source": "profile" | "workgraph", "path", "kind", "legacy_user_id", "origin_sha256", "state": "legacy_unreviewed",
"migrated_at"}`. `kind` is one of `experience_bullet`, `project`, `profile_fact`, `skills`, or the fact kind.
`origin_sha256` is the SHA-256 of the canonical profile JSON (sorted keys) or of the work-graph file bytes.
Profile bullets add `"fields": {"company", "role", "start_date", "end_date"}` as stored. Work-graph facts add
`"private"` (bool), `"proposed_contribution"` (the ME→work `rel`, or `None`) and `"graph_source"` (the linked
source node text, or `None`).

## Rules
- Read `forge.db` read-only. No profile row → not migrated `{"field": "profile", "reason": "no_legacy_profile"}`.
- Idempotent: skip with reason `already_migrated` when the owner already has evidence with the same `legacy.path`
  and the same `source_sha256` (the hash of the text). Changed text at the same path creates a new staged record.
- `dry_run` writes nothing; created entries carry `evidence_id: None`.

# UC-03 Today shows pending work (PRD S01, §4.2)
`GET /api/workspace/summary` adds `pending_role_confirmations` (opportunities with status `unconfirmed`),
`undecided_sections` (sections with decision `None` in resumes without a release) and `sections_needing_resolution`
(of those, `needs_resolution` true). `next_actions` order:
1. `Review N staged career facts` → `#/evidence` (existing)
2. `Confirm the job description for N role(s)` → `#/opportunities`
3. `Decide N section(s) across M draft(s)`, plus ` (K need you to pick again)` when K > 0 → `#/resumes`
4. `Paste a job description` when there are no opportunities (existing)
5. `Continue learning` (existing)
