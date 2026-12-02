# UC-11 A daily job inbox

PRD refs: BUILD-SPEC-2026-12-01 section 6 (Slice 2). Builds on UC-07 (discovery), UC-09 (fit, job page, Today
queue) and UC-10 (routing, background queue). Oracle: `tests/test_uc11_job_inbox.py` (network faked as in
`tests/test_discovery_connectors.py`); passes since S2.6.

## Goal
Each day the owner opens one list of roles from the sources they registered, sees why each role is there
(constraints, salary against their target, freshness, evidence overlap), triages it, and sends the chosen ones
into the UC-09 flow. Nothing is applied to, and nothing is fetched from a source the owner did not register and
acknowledge.

## Context
Records (owner-scoped, `workspace_store`): `discovery_source`, `discovery_run`, `discovery_raw_listing`,
`discovery_group` (gains `triage`), `discovery_intent`, new `discovery_check` (S2.1), new
`discovery_model_rank` (S2.3); `opportunity` (UC-09) created unconfirmed by prepare; `career_preferences`
(target pay, never sent to a model).

## Flow
1. Register sources; only enabled, terms-acknowledged sources with an official API (`FETCHABLE`) are fetched.
2. "Check sources now" fetches every due source once; a second check inside the interval makes no request.
3. The inbox lists the search's ranked groups in the deterministic rank order, with triage, salary fit,
   freshness, evidence overlap and, when asked, an AI opinion that never reorders the list.
4. The owner saves, dismisses or selects rows (If-Match on the group).
5. Prepare turns up to 5 selected rows into unconfirmed roles; the UC-09 job page takes over.
6. A daily scheduled check (owner-created scheduler entry, O5) runs through the background queue.
7. Today shows new inbox roles and failed source checks after the UC-09 kinds.

## What this use case adds
| Kind | Item | Step |
|---|---|---|
| Setting | `discovery_min_check_interval_hours` (env `FORGE_DISCOVERY_MIN_CHECK_INTERVAL_HOURS`, default 6, O5) | S2.1 |
| Record | `discovery_check` `{started_at, finished_at, trigger, force, results, network_requests, new, new_version}` | S2.1 |
| Route | POST `/discovery/check` `{force}` → 201; GET `/discovery/checks?limit=10` | S2.1 |
| Field | group `triage` `{state: new|saved|dismissed|selected, at, actor, note}` (absent reads `new`) | S2.2 |
| Route | POST `/discovery/groups/{id}/triage` (If-Match); GET `/discovery/inbox?intent_id&include_dismissed` | S2.2 |
| Function | `workspace_fit.keyword_overlap`; `workspace_discovery.model_rank`; purpose `rank` in area `job_search` | S2.3 |
| Record | `discovery_model_rank` keyed by `input_sha256` | S2.3 |
| Route | POST `/discovery/inbox/model-rank` `{intent_id, force}` | S2.3 |
| Handler | `discovery.rank` (uses_model, purpose `rank`, max_attempts 1); `discovery.daily_check` | S2.3, S2.4 |
| CLI | `forge discover-run --owner N [--date YYYY-MM-DD]` (idempotency key `discover:N:YYYY-MM-DD`) | S2.4 |
| Feature | `features.scheduled_source_checks` | S2.4 |
| Route | POST `/discovery/prepare` `{group_ids (≤5, O11), lens, master_id?, intent_id?}` | S2.5 |
| Queue | Today kinds `inbox_new`, `source_check_failed` after the UC-09 kinds | S2.6 |
| Frontend | `JobInboxPage.tsx` at `#/opportunities/inbox` (`inbox` already reserved) | S2.2–S2.5 |

Existing tests that could be affected: `tests/test_workspace_discovery.py` (rank keys pinned at about line 330),
`tests/test_discovery_connectors.py` (fetchable set, `network_fetch` method), `tests/test_ai_consent.py`
`test_catalogue` (new purpose), `tests/test_ai_routing.py` `test_every_purpose_has_exactly_one_area`,
`tests/test_workspace_ops.py` `test_register_all_is_repeatable` (handler list), `tests/test_workspace_home.py`
queue order tests.

