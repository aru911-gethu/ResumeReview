# UC-12 From shortlist to mock interview

PRD refs: BUILD-SPEC-2026-12-01 section 7 (Slice 3). Builds on UC-09 (release, application, job page, Today) and
UC-10 (routing). Oracle: `tests/test_uc12_interview.py`; passes since S3.4.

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
  `superseded` in the same transaction. Until S3.3 a `model` request was served by the template producer and stored
  as `producer:"template"` with `fallback_reason`; S3.3 replaced this with the model producer below.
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
- Purpose `interview_feedback` (`jd_public`, `career_private`, `answers`) is in area `interview` and has its label in
  Settings; S3.4 makes the call.
- Model producer (`producer:"model"`): only when AI is on (`workspace_ai.ai_state`), never inside a transaction:
  `llm.ask(INTERVIEW_GUARD, user, PackDraft, purpose="interview")`. The prompt holds the requirement lines
  `[R<i>] (<kind>; match: <class>; facts: <sent IDs>)` in `<requirements>`, the released lines that cite facts
  `[<section ID>] <text>` in `<resume_lines>` (gap 14) and the fact block: first the facts those lines and the matches cite (`tailor.prompt_facts_by_id`), then those `tailor._prompt_facts` ranks. Pay wording is
  withheld (`has_pay` for requirements, `has_pay` or `owner_pay` for lines), tags are fenced (`unfenced`); no preferences, no
  compensation, no JD body, title or employer.
- The reply is cleaned by code: fact IDs only from those sent; a `resume_line` question must name a sent section
  ID; a talking point with no sent fact ID, or with a number its facts do not hold, is dropped; groups other than
  the five are dropped; a question with pay wording, an instruction, hiring-odds wording or a number the sent text
  does not hold is dropped (gap 15); caps per group 10/6/5/5/5; a gap question without a fact gets the note.
- Fallback: AI off or blocked (the block code), a failed call or a reply that does not validate
  (`model_error_<Class>`), nothing usable left (`model_reply_unusable`): the template pack is stored as
  `producer:"template"` with `fallback_reason`; `model_call_id` and `fact_ids_sent` record what was sent. Replay:
  gap 16. Inputs that change while the model writes give 409.
- `company_notes` stays `null` until the owner saves notes: PUT `/interview-packs/{id}/notes` `{text}` with
  `If-Match`, `{text, source:"owner", updated_at, actor}`, current pack only, blank clears; a new pack keeps them;
  never sent to a model. The legacy `research` purpose is not used for a pack (gap 17).
- The legacy route POST `/api/jobs/{id}/interview` (`interview.interview_prep`) uses the same purpose `interview`, reads the legacy profile (`load_profile`) and does not apply the fact exclusion (`workspace_ai.excluded_fact_ids`), so a grant of `interview` also permits it.
- Job page: "Build with AI" only when AI is on, "Try AI again" (`force: true`) after a fallback; the producer and any fallback reason are shown; notes are edited in
  a text box and shown as text.
- Tests (`tests/test_workspace_interview_model.py`): `test_model_pack_prompt_has_no_pay_preferences_or_jd_body`,
  `test_model_reply_is_cleaned_by_code`, `test_model_pack_is_one_call_then_replayed`,
  `test_model_pack_falls_back_when_blocked`, `test_model_pack_falls_back_when_the_reply_is_unusable`,
  `test_owner_notes_need_if_match_and_stay_the_owners`, `test_interview_feedback_purpose_is_in_the_interview_area`;
  `test_ai_consent.py::test_catalogue` gains `interview_feedback`.
### S3.4 The mock interview
- An attempt (`interview_attempt`) is `{pack_id, question_id, sequence, pack_sequence, answer, duration_seconds,
  revealed, created_at, actor, self_review, ai_feedback}`. POST `/interview-packs/{id}/attempts` gives 201; 409 on a
  superseded pack; 422 for a blank answer or a question not in the pack. Append-only: a retry is a new attempt with
  the next `sequence`, and the answer never changes. GET lists the pack's attempts oldest first (gap 18).
- Self-review (`strong`, `ok` or `weak`, optional note) with If-Match writes the owner's own judgement onto the
  attempt; a later one replaces it and the record history keeps both. It works with AI off and is the AI-off path
  of this step (gap 19).
- Feedback (purpose `interview_feedback`, no transaction open) sends the question (pay wording withheld), the talking
  points whose facts are sent (`[P<i>]`), the fact block of the question's basis facts then the sent release's `package.fact_refs` (`tailor.prompt_facts_by_id`) and the answer, inside
  `<question>` and `<answer>`; an answer that states the owner's pay gives 422 and nothing is sent (gap 21). The
  reply is cleaned by code: point numbers and fact IDs only of what was sent; a model quote only when it is in the
  answer; a suggestion or reason with pay, an instruction, hiring odds or an unsourced number is dropped. The server
  runs `tailor.ungrounded_numbers(answer, "", cited)` over the usable facts of the question's basis and the sent
  release's `package.fact_refs`, fixed before the call (never the facts the model names), and adds a claim with the answer's sentence for each number no kept claim quotes (gap 24).
  Stored with `model_call_id` and `fact_ids_sent`; the next click returns it (`replayed: true`, no call) unless
  `force`. A blocked call is the gateway's 403 with the code; a failed call or an invalid reply gives 502
  `model_error_<Class>` and stores nothing (gap 20).
