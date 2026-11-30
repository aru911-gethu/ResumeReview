# UC-01 Legacy review migration into Resume Studio

PRD refs: TECHNICAL-DESIGN §13.2 step 4 ("Reviews become draft revisions"), RS-01, RS-04, OP-10.
Acceptance: DELIVERY-PLAN A05.2 (missing AI text → `needs_resolution`), A22.1 (owner scoping, quarantine),
A22.3 (corrupt choice does not abort or invent text). Oracle: `tests/test_legacy_review_migration.py`.
The tests are fixed; an implementation must pass them without editing them.

## Goal
Turn each legacy review file `data_dir/reviews/<legacy_user_id>/<name>.json` into one **unconfirmed opportunity**
and one **Resume Studio draft** owned by a chosen workspace owner. Nothing is approved, nothing is invented,
source files are never modified, and a re-run is idempotent.

## Interface (new module `src/forge_resume/legacy_reviews.py`)
- `class LegacyReviewError(Exception)` with attribute `reason` (str). Raised for a whole-file problem.
- `plan_review(doc, *, file_name, legacy_user_id, source_sha256) -> {"opportunity": dict, "resume": dict, "issues": list}`
  Pure; writes nothing. `resume["opportunity"]["id"]` is `None` in a plan.
- `migrate_reviews(owner, legacy_user_id, *, dry_run=False) -> report` where report is
  `{"dry_run", "migrated": [{"file", "opportunity_id", "resume_id"}], "skipped": [{"file", "reason"}],
  "quarantined": [{"file", "reason"}], "issues": [{"file", "code", "item_index", ...}]}`; lists sorted by file.
- CLI: `forge migrate-reviews --legacy-user N --owner M [--dry-run]` prints the report as JSON.

## Whole-file rules
- Read only `*.json` in that one legacy user's folder (missing folder → empty report).
- Unparseable JSON → quarantined `unreadable_json`. Missing `profile.base` string or `review.items` list →
  `invalid_structure`. Role mapping: `PM` → `technical-product-manager`, `TPM` → `technical-program-manager`;
  anything else → quarantined `unknown_lens`. Quarantined files write nothing.
- `source_sha256` = SHA-256 hex of the file bytes. If any existing opportunity or resume of that owner has
  `legacy.source_sha256` equal to it → skipped `already_migrated`.
- `dry_run` computes everything but writes nothing; migrated entries carry `None` ids.
- Opportunity and resume for one file are created in one `workspace_store.transaction()`.

## Opportunity record (kind `opportunity`)
Same shape as `workspace_career._create_opportunity` output: `title`, `company`, `lens`, `url: None`,
`url_fetched: False`, `discovery_origin: None`, `jd: {text, sha256: store.content_hash(text), received_at,
untrusted: True, immutable: True}`, `status: "unconfirmed"`, `proposed_requirements` = `review.meta.reqs[*].text`
as `{"index", "text", "quote": None}`, `requirements: []`, `confirmation: None`, `confirmations: []`,
`matches: []`, `matches_confirmation_id: None`, `match_history: []`, plus `legacy` (below).
Empty or missing JD text is allowed and adds issue `jd_missing` (item_index `None`).

## Resume record (kind `resume`)
`title` = `"<company> — <job title>"`, `opportunity` = `{"id", "confirmation_id": None, "jd_sha256", "lens"}`,
`sections`, `quality: "unevaluated"`, `release: None`, `releases: []`, `status: "legacy_unreviewed"`, `legacy`.

`legacy` (on both records) = `{"source": "review_json", "file", "source_sha256", "legacy_user_id", "migrated_at"}`;
the resume's `legacy` also has `"unplaced_suggestions"`, `"issues"` and `"scores": {"before", "now", "cap",
"basis": "legacy_estimate_not_evaluated"}`.

## Sections (line based, deterministic)
1. Normalise `\r\n` to `\n`; split base into lines (0-based index).
2. Items are processed in index order. An item with a string `find` is **anchored** only if `find` equals a run of
   whole consecutive lines that occurs exactly once. Otherwise issue: `anchor_not_found` (no occurrence),
   `anchor_ambiguous` (more than one whole-line occurrence), `anchor_not_line_aligned` (occurs only inside lines),
   `anchor_overlap` (its lines intersect an earlier anchored item). `find: null` → `new_line_not_migrated`.
3. Every non-anchored item goes to `legacy.unplaced_suggestions` as `{"item_index", "label", "find", "after",
   "text": cleaned a, "reason": <issue code>}`.
4. Anchored item → section `id "rv-<item_index>"`, `heading ""`, `original_text` = the anchored lines joined by `\n`.
   Remaining lines form **plain** sections of maximal runs, with leading and trailing blank lines removed, all-blank
   runs dropped, `id "base-<first non-blank line index>"`, `heading ""`, no alternatives.
   Sections are ordered by line position. Joining all `original_text` keeps every non-blank base line in order.
5. Every section has `selected_text`, `fact_ids: []`, `decision: None`, `alternatives`, `needs_resolution`, `legacy`.
   Plain sections: `alternatives: []`, `needs_resolution: False`, `legacy: None`.
6. Alternatives for an anchored item: recommended `a` first as `{"id": "rec", "origin": "legacy_recommended"}`,
   then `alts[i].t` as `{"id": "alt-<i>", "origin": "legacy_alternative"}`. Each also has `text` (with `[[` and `]]`
   removed), `score` (float or `None`) and `needs_input` (True when text contains `{n}`-style placeholders
   `\{[^{}]*\}`). Drop empty texts, texts equal to `original_text`, and later duplicates of a text (the `id` keeps
   the original alt index).
7. Section `legacy` = `{"item_index", "label": l, "why", "serves", "question": q, "base_score": float|None,
   "choice": {"raw", "resolution", "text"}}`.

## Legacy choice → selection (never an approval: `decision` stays `None`)
`selected_text` = resolved text, else `original_text`. `choice.text` = resolved text or `None`.
`needs_resolution` = resolution is `needs_resolution`.

Forge format `{"choices": {idx: value}, "custom": {idx: text}, "ai": {idx: [texts]}?}`:
`"b"` or `"skip"` → original (`resolved`); `"a"` → the `rec` alternative; `"<k>"` digits → alternative `alt-<k>`;
`"custom"` → non-empty `custom[idx]`; `"ai-<N>"` → `ai[idx][N]` if stored. Missing target text → `needs_resolution`.
A target whose `needs_input` is True → `needs_resolution` (issue `placeholder_unfilled`). Non-string value →
`needs_resolution` + issue `corrupt_choice`. Key not an integer → issue `corrupt_choice` (item_index `None`).
Key for a non-existent or non-anchored item → issue `choice_for_missing_item`.

Vercel format `{"st": {idx: {...}}}`: `{"c": True}` alone → `rec` text, resolution `inferred_from_legacy_flag`;
`c` False or absent with no other keys → original, `inferred_from_legacy_flag`; any of `alt`, `v`, `n` present →
`needs_resolution` (ambiguous variant semantics). A non-dict entry → `corrupt_choice`.

No decisions (`None`), or no entry for an item → original, resolution `no_legacy_decision`, `choice.text` `None`. Unrecognised decisions shape → issue
`corrupt_decisions` (item_index `None`) and every anchored section `needs_resolution`.

## Resume Studio must keep the new data
`workspace_career._checked_sections` (PATCH) must carry `alternatives` and `legacy` forward unchanged, and set
`needs_resolution` to False once the user sends a decision. A history restore to an undecided revision (decision
`None`) keeps `needs_resolution` as it was. Records without these keys keep exactly their six keys.
