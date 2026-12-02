# UC-12 From shortlist to mock interview

PRD refs: BUILD-SPEC-2026-12-01 section 7 (Slice 3). Builds on UC-09 (release, application, job page, Today) and
UC-10 (routing). Oracle: `tests/test_uc12_interview.py`, marked `xfail(strict=True)` until S3.4.

## Goal
When the owner records that an employer shortlisted them, the app builds an interview pack from the exact PDF
that was sent and the confirmed JD, runs a mock interview question by question, and gives feedback that cites
the owner's facts. Nothing in it changes a résumé, a fact or an application stage unless the owner says so.

## Context
`application` (stage history; gains `shortlisted`), `resume_release` (the sent `document`, `fact_refs`),
`opportunity` (confirmations, matches), new `interview_pack` and `interview_attempt` records, `evidence`
(facts; an answer becomes one only through save-as-fact, staged and private), `model_call`.

## Flow
1. The owner records `shortlisted` on a confirmed application (never automatic, O7).
2. The job page's next step becomes "prepare interview"; Today lists `interview_prep`.
3. The owner builds a pack (template, no model; or model behind the grant): role, résumé-line, gap and
   behavioural questions with talking points that each cite a fact. A repeat returns the same pack.
4. Mock interview: one question at a time; attempts are append-only; the owner's own verdict works with AI off.
5. With AI on: feedback per attempt (purpose `interview_feedback`); numbers no cited fact supports are
   flagged by the server whatever the model says. No score, no hiring prediction.
6. Save an answer as a fact: staged, private.

## What this use case adds
| Kind | Item | Step |
|---|---|---|
| Stage | `shortlisted` between `applied` and `interviewing` (backend `Stage`, `APPLICATION_STAGES`, contract file) | S3.1 |
| Module | `workspace_interview.py` (`build_pack`, `pack_view`, attempts), mounted in `main.py` | S3.2 |
| Record | `interview_pack` (see S3.2 shape), `interview_attempt` (see S3.4 shape) | S3.2, S3.4 |
| Route | POST/GET `/applications/{id}/interview-pack`; GET `/interview-packs/{id}`; PUT `/interview-packs/{id}/notes` | S3.2, S3.3 |
| Route | POST/GET `/interview-packs/{id}/attempts`; POST `/interview-attempts/{id}/self-review` / `feedback` / `save-as-fact` | S3.4 |
| Purpose | `interview_feedback` (`jd_public`, `career_private`, `answers`) in area `interview` | S3.3 |
| next_step | rule `prepare_interview` before "application recorded"; `STEP_CODES` gains it | S3.2 |
| Queue | `interview_prep` right after `release_stale` | S3.4 |
| Frontend | Interview tab on the job page (conditional), mock interview view | S3.2, S3.4 |

Existing tests that could be affected: `test_workspace_ui_contract.py::test_stage_list_matches_backend_literal`
(order matters), `test_workspace_career.py` stage parametrize, `test_workspace_fit.py::test_next_step_walks_the_job`
(STEP_CODES), `test_ai_consent.py::test_catalogue`, `test_workspace_home.py` `QUEUE_ORDER`.

## Rules
### S3.1 The shortlisted stage
- `shortlisted` sits between `applied` and `interviewing` in the backend `Stage`, `APPLICATION_STAGES` and the
  frontend contract file (the contract test compares the ordered list). Like `interviewing`, it needs the owner's
  confirmation that they applied (`confirm_applied`, now or earlier) and is recorded in the history with actor,
  time and `explicit_user_action`. Nothing sets it automatically (O7 default).
- Tests: `test_shortlisted_needs_a_confirmed_application`, `test_shortlisted_is_recorded_in_history_with_actor_and_time`.
### S3.2 The interview pack
- `workspace_interview.build_pack` needs an application at `shortlisted` or `interviewing` (409 otherwise) and its
  release (409 `released package is no longer available`). It binds to what was sent: line text from the release
  `document`, the facts a line cited from the draft revision at the released `resume_revision` (gap 2), requirements
  and matches of the package's confirmation (gap 3). It never changes the application.
