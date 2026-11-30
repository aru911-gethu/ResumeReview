# UC-04 proofcv data into the workspace

PRD refs: TECHNICAL-DESIGN §13.2 (legacy data → staged, `legacy_unreviewed`), CE-01, CE-02, CE-04, CE-07, RS-01,
AP-01, OP-10. Oracle: `tests/test_proofcv_migration.py`. Repo audit: `docs/product/REPO-REUSE-AUDIT.md` §A.

## Interface (new module `src/forge_resume/legacy_proofcv.py`)
`migrate_proofcv(owner, root, *, dry_run=False, exclude_companies=()) -> report` where `root` is the proofcv
checkout. Report: `{"dry_run", "created": [{"path", "kind", "id"}], "skipped": [{"path", "reason"}],
"not_migrated": [{"field", "reason", "count"}], "issues": [{"code", "path"}]}`. `kind` is `evidence`,
`opportunity` or `master_resume`; `id` is `None` in a dry run.
CLI: `forge migrate-proofcv --path P --owner M [--exclude-company NAME ...] [--dry-run]` prints the report as JSON.
API: `GET /api/workspace/masters` lists the owner's `master_resume` records.

## Cards: `work_repo/cards/*.md` → one staged private evidence each, path `proofcv.cards.<id>`
- YAML front matter between the first two `---` lines (`yaml.safe_load`). Missing or invalid → issue `invalid_card`.
- `title` = `public_title` (else the id). `period` = `period` as a string (else `None`).
- `text` = the `## Detail` section (up to the next `## `), stripped. Without one, `text` is the card summary
  (`public_title`, `Period: <period>`, then one `- name: delta (scope)` line per public metric) and `kind`
  is `card_summary` instead of `card`.
- `metric_context` = `"; "`-joined `name: delta (scope)` of metrics with `public: true`, else `None`.
- **Never migrated:** the `## Private` section and non-public metrics. They are reported once as
  `{"field": "cards.private_sections", "reason": "private_stays_in_proofcv", "count": n}` and
  `{"field": "cards.private_metrics", "reason": "private_stays_in_proofcv", "count": m}` (only when n or m > 0).
- `legacy` = `{"source": "proofcv_card", "path", "kind", "card_id", "roles", "skills", "domains", "tier",
  "state": "legacy_unreviewed", "migrated_at"}`.

## Bullets: `work_repo/bullets.jsonl` → one staged private evidence each, path `proofcv.bullets.<id>`
`title` = its card's `public_title` (else `card_id`), `text` = the bullet text exactly as stored.
`legacy` = `{"source": "proofcv_bullet", "path", "kind": "bullet", "card_id", "role_lens", "keywords",
"proofcv_status": <its source field>, "state": "legacy_unreviewed", "migrated_at"}`. Status is still `staged`.

## Evidence idempotency and duplicates
Same `legacy.path` and same text hash already present → skipped `already_migrated`. The same text under another
path (from any source, including earlier in this run) → skipped `duplicate_text`.

## Tracker: `data/state/tracker.jsonl` → one unconfirmed opportunity per job, path `proofcv.tracker.<company>|<title>`
- Rows are grouped by stripped `company` and `title` (path lower-cased). A company in `exclude_companies`
  (case-insensitive) → skipped `excluded_company`.
- Opportunity data matches UC-01's shape (`status: "unconfirmed"`, `confirmation: None`, empty requirements),
  `jd.text` = `""` with issue `jd_missing`, `url` = the last non-empty `url` (else `None`).
- `lens`: title containing "product" → `technical-product-manager`; else containing "program" →
  `technical-program-manager`; else `None` with issue `lens_unknown`.
- `legacy` = `{"source": "proofcv_tracker", "path", "history": [{"ts", "status", "source"}] sorted by `ts`,
  "last_status", "applied_at" (first non-empty), "state": "legacy_unreviewed", "migrated_at"}`. No application
  record is created: there is no released package to link (AP-01).
- Salary fields are not copied: `{"field": "tracker.salary", "reason": "salary_not_copied", "count": rows}` when
  any row has a salary value.
- Already present (same `legacy.path`) → skipped `already_migrated`.

## Master résumés: `assets/resume_master/0*.md` (not `*.bak.md`) → kind `master_resume`, path `proofcv.masters.<file>`
`{"name": <file stem without the leading number, underscores as spaces>, "lens": product / program in the name
→ that lens else None, "source": {"file", "text", "sha256"}, "sections": [...], "legacy": {...}}`.
Sections: lines before the first `## ` form one section with heading `""`, minus a leading `# ` on its first line.
Each `## X` starts a section with heading `X`, where heading text stops at the first `**` and anything after it
joins the body. Each `### ` line starts a new section with heading `""` that keeps the `### ` line (without the
marks) as its first line, except that a `## ` section with no body yet absorbs its first `### ` block. Bodies are
stripped and empty sections are dropped. Section ids `m-<n>` in order. Idempotent by path and text hash.

## Screens
- Resume Studio, new draft: "Start from a master résumé" pre-fills the sections (heading, original text).
- Opportunity detail: when `legacy.history` exists, show "From your earlier tracker" with the status timeline.
