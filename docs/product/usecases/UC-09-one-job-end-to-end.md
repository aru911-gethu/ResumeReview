# UC-09 One job end to end

PRD refs: BUILD-SPEC-2026-12-01 section 4 (Slice 1). Oracle: `tests/test_uc09_one_job.py` (synthetic fixtures in
`tests/fixtures/uc09/`). Passes since S1.9 (no xfail mark).

## Goal
For one role, with AI off and with AI mocked, the owner gets an explained fit, a draft whose proposals follow
that fit, a reviewed PDF, a download with the application link and an application record. Every action can be
clicked twice without creating a duplicate.

## Context
Records involved (all in `workspace_store`, scoped by owner):
- `evidence` (facts): `staged`, `approved`, `rejected`, `revoked`, `disputed`.
- `opportunity`: JD, confirmed `requirements`, `matches` (the owner's fit), later `compensation` and
  `match_proposals`.
- `career_preferences` (S1.3): target pay; never sent to a model.
- `master_resume` and `resume` (draft with sections, alternatives, candidates and the `release`).
- `application`: stage history; `applied` needs `confirm_applied`.
- `model_call`: one per model call, no prompt text (UC-05).

## Flow
1. Add facts and decide them (approve, reject, or leave staged).
2. Add the role and confirm its requirements, each with a `kind` (`must`, `nice`, `other`).
3. Record the role's pay and the owner's target pay. Neither is ever put in a prompt.
4. Ask for fit proposals (`producer: "offline"` with AI off). Proposals never write the fit itself.
5. Save the owner's own classification; read the fit summary (counts and coverage).
6. Start a draft from a master résumé. A second click returns the same draft.
7. With AI on: tailor the draft. A second click replays without a model call.
8. Pick changed lines; each cites facts. The gate shows `review_notes` and `release_blockers` beside it.
9. Render a candidate PDF and release it. The release records every cited fact, staged ones marked.
10. Record the application, `prepared` then `applied` (owner confirms).
11. The job workspace shows the next step (`none` when nothing is left).
12. The trace links requirement, fact, line, release and application.
13. A fact that is later rejected makes the release stale; the Today queue leads with it.

## Rules

### S1.1 Every cited fact is recorded in the release
- One rule, `workspace_career.evidence_use`: a rejected, revoked or disputed fact supports nothing; any other
  fact is usable, and `confirmed` only when approved. `workspace_tailor.usable` calls it.
- `_readiness` records every usable cited fact in `fact_refs`. Approved: the existing four keys. Unconfirmed:
  plus `status` and `approval_id: null`.
- `_ref_problem`: a reference without `status` is treated as approved (old releases unchanged). An unconfirmed
  reference is fine when the fact is approved later, and stale when it becomes rejected, revoked or disputed, or
  its text hash changes.
- A changed line saved without fact IDs is linked by word overlap and marked `fact_link: "auto"`; it appears in
  `review_notes` until the owner confirms ("Yes, they do" sends `confirm_fact_link: true`) or sends other IDs.
- Owner decision O1, default built: `require_confirmed_facts_for_release = False`. When true, release (not
  render) returns 409 with `evidence_unconfirmed` per unconfirmed cited fact; the preview page lists those facts
  and confirms each one only after the owner ticks it.
- Tests: `tests/test_workspace_career.py` (S1.1 block), `test_restore_ignores_fact_link_key`.

### S1.2 Owner controls which facts go to a model
- Exclusions live in one per-owner record, kind `ai_fact_policy` (correction C1): excluding a fact never changes
  the fact's revision, so no release or match turns stale. Routes: GET `/ai/fact-policy`,
  PUT `/ai/fact-policy/{evidence_id}` `{excluded}`. The fact page has "Never send this fact to AI".
- `workspace_tailor._prompt_facts` is the only place fact text for a prompt is built: usable, not excluded, no
  statement of the owner's own pay in the fact (screened with `owner_pay`), approved public wording preferred, each line labelled `(confirmed)` or
  `(unconfirmed)`.
- Employer text (job description, requirement lines, listing text, title, employer) is screened with `has_pay`. A requirement line with pay wording is sent as `(line withheld: pay wording)` and its fit proposal is `unknown`; the fit matrix names only facts that were sent. Model notes (`reason`, `why`, `question`) are blanked when they carry pay, an instruction or hiring-odds wording. `suggest` on a line or answer that states the owner's own pay answers 422 before any model call.
- Known limit: the filter is a keyword filter, so a line whose subject is pay (for example "compensation analyst") is withheld too.
- Each tailor and suggest run is logged on the draft as `ai_runs` (newest 20, plus the newest tailor run when it is older): the fact IDs sent, the
  `model_call` id (`llm.last_call_id()`), the number proposed. No prompt or reply text is stored. The review
  screen shows "What AI was sent".
- Owner decision O3, default built: unconfirmed and private fact text may be sent under the `career_private`
  consent, as before; a "confirmed only" rule would be one line in `_prompt_facts`.
- Tests: `tests/test_workspace_tailor.py` (S1.2 block), `test_last_call_id_is_set_after_a_granted_call`.

### S1.3 Fit the owner confirms
- New module `workspace_fit.py`. No hiring probability, no ATS score, no blended number: work fit, salary fit
  and freshness are separate. Classifications are the owner's; only POST `.../matches` writes `matches`.
- Requirements carry `kind` (`must`, `nice`, `other`); readers use `.get("kind", "other")`. The legacy
  migrations are unchanged.
- Proposals: offline = keyword overlap (`tailor.link_facts`), every item `unknown` with candidate facts; model =
  purpose `fit`, requirement text plus `_prompt_facts` only, cleaned (unknown IDs dropped, a supporting class
  without a fact becomes `unknown`, skipped requirements filled in). Stored as `match_proposals` keyed by
  `input_sha256` (confirmation, producer, fact revisions); a repeat replays. Re-confirming drops them.
- Summary: counts per kind, coverage `(direct + 0.5 partial) / assessed`, only matches of the current
  confirmation count. Salary: `meets`, `below`, `unknown`, `not_comparable`; no conversion.
- Owner decision O2, default built: `allow_unconfirmed_facts_in_fit = False` (today's 409). When on, a staged fact
  may support a match; its reference carries `status`, and the summary counts it under
  `resting_on_unconfirmed_facts`. O4, default built: no target until the owner enters one.
- The role page shows the fit panel (counts, coverage, basis sentence, pay label, freshness), suggestion buttons,
  each suggestion's reason and candidate facts as tick boxes, and forms for role pay and target pay.
- Oracle aligned in this step: compensation uses `pay_period` and `basis:"employer_listed"`, preferences
  `{salary:{min,currency,pay_period}}`, fit counts under `work.counts.all`, proposals under `fit.proposals.items`.
- Tests: `tests/test_workspace_fit.py`.

### S1.4 Fit drives tailoring; repeat clicks are safe
- `tailor` reads the owner's matches for the draft's confirmation (`_fit_matrix`) and puts them in the prompt as
  `<fit_matrix>`; without them the prompt is the generic one and the reply says `fit_basis: "none"`.
- A proposal that serves only a real-experience, conceptual-knowledge or constraint gap is dropped. Kept
  alternatives record `serves`. A proposal that only asks a question becomes a section `open_question`, kept
  on save and used as the suggest question.
- Repeat clicks: the tailor input hash (confirmation, matches, lines, fact revisions) is checked before the model;
  a repeat replays with no call unless `force`. A second "start draft" for the same role, confirmation and master
  returns the existing unreleased draft (`created: false`, 200); `new: true` starts another.
- Screens: "Already tailored ... Run again", the generic-suggestions notice with a link to the role, "Serves:"
  on each AI alternative, and on Quick start a notice with "Open it" and "Start another draft" (the spec asks to
  navigate straight to the existing draft; the notice keeps the "start another" choice visible instead).
- Oracle aligned: the fake model uses `requirement_indexes` (the proposal field), not `serves`.
- Tests: `tests/test_workspace_tailor.py` (S1.4 block).

### S1.5 Budget and write integrity
- `llm._reserve` reads today's usage, checks both caps and writes the `model_call` record in one transaction;
  a second reservation waits (BEGIN IMMEDIATE), so two calls at once cannot both pass a cap. A blocked
  reservation writes nothing. The transaction closes before anything is sent.
- `llm.call_json` refuses to run inside an open store transaction (it would hold the lock across the network
  call). No transaction is open during a model call; the UC-09 fake model asserts it.
- In answer-mode `suggest`, the staged fact from the answer and the new alternatives are written in one
  transaction after the model replied: a failure in either leaves neither.
- Tests: `test_budget_reservation_is_atomic_under_concurrency`, `test_token_budget_reservation_is_atomic_under_concurrency`,
  `test_call_json_inside_an_open_transaction_is_refused` and two more in `tests/test_ai_consent.py`;
  `test_failed_append_leaves_no_orphan_fact` and three more in `tests/test_workspace_tailor.py`.

### S1.6 Flags and screen text say what the code does
- `/capabilities` and `/summary` derive their AI flags from the owner's AI state (no provider or backend name);
  `features.network_discovery` follows enabled, acknowledged fetchable sources; discovery capabilities count
  today's network requests. `automatic_crawling` stays false until UC-11 S2.4.
- Screen text now states the D-12 gate (title is a private label; changed headings must be standard; changed
  lines need a linked fact and grounded numbers), what a staged fact can already do, how discovery fetches, and
  the O2 matching rule (unconfirmed candidate facts are disabled while O2 is off).
- The review never decides for the owner: untouched undecided lines are saved as `defer`, with a "Keep my
  original for the N undecided lines" button; "ask AI for another version" selects nothing.
- "Review latest and keep my edits" lists the sections it will reapply, takes fact links from the latest
  revision, and sends a changed text unlinked so the server links it again as automatic.
- The approved-wording panel on the compare screen stays (still used) and is labelled optional.
- Tests: `tests/test_workspace_home.py`, `tests/test_workspace_discovery.py`, `tests/test_workspace_ui_contract.py`
  (S1.6 tests).

### S1.7 One screen per job
- GET `/opportunities/{id}/workspace` returns the role, its fit, drafts, releases, applications and the next
  step. It is read-only: it never creates a draft, fit or proposal.
- `next_step` is one ordered list of rules, first match wins: confirm the JD; an application past `prepared`
  means nothing left (`none`); a stale role; assess fit; create a draft; record the application for a current
  release; review lines; approve a validated PDF; render (blocked when the PDF service is down). Only the newest
  draft of the current confirmation drives it; a release counts only while it is not stale and the text has not
  changed since approval.
- Each draft row has `current` (the one draft that drives the next step) and `confirmation_current` (bound to the current confirmation).
- The page `#/opportunities/<id>` has tabs Overview, Requirements and fit, Résumé, PDF and apply, History. The
  employer link opens a new tab and records nothing. The application form is the existing one, reused.
- Reserved IDs under `opportunities`: `discovery`, `evaluate`, `inbox` (S2.2).
- Tests: `tests/test_workspace_fit.py` (S1.7 block), `tests/test_workspace_ui_contract.py` (routing, employer link).

### S1.8 "Why is this line here?"
- GET `/opportunities/{id}/trace` joins, per requirement, the owner's match, the facts behind it (from the match
  and from the linked lines), the changed lines that serve it (the chosen version's `serves`, else a shared
  fact), the approved PDFs whose stored document carried such a line, and the applications that sent them.
  Changed lines that serve no requirement are listed under `unlinked_lines`, with their PDFs and applications,
  so nothing is unexplained.
- GET `/evidence/{id}/uses` lists the matches, lines, PDFs (with the fact's status at release), applications and
  AI runs that used one fact.
- Both are read-only and store nothing. Rule BR-06: a line is never evidence; there is no "supported by lines".
- Screens: "Why?" per requirement on the job's fit tab, "Why this line?" on changed review cards, and "Where this
  is used" on the fact page before the decision buttons ("Rejecting this marks N approved PDFs as needing review").
- Tests: `tests/test_workspace_fit.py` (S1.8 block).

### S1.9 Today as a decision queue; pilot numbers
- `/summary` adds `queue`: eight kinds in a fixed order (what blocks an application first), oldest first inside a
  kind, each linking to the record (or its role), capped at 30 with `queue_truncated`. No score, no model.
  `next_actions` and the other existing keys are unchanged. Today shows the queue under "Needs you".
- `workspace_fit.current_release` (a release that is not stale and whose text has not changed) is shared by
  the job page and the queue.
- `/metrics/pilot`: per released draft, elapsed minutes from creation to the first approved PDF and the line
  decisions as released (from `store.history`); totals with the median. Shown under Settings as "Pilot
  numbers", with "Not working time. Your own records only."
  A draft holding 20 AI runs (older runs are trimmed) gets `ai_accepted_share: null` and `ai_accepted_share_note`.
- The UC-09 oracle passes in both runs from this step; its `xfail` marks were removed here (S1.10 step 1) so that
  no commit leaves a strict XPASS in the suite.
- Tests: `tests/test_workspace_home.py` (S1.9 block).

## Fixtures
- `jd.txt`: made-up TPM role, six requirement lines, one line that tries to instruct a model, no pay line.
- `master.json`: header, summary, skills, one role with four bullets.
- `facts.json`: f1 to f4 approved, f5 and f6 staged, f7 rejected, f8 staged and holds pay text.

## Oracle notes
The walk is written against the shapes the build spec gives for S1.1 to S1.9; where a later step fixes an exact
field name, the walk is aligned in that step's commit and the change is named in its report.