- Template producer, no model call: role questions for `must` then `nice` requirements (up to 10; one that is also
  a gap, such as a `none` or `adjacent` match, is asked in both groups, gap 5); résumé-line questions for released lines that cite facts and contain a
  number (up to 6); gap questions for matches `none` or `adjacent` or gap type `real-experience` or
  `conceptual-knowledge` (up to 5), each with no talking point and the note "No fact of yours covers this."; five
  fixed behavioural questions; five fixed questions to ask; `company_notes` null, no `company` question (gap 6).
- A talking point is a usable fact's title and first sentence with its ID (`career.evidence_use`: rejected, revoked
  and disputed facts are never used). No score, no hiring prediction.
- `input_sha256` covers release, confirmation, producer `template` and the cited facts' revisions (gap 7). The same
  hash returns the current pack (200, `created:false`) unless `force`; a new pack (201) marks the current one
  `superseded` in the same transaction. Until S3.3 a `model` request is served by the template producer and stored
  as `producer:"template"` with `fallback_reason`.
- `pack_view` adds `stale_reasons`: the release's reasons, "a cited fact changed", "the JD was confirmed again after
  this PDF". Reading changes nothing.
- Job page: `next_step` gives `prepare_interview` (`#/opportunities/<id>/interview`) for an application at
  `shortlisted` or `interviewing`, before "application recorded"; "Continue your mock interview." once the
  application has a current pack (`has_pack`, gap 4). The Interview tab shows only when such an application exists.
- Tests (`tests/test_workspace_interview.py`): `test_pack_binds_to_the_sent_release_not_the_draft`,
  `test_pack_needs_shortlisted_or_interviewing`, `test_pack_is_reused_until_inputs_change`,
  `test_new_pack_supersedes_the_old_one`, `test_template_pack_makes_no_model_call`,
  `test_gap_question_has_no_invented_talking_point`, `test_pack_never_uses_rejected_or_revoked_facts`,
  `test_pack_reports_stale_when_a_cited_fact_changes`, `test_pack_uses_the_confirmation_that_was_sent`,
  `test_pack_routes_are_owner_scoped`, `test_next_step_prepares_the_interview`, `test_main_app_mounts_the_pack_routes`.
### S3.3 AI questions and answer feedback
To be filled in when S3.3 lands.
### S3.4 The mock interview
To be filled in when S3.4 lands.

## Spec gaps (from the two planning views)
1. Line numbers are stale (UC-09 to UC-11 landed first); functions are found by name.
2. S3.2: a release `document` holds `{id, heading, selected_text}` only, so "a released line that cites
   facts" cannot be read from it. Built: the cited fact IDs come from the draft's immutable revision history at
   the released `resume_revision` (`store.history`), never from the live draft; the text comes from the
   release `document`.
3. S3.2: the package's confirmation is `package.opportunity.confirmation_id`; requirements and matches of that
   confirmation come from `confirmations[]` and `match_history` when the JD was confirmed again.
4. S3.2: `next_step` is pure; application rows gain `has_pack` so the reason can say "Continue your mock
   interview."; `STEP_CODES` gains `prepare_interview`.
5. S3.2: an `adjacent` match is supporting (role group) and also a gap source; it may appear in both groups.
6. S3.2: the template producer leaves the `company` group empty (no producer fills it).
7. S3.2/S3.3: `input_sha256` covers release, confirmation, producer and fact revisions only; a fact newly
   excluded from AI does not rebuild a template pack. A model pack that falls back stores `producer: "template"`
   with `fallback_reason`; a second "model" click then matches the template pack's hash (no second call).
8. S3.3: `_prompt_facts` sends staged and private facts under `career_private` (O3 default); facts made by
   save-as-fact are private and may be sent the same way unless excluded.
9. S3.4: self-review and feedback write onto the attempt record (its answer never changes); a second
   feedback click returns the stored feedback (no second call); a self-review can be replaced (If-Match).
10. S3.4: "cited facts" for the server number check are the facts in the question's basis plus any fact the
    model names that was sent.
11. Open (owner): O7 (stage name; never automatic); stage transitions back from `shortlisted`; ordering
    when more questions qualify than the caps; whether dates count as numbers.