## Rules
### S2.1 Check all due sources in one call
- `check_sources(owner, force, trigger)` decides per source before fetching: not in `FETCHABLE` →
  `manual_source`; not enabled → `source_disabled`; not acknowledged → `CONNECTOR_BLOCK`; attempted within the
  interval (`discovery_min_check_interval_hours`, default 6, O5, never below the 5-minute `force` floor; 5 minutes with `force`) → `checked_recently`
  with `next_due_at`; over 25 in one call → `batch_limit`. The anchor is `last_attempt_at`, so a failing source
  is not retried in a loop. Each source is fetched on its own; one failure (even an exception) never stops the
  others.
- One `discovery_check` record per call: results, `network_requests`, `new`, `new_version`, trigger, force.
  An empty check (nothing due) is still recorded.
- Routes: POST `/discovery/check` `{force}` → 201; GET `/discovery/checks?limit=10`, newest first.
- Tests: `tests/test_discovery_inbox.py` (S2.1).
### S2.2 Triage and the inbox
- Groups carry `triage` `{state, at, actor, note}`; new groups (also from unmerge) start with `None`, which
  reads as `new`. POST `/discovery/groups/{id}/triage` needs If-Match (428 without, 404 for another owner) and
  returns the group view with an ETag. Triage never creates a role, an application or a stage change.
- `inbox(owner, intent_id, include_dismissed)` keeps the `rank` order (no second score) and adds `triage`,
  `is_new` (first seen after the check before the latest one; false with fewer than two checks), `salary_fit`
  (listing pay as `employer_listed`, no conversion), `freshness` and `opportunity_id` (a role made from any
  member listing). Dismissed rows are hidden unless asked for; `counts` always include them.
- Screen: `#/opportunities/inbox` with a search picker, "Check sources now", tabs New, Saved, Selected,
  Dismissed, and per-row Save, Select, Dismiss, Back to new, and "Open the job" when a role exists.
- Tests: `tests/test_discovery_inbox.py` (S2.2).
### S2.3 Evidence overlap; optional AI ranking of the short list
- `workspace_fit.keyword_overlap` counts the listing's words of four letters or more shared with the owner's
  usable facts (`basis: keyword_overlap`, score 0 to 1, at most 12 terms, `matched_count` the full number). The inbox fills `evidenced_fit` with it;
  `rank` is unchanged. The screen says "Shares N terms with your facts. Not an assessment."
- New purpose `rank` (area `job_search`). `model_rank` sends the first 20 ranked groups (title, employer, listing
  text cut to 1,500 characters after dropping every sentence about pay and every line that tries to instruct a
  model) and the facts block from `_prompt_facts`; no salary, no preferences. The reply is cleaned (unknown
  groups and fact IDs dropped, missing groups `unknown`, reasons with an instruction, pay wording or hiring-odds wording blanked) and stored as
  `discovery_model_rank` keyed by intent, listing hashes, fact revisions and the filter version (`RANK_FILTER`); a repeat replays without a call, and the opinion is made again when the filter version changes.
  Failure returns `degraded` and the list stays deterministic. The AI opinion never reorders the list. A search that ranks no group returns `not_requested` (reason `no_listings`) without a call.
- Background: handler `discovery.rank` (uses_model, purpose `rank`, max_attempts 1). A degraded opinion ends the task `failed` with its reason code and no result id.
- Screen: "Ask AI for an opinion" when AI is on; each row shows "AI opinion" next to the deterministic reasons.
- Tests: `tests/test_discovery_inbox.py` (S2.3); `test_catalogue` and `REGISTERED_KINDS` updated.
### S2.4 The daily check, unattended
- Handler `discovery.daily_check` (no model, `max_attempts=2`) runs `check_sources(trigger="scheduled")` and
  then `catch_up` (reminders). It respects the minimum interval like a manual check.
- `forge discover-run --owner N [--date YYYY-MM-DD]` (function `cli.discover_run`) queues it with the
  idempotency key `discover:N:YYYY-MM-DD` (UTC date), so a second run on the same day returns the same task. The
  worker (`python -m forge_resume.workspace_worker run`) executes it. The owner creates the scheduler entry
  (O5); none is created here. README gives the command line.
- `features.scheduled_source_checks` is true when a scheduled check ran in the last 48 hours;
  `automatic_crawling` stays false. The discovery page says reminders never fetch.