- Feedback needs the purpose `interview_feedback` and the data class `"answers"` on the grant (PUT `/ai` field `data_classes`; a named connection's `allowed_data_classes` must hold it too). Without it nothing is sent or stored: the route answers 403 `{"detail": "blocked_data_class_not_permitted", "message": "This AI task is not allowed by your AI use settings (task or data type not granted)."}` and the mock interview shows the code `blocked_data_class_not_permitted` with HTTP 403 in its error notice.
- The attempt's answer is sent to a model only on the "Get AI feedback" click (POST `/interview-attempts/{id}/feedback`); saving an attempt, a self-review and save-as-fact send nothing (a saved fact may later be sent like any private fact, gap 8).
- Save-as-fact `{title, text}` creates a staged, private fact through `career._create_evidence` with
  `origin: {kind: "interview_attempt", attempt_id, pack_id, question_id}` (gap 22); the same title and text from the same attempt return that fact with 200; the attempt is not changed.
- No score, no hiring prediction, no readiness percentage. Attempts are not `practice_attempt` records and never
  reach `workspace_learning.assessment`; nothing changes an application stage.
- Today: `interview_prep` right after `release_stale`, one per application at `shortlisted` or `interviewing` with
  no current pack ("Build your interview pack.") or with a current pack and no attempt on it ("Start your mock
  interview."), href `#/opportunities/<id>/interview` (gap 23).
- Frontend (`JobWorkspacePage.tsx`, `MockInterview`): "Start mock interview" on the Interview tab hides the pack
  and shows one question at a time with a text box and a timer that only measures (gap 25); "Show talking points"
  before saving is sent as `revealed: true`; after "Save answer", Strong/OK/Weak with If-Match, "Get AI feedback"
  only when AI is on (shown under "AI feedback, not a score") and "Save my answer as a fact". The summary lists the
  questions answered, the owner's verdicts and any unsupported claims, from the latest attempt per question.
- Tests (`tests/test_workspace_interview_attempts.py`): `test_attempts_are_append_only_and_owner_scoped`,
  `test_self_review_works_with_ai_off`, `test_feedback_flags_numbers_not_in_cited_facts`,
  `test_feedback_prompt_has_no_pay`, `test_feedback_is_one_call_then_replayed`,
  `test_save_as_fact_creates_a_staged_private_fact`, `test_interview_attempts_do_not_change_learning_assessment`,
  `test_today_asks_for_interview_prep_until_practice_starts`. The oracle passes with AI off and with the model mocked.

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
   with `fallback_reason`; a second "model" click returns it with no second call only when a call was made (`model_call_id` set); one made before anything was sent is tried again (gap 16).
8. S3.3: `_prompt_facts` sends staged and private facts under `career_private` (O3 default); facts made by
   save-as-fact are private and may be sent the same way unless excluded.
9. S3.4: self-review and feedback write onto the attempt record (its answer never changes); a second
   feedback click returns the stored feedback (no second call); a self-review can be replaced (If-Match).
10. S3.4: "cited facts" for the server number check are the usable facts in the question's basis plus the facts the
    sent release cites (`package.fact_refs`), fixed before the call; a fact the model names never clears a number.
11. Open (owner): O7 (stage name; never automatic); stage transitions back from `shortlisted`; ordering
    when more questions qualify than the caps; whether dates count as numbers.
12. S3.3: the step names no tests; the names above were chosen and live in a new file.
13. S3.3: the model is tried only when `ai_state` is `enabled`, so an AI-off request never reaches the gateway
    (keeps `test_template_pack_makes_no_model_call` as it is); the block code is the fallback reason.
14. S3.3: "the released lines" are those that cite facts (the name and contact line is not sent), at most 20; a line
    citing a fact excluded from AI is not sent.
15. S3.3: numbers in a talking point must be in its cited facts, in a question in the sent text; hiring-odds wording
    reuses `workspace_discovery._CHANCE`, after removing quoted metrics such as `30%` (their number is still checked).
16. S3.3: a model pack hashes with producer `model`. A fallback pack made after a call (`model_call_id` set) is
    returned to the next `model` request (gap 7, no second call); one made before anything was sent is retried and,
    if still blocked, the same template pack is returned. `force` always rebuilds.
17. S3.3: notes go on the current pack only (409 on a superseded one) and are carried to the next pack. The model
    may write `company` questions; it is sent nothing about the company, and the guard forbids company facts.
18. S3.4: attempts also store `actor` and `pack_sequence` (all attempts on the pack, in order). The store clock can
    give two attempts the same timestamp, so the list is ordered by `pack_sequence`, not by time.
19. S3.4: feedback has no deterministic stand-in. Per the rule "never catch `EgressBlocked` in a route", a blocked
    call is the gateway's 403 with the code, and the owner's self-review is the AI-off path; the job page offers "Get
    AI feedback" only when AI is on. The route does not pre-check `ai_state`: the gateway decides (the oracle mocks
    `call_json` with no grant).
20. S3.4: the step gives feedback no body; it takes an optional `{force}` (section 9: a model route replays unless
    `force: true`). A failed call or an invalid reply stores nothing, so the next click tries again (one call each).
21. S3.4: an answer that states the owner's pay is refused before the call (422), as `tailor.suggest` does; the
    answer cannot be edited, so the owner answers again. The question is withheld when `has_pay` or `owner_pay` holds
    (it can carry employer text or a résumé line).
22. S3.4: "source noting the attempt ID": `_create_evidence` builds the immutable `source` itself, so the attempt is
    named in a sibling `origin` key (through `extra`) and `workspace_career` is not changed.
23. S3.4: only attempts on the current pack count for Today; after a new pack, `interview_prep` asks again.
24. S3.4: a server claim quotes the sentence of the answer that holds the number, one claim per number; a kept model
    claim whose quote holds the number stands instead.
25. S3.4 frontend: the timer starts when a question is shown and stops at "Save answer"; it never limits the
    answer. "Save my answer as a fact" titles the fact with the question text (the owner can edit the staged
    fact). The step names no save-as-fact control; one is offered so the route is reachable.