- Tests: `tests/test_discovery_inbox.py` (S2.4); `REGISTERED_KINDS` updated.
### S2.5 From selected rows to prepared roles
- POST `/discovery/prepare` `{group_ids (1 to 5, O11), lens, master_id?, intent_id?}`: per group, in one transaction, a group
  whose listing already has a role is `already_prepared`; otherwise the most recently checked member listing
  without an evaluation block becomes an unconfirmed role through `career._create_opportunity` (which already
  checks version, hash and freshness and writes the listed pay as `employer_listed`), the group's triage
  becomes `selected`, and `master_id` is kept on the role as `prepare`. A stale or missing listing is `blocked`
  with its reason and the rest continue. Unknown lens 422; unknown master 404. No model call; no application;
  no stage change.
- The one-click "Create draft from [master]" on the job page is not built (the step does not specify the
  `next_step` change); the master is stored for it.
- Screen: Selected tab has lens and master pickers and "Prepare N selected roles" (disabled above 5), then
  the outcomes with links to each job.
- Tests: `tests/test_discovery_inbox.py` (S2.5).
### S2.6 Today, docs, close
- Today's queue gains `inbox_new` (one item with a count: untriaged groups first seen after the check before the
  latest one, across all searches) and `source_check_failed` (one per source whose latest run failed; it clears
  after a later success), both after the UC-09 kinds.
- The oracle passes with AI off and with the model mocked: check, a repeated check with zero requests, the inbox
  in rank order, triage, the cached AI opinion that never reorders and never sees pay or instruction text,
  prepare twice (one unconfirmed role, no application), the job page's next step, and Today.
- Never in this slice: applying, filling forms, logging in to a job site, scraping a site with no official API,
  or using `firecrawl_key` / `apify_token` for discovery.

## Spec gaps (from the two planning views)
1. Line numbers in the steps are about 18 lines behind the code (UC-09/UC-10 landed first); functions are found by name.
2. S2.1: `fetch_source` checks terms before `enabled`; when both fail the reason reported is `source_disabled`
   (step order). `CONNECTOR_BLOCK` is a sentence; the result carries it as `reason` (step text) — a short code
   may be wanted. Two simultaneous checks can both read an old `last_attempt_at` (no lock). `fetch_source` can
   raise; each source is wrapped so one failure does not stop the others. An empty check (nothing due) is
   still recorded. Batch order: source creation order.
3. S2.2: `rank` returns `ranked`, not `items`; the inbox maps it. `unmerge` also creates groups (triage `None`).
   Listing salary has no `basis`; `employer_listed` is added before `salary_fit`. `is_new` needs two checks, so
   on the first day nothing reads as new. Open: does a dismissed group come back on a new listing version?
4. S2.3: listing text sent to a model may contain pay; pay lines are removed with the same filter as facts
   before sending (beyond the step). The rank cache key has no consent or model setting. Staged facts are sent
   labelled unconfirmed (O3 default). `capabilities.model_ranking` is left as is.
5. S2.4: the date in the idempotency key is a UTC date (an IST run before 05:30 counts for the previous day).
   O5 (interval) is not answered; the owner creates the scheduler entry.
6. S2.5: `OpportunityIn` uses `company`, `jd`, `url`, `discovery_*`; `_create_opportunity` already writes the
   compensation with `basis: employer_listed`, so prepare does not write it again. `PrepareIn` had no
   `intent_id`; the evaluable variant was chosen without a search's hard constraints. Review fix A5: optional `intent_id` (404 if unknown) makes each group use rank's `evaluable_variant_id` while still usable, and each result row names the copy used as `raw_listing_id`. The "Create draft from
   [master]" one-click needs a `next_step` change the step does not specify. Aggregator salaries (Adzuna) are
   labelled `employer_listed` as the step says. O11 (batch cap) not answered: 5.
7. S2.6: `inbox_new` counts groups first seen after the previous check, across all searches (the step defines
   "new" per search only).

## Fixtures
Inline in the oracle: a Greenhouse board with two roles (one carries a pay line and a line that tries to
instruct a model), a Lever board that fails, a Freehire source never acknowledged, a manual source.
