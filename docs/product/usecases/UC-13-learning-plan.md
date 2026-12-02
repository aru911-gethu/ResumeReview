# UC-13 One learning plan fed by the job search

PRD refs: BUILD-SPEC-2026-12-01 section 8 (Slice 4). Builds on UC-09 (confirmed requirements, matches with
`gap_type`, facts), UC-10 (routing) and the learning workspace (sessions, concepts, practice, bridge notes).
Oracle: `tests/test_uc13_learning_plan.py`; passes since S4.11.

## Goal
The app shows which skills the owner's target roles ask for and the owner cannot yet show, sends each gap to
the action that can close it (reword, answer a question, study, or nothing), teaches and tests from the owner's
own material at the assessed level, and schedules revisits. Learning never strengthens an employment claim: the
only facts this use case creates are the owner's own answers to evidence questions, staged and private.

## Context
`skill` (new registry), `opportunity` (confirmed requirements gain `skill_ids`; current matches carry
`gap_type`), `evidence` (facts; `skill_ids` checked on new writes), new `evidence_question`, `learning_plan` and
`lesson` records, `session` (gains `images`), `concept` (gains `origin`, `revisit`), `practice` (rubric status
`ai_drafted_unreviewed`), `practice_attempt` (gains `ai_grade`), `practice_review` (gains `basis`),
`session_note` (tutor answers), `bridge` (unchanged), `ai_fact_policy` (exclusions), `model_call`.

## Flow
1. One skill per normalised name, with aliases; requirements, facts and concepts carry registry IDs. Merging is an
   owner action. A skill has no level.
2. Demand: "Asked by n of your N saved roles", from current confirmations only. Requirements with no skill are
   counted, not hidden. No market statement, no percentage, no model.
3. Gap actions per role from each current match's `gap_type`: reword, answer an evidence question (template, at
   most three open, never asked again once answered or dismissed), a plan item, or no action for an experience
   or constraint gap. An answer becomes a staged, private fact; nothing else does.
4. Plan: the app proposes (a stable sort with reasons; experience gaps never), the owner orders, pauses and sets
   weekly time; an owner override survives later proposals.
5. Material: a public link gives a preview that stores nothing; a snapshot is a stored reference that nothing can
   cite. Fetched and pasted text stays untrusted data.
6. AI on: concepts and practice items proposed from the numbered source lines; code checks every quote and drops
   (and counts) the ones that do not verify. AI-drafted rubrics count only after the owner reviews them.
7. AI on: a lesson at the assessed level; a step without a verified quote is "added guidance". The tutor's answer
   is saved as a session note with the same marking. Repeats replay with no second call.
8. AI on: a proposed grade on an attempt (quotes must come from the answer). It is not a review. An
   owner-accepted AI grade records its basis and is excluded until O12 says otherwise.
9. Revisits, no model: a ladder step per valid review, a bounded due queue; time alone never lowers a stage.
10. Progress per skill keeps work facts and learning stage apart. "Ask" (AI on) cites only records it was sent and
    writes nothing but the `model_call`.
11. The bridge rule stays: a learning note starts "Studied ", "Self-study:" or "Assessed in practice:".

## What this use case adds
| Kind | Item | Step |
|---|---|---|
| Module | `workspace_skills.py` (`normalise`, `find`, `ensure`, `require_ids`, `demand`, `gap_actions`, `propose_plan`, `progress`), mounted in `main.py` | S4.1 to S4.4, S4.10 |
| Record | `skill` `{name, key, aliases, status, origin, created_at, actor}`; a merged one keeps `merged_into` | S4.1 |
| Record | `evidence_question` (S4.3 shape), `learning_plan` (S4.4 shape), `lesson` (S4.7 shape) | S4.3, S4.4, S4.7 |
| Field | `opportunity` requirement `skill_ids` (proposed and confirmed); `skill_text` beside a resolved or migrated value on facts and concepts | S4.1 |
| Field | `session.images`; `concept.origin` and `concept.revisit`; `practice.origin`, rubric status `ai_drafted_unreviewed`; attempt `ai_grade`; review `basis` | S4.5 to S4.9 |
| Route | GET/POST `/skills`; PATCH `/skills/{id}`; POST `/skills/{id}/merge` | S4.1 |
| Route | GET `/learning/demand?scope=applied\|saved\|all` | S4.2 |
| Route | GET `/learning/gap-actions?opportunity_id=`; POST `/evidence-questions/{id}/answer`, `/evidence-questions/{id}/dismiss` | S4.3 |
| Route | GET/PUT `/learning/plan` | S4.4 |
| Route | POST `/sessions/from-link`; POST `/sessions/{id}/images` (raw PNG or JPEG body) | S4.5 |
| Route | POST `/sessions/{id}/propose-concepts`, `/concepts/{id}/propose-questions`, `/concepts/{id}/rubric-review` (bulk confirm) | S4.6 |
| Route | POST/GET `/concepts/{id}/lessons`; POST `/concepts/{id}/ask` | S4.7 |
| Route | POST `/practice/{id}/attempts/{attempt_id}/propose-grade`; the review route gains `accepted_ai_grade` | S4.8 |
| Route | GET `/learning/due?limit=`; POST `/concepts/{id}/revisit` | S4.9 |
| Route | GET `/learning/progress`; POST `/ask` | S4.10 |
| Purpose | `diagnose` (S4.6), `teach`, `tutor` (S4.7) in area `teaching`, `course_private` | S4.6, S4.7 |
| Purpose | `question_gen` (S4.6, `course_private`), `grade` (S4.8, `course_private`, `answers`) in area `practice` | S4.6, S4.8 |
| Purpose | `query` (`jd_public`, `career_private`, `course_private`) in area `ask` | S4.10 |
| Constant | `REVISIT_DAYS = (1, 3, 7, 14, 30)` in `workspace_learning.py` | S4.9 |
| CLI | `forge migrate-skills --owner N [--dry-run]` | S4.1 |
| Setting | none. O8 (image text by a model) and O12 (count accepted AI grades) stay off in code, not behind a setting | S4.5, S4.8 |
| Frontend | skill picker on fact, requirement and concept forms; gap actions on the job page "Requirements and fit" tab; Plan tab, lessons, due queue and progress table in `LearningStudioPage.tsx`; `PURPOSE_LABEL` in `SettingsOpsPage.tsx` | S4.1 to S4.10 |

New tests. `tests/test_workspace_skills.py` (S4.1 to S4.4, S4.10), `tests/test_workspace_learning_uc13.py` (S4.5 to
S4.9), and S4.11's test in the oracle file:
- S4.1 `test_one_skill_per_normalised_name`, `test_alias_cannot_collide`, `test_merge_rewrites_references_and_is_owner_only`,
  `test_unknown_skill_id_is_422_on_new_writes`, `test_old_free_text_still_reads`,
  `test_migrate_skills_dry_run_writes_nothing_and_rerun_is_a_no_op`.
- S4.2 `test_demand_counts_only_current_confirmations`, `test_demand_scope_filters_roles`,
  `test_demand_reports_unassigned_requirements`.
- S4.3 `test_real_experience_gap_offers_no_study_action`, `test_answered_question_is_never_asked_again`,
  `test_at_most_three_open_questions`, `test_answer_creates_a_staged_private_fact`.
- S4.4 `test_plan_priority_is_a_stable_sort_with_reasons`, `test_owner_override_survives_a_new_proposal`,
  `test_real_experience_gaps_never_enter_the_plan`.
- S4.5 `test_from_link_stores_nothing_until_the_owner_posts`, `test_from_link_blocks_private_addresses`,
  `test_image_must_be_png_or_jpeg_and_small`, `test_image_cannot_be_cited`.
- S4.6 `test_unverifiable_quote_is_dropped`, `test_ai_drafted_items_do_not_count_until_reviewed`,
  `test_propose_is_replayed_for_the_same_session_version`.
- S4.7 `test_step_without_verified_quote_is_marked_added_guidance`, `test_default_mode_follows_assessed_stage`,
  `test_lesson_is_replayed_for_the_same_inputs`.
- S4.8 `test_ai_grade_is_not_a_review`, `test_quote_must_come_from_the_answer`,
  `test_accepted_ai_grade_records_its_basis`, `test_exclusions_still_apply_to_ai_graded_attempts`.
- S4.9 `test_ladder_moves_up_on_meets_and_down_on_miss`, `test_due_queue_is_bounded`, `test_time_alone_never_lowers_a_stage`.
- S4.10 `test_progress_never_merges_work_and_learning_strength`, `test_ask_cites_only_sent_records`, `test_ask_changes_no_record`.
- S4.11 `test_no_uc13_route_creates_or_approves_career_evidence_from_learning` (the walk again, with AI off and with
  the model mocked, watching what each route wrote); the two oracle tests lose `xfail`.

Existing tests that could be affected:
- Kept green: `test_workspace_learning.py` `_concept` posts the free-text `"skill_id": "skill-idempotency"`, used
  directly and through `_ready_item` across that file; `test_workspace_concept_identity.py`,
  `test_workspace_learning_notes.py` and `test_workspace_note_concurrency.py` import from it (gap 4).
- Kept green: `test_legacy_review_migration.py:213` compares `proposed_requirements` to exact
  `{"index", "text", "quote"}` dictionaries built by `legacy_reviews.py`; only `_requirements` gains `skill_ids`.
- Kept green: `test_workspace_learning.py:110` (`generated_walkthrough.status == "not_configured"` on a session) and
  `test_workspace_ui_contract.py:102` (`'not a generated lesson'`, `'External model processing stays off'` in
  `LearningStudioPage.tsx`) while S4.7 enables the walkthrough button (gap 13).
- Kept green: `test_workspace_body_limit.py` (the image route sits under the 32 MiB API write bound) and
  `test_workspace_tailor.py` job-link tests (S4.5 reuses the fetch, not the route).
- Kept green: `test_ai_routing.py::test_every_purpose_has_exactly_one_area` (each new purpose goes in exactly one
  of `AREAS["teaching"]`, `["practice"]`, `["ask"]` in the same commit as its `PURPOSES` entry).
- Changed on purpose: `test_ai_consent.py::test_catalogue` (`:215`) gains each new purpose in the commit that adds it
  (S4.6, S4.7, S4.8, S4.10).

## Rules
### S4.1 Skill registry
- `workspace_skills.py` holds one registry per owner: `skill` `{name, key, aliases, status, origin, created_at, actor}`;
  `normalise` casefolds and collapses runs of spaces and punctuation (`+` and `#` stay, so C, C++ and C# differ). A key
  or an alias key names one live skill (409 on a clash). A skill has no level.
- `find` looks a name up by key or alias; `ensure` returns it or creates a `proposed` one; `POST /skills` by the owner
  creates a `confirmed` one (201) or returns the existing one (200). Only the owner renames, confirms or merges.
- `require_ids` takes registry IDs only (422 naming the unknown one); a merged skill's ID becomes its target. It checks
  requirement `skill_ids` on create (`proposed_requirements`) and confirm.
- New facts: an ID-shaped value must name the owner's skill; other text goes through `ensure` (origin `owner`) and is
  stored as the skill's ID, with the typed text in `fact.skill_text` by ID. New concepts: an ID-shaped value is checked
  the same way; text equal to a skill's name or alias is stored as its ID with `skill_text`; other text is kept as
  typed and creates no skill.
- `POST /skills/{id}/merge` (If-Match) records `merged_into`, moves the name and aliases into the target and, in one
  transaction, rewrites opportunity `requirements[]` and concept `skill_id`. Facts, `confirmation` and
  `confirmations[]` are not rewritten; usage follows `merged_into` when read.
- `forge migrate-skills --owner N [--dry-run]` (`migrate`): free text on concepts is rewritten to a skill ID with the
  original under `skill_text`; free text on facts is mapped on the skill as `sources`; new skills are `proposed`
  (origin `migration`); an ID-shaped value that names no skill is reported under `skipped`. A rerun writes nothing.
- Gap 4 narrowed for concepts: `ensure` on concept text would write a `skill` record from the learning routes, and
  the kept-green `test_workspace_learning.py::test_bridge_is_learning_only_and_never_mutates_career` allows only
  learning kinds in the event log. Concept text that names no live skill therefore stays as typed. Also decided:
  `+` and `#` survive `normalise`, a merged ID in a new write is stored as its target, and merge leaves
  `proposed_requirements` alone (a merged ID there becomes its target on confirm).
- UI: `SkillPicker.tsx` lists live skills by name and stores registry IDs on requirements, facts and concepts;
  "Add skill" sends the typed name to `POST /skills` on the owner's click. Stored values that are not IDs show as typed.
- Tests: `tests/test_workspace_skills.py` (the six S4.1 tests).
### S4.2 Demand view across roles
- `workspace_skills.demand(owner, scope)` and GET `/learning/demand?scope=applied|saved|all` (default `saved`, other
  values 422) are read-only and make no model call. Response `{scope, roles_total, unconfirmed_roles, skills,
  unassigned_requirements}`; each skill row is `{skill_id, name, roles, roles_total, as_must, requirements,
  classifications, gap_types, role_ids, window}`.
- Counts come from each counted role's current `requirements[]` and only the matches of its current confirmation
  (gap 6). A merged skill's ID counts for its target, so a merged-away skill has no row. Only skills with a counted
  role are listed, ordered by roles, then `as_must`, then name. Requirements with no skill count in
  `unassigned_requirements`.
- Also decided: `requirements` (requirements, not roles) is added next to `roles`, and `classifications` and
  `gap_types` count requirements with every class and gap type present (zero when none). `all` includes roles with
  no confirmation in `roles_total`, reported as `unconfirmed_roles`; they add no requirements. An application that
  was confirmed sent and later withdrawn still counts for `applied`.
- UI: `DemandView` in `LearningStudioPage.tsx`, on the learning landing under the concept map, has an Applied, Saved
  and All roles choice and shows each skill as "Asked by 3 of your 7 saved roles", its must-have roles, requirements
  by classification and confirmation dates, and lines for requirements with no skill and unconfirmed roles.
- Tests: `tests/test_workspace_skills.py` (`test_demand_counts_only_current_confirmations`,
  `test_demand_scope_filters_roles`, `test_demand_reports_unassigned_requirements`).
### S4.3 Send each gap to the right action
- `workspace_skills.gap_actions(owner, opportunity_id=None)` and GET `/learning/gap-actions?opportunity_id=` make no
  model call. One item per requirement whose current match has a gap, in requirement order: `{opportunity_id,
  requirement_index, requirement, skill_id, gap_type, action}` plus the action's fields. `skill_id` is the
  requirement's first live skill (a merged ID reads as its target). `gap_type` `none` gives no item (gap 7).
- `wording` → `reword`: `href` `#/resumes/<id>` and `section_id` of the line S1.8 links to the requirement in the
  role's current draft (the newest one bound to the current confirmation; a line chosen for the requirement before
  one that shares a fact). With no such line, `href` is the job's résumé tab `#/opportunities/<id>/resume`.
  `conceptual-knowledge` → `plan_item` (a `note` when the requirement has no skill). `real-experience` → `none` with
  "Experience gap. Study does not close it."; `constraint` → `none` with the match `reason`; `unknown` → `none` with
  "Gap type not set. Set it on the match to choose an action."
- `missing-evidence` → `answer_question` with `question_id, question, status, answer_evidence_id`. The read asks an
  `evidence_question` `{opportunity_id, requirement_index, skill_id, text, status, answer_evidence_id, asked_at,
  answered_at, dedupe_key}` in one transaction; `text` is the template with the requirement text and `dedupe_key` is
  `store.content_hash` of the skill ID, else of the normalised requirement text. An existing key is reused (an
  answered or dismissed question before an open one) and a question on a merged skill counts for its target. A new
  question is asked only while fewer than three are open for the owner; otherwise the item reads `status:
  "not_asked"` with a note.
- POST `/evidence-questions/{id}/answer` `{text}` (201): a blank answer is 422 and a question that is not open is 409,
  with nothing created. In one transaction it creates the fact through `career._create_evidence` (staged, private,
  title "Answer: <question>", the question's live skill in `skill_ids`, `evidence_question_id`) and sets `answered`,
  `answer_evidence_id` and `answered_at`. POST `/evidence-questions/{id}/dismiss` sets `dismissed`; a repeat is 200
  and an answered question is 409. No If-Match.
- Also decided: the GET writes (gap 7); items carry the `requirement` text and a reword item its `section_id`; with
  no linked line the reword link opens the job's résumé tab (its draft list).
- UI: `GapActions` in `JobWorkspacePage.tsx`, on the "Requirements and fit" tab above the trace, lists each gap
  with its requirement: a reword link, a Learning Studio link for a study gap, the note, or the open question with
  an answer box, Save answer and Dismiss. An answered question links its staged, private fact.
- Tests: `tests/test_workspace_skills.py` (the four S4.3 tests and `test_wording_gap_links_the_line_that_serves_it`).
### S4.4 Learning plan
- `workspace_skills.propose_plan(owner)` reads `demand(owner, "saved")` and the learning assessment, writes nothing
  and makes no model call → `{weekly_minutes: 180, items}`. Candidates are the skills with a `conceptual-knowledge`
  gap on a current match of a saved role. The order is a sort, not a score: `as_must` and `roles` descending, learning
  stage ascending (the highest over the skill's concepts, `unknown` with none), then the normalised name. `reason`:
  "Must-have in m of N saved roles[, asked in r]; stage s", "Asked in r of N saved roles; stage s" or "No saved role
  asks for it; stage s".
- `next_step`: `revisit` when a concept of the skill has a due `revisit` (S4.9's field: `due_at` not after now, not
  paused, `snoozed_until` empty or past; without the field never due), else `practise` when the skill has a concept,
  else `learn` when a session title or current transcript (not revoked) names the skill or an alias as whole words,
  else `diagnose`.
- GET `/learning/plan` → `{plan, proposals}` (gap 2): the plan with each item's `name`, `reason`, `next_step` and
  `note` read fresh (a merged skill reads as its target) and the proposals for skills not in it, numbered from 1.
  PUT `/learning/plan` `{weekly_minutes, items: [{skill_id, status}]}` replaces the items in list order (gap 8); an
  item keeps its `added_at` and `source`, and a skill that was not proposed is an owner add (`source: "owner"`).
- `owner_override` is `{status?, priority?, at}`: a status other than `active`, or a place other than the app's order
  of the same skills, else null; `at` stays while it is unchanged. Only the owner's PUT changes status, order or
  weekly time, so a later proposal never undoes them.
- A skill whose only gaps are `real-experience` is never proposed; the owner may add it, and an item with any
  experience gap carries the note "Experience gap. Study does not close it." (gap 17 stays open). The plan read does
  not call `gap_actions`, so it asks no evidence question.
- Also decided: with every concept at `can_explain` or above and no revisit due, `next_step` is `practise` (the spec
  is silent); `weekly_minutes` 0 to 10080; at most 100 items; an item `status` defaults to `active`.
- UI: `PlanView` in `LearningStudioPage.tsx`, the "Plan" choice on the studio landing (`LandingTabs`, beside
  "Concepts and demand"): the plan in priority order with each reason, next step and note, Up and Down, Pause and
  Resume, the weekly time, and the proposals with "Add to plan". Each click is one PUT with the plan's revision; a
  conflict reloads the plan.
- Tests: `tests/test_workspace_skills.py` (`test_plan_priority_is_a_stable_sort_with_reasons`,
  `test_owner_override_survives_a_new_proposal`, `test_real_experience_gaps_never_enter_the_plan`).
### S4.5 Material from links and snapshots
- `link_preview(url, title)` behind POST `/sessions/from-link` `{url, title?}` (URL up to 300 characters, the
  `source_label` limit) reads one page through `discovery_fetch.safe_get` (`allowed_hosts=None`, 3 MB, every
  redirect rechecked, so a private, loopback or link-local address is 502 `private_address`) and `_page_text`.
  No Firecrawl, no model, no record, no event. Every other fetch error is 502 naming its code.
- 422 "...; paste the transcript instead" before any fetch for a non-https link or a video host (YouTube,
  youtu.be, Vimeo, Loom), and after it for a login page (a password field, or a title starting "Sign in" or
  "Log in"), an `og:type` video page, binary text or under 300 characters (`MIN_LINK_TEXT`).
- The text is cut to the source limits (`MAX_SOURCE_LINES`, `MAX_SOURCE_BYTES`) with `truncated: true`, then
  `check_source_text` runs (secrets 422). The reply is `{url, fetched_at, sha256, title, text, truncated}`;
  `sha256` is the hash of the returned text, so it equals the source hash once the owner posts it through POST
  `/sessions` with `source_label` = URL. Title: the owner's, else the page title, else the URL.
- POST `/sessions/{id}/images` takes the raw file (no multipart; `Content-Type` `image/png` or `image/jpeg`,
  parameters ignored). The bytes must start with that type's signature (422 `type_mismatch` otherwise, other types
  422) and stay within `MAX_IMAGE_BYTES` = 5 MiB (413, also while streaming). At most `MAX_IMAGES` = 20 per session
  (413); a revoked session is 409; another owner's session is 404. No If-Match: the route appends by hash.
- The file is written once by hash beside the PDF artifacts (`workspace_artifacts/<owner>/<sha256>.png|.jpg`,
  `_write_once` with a suffix) before the entry is appended in a transaction. `session.images` lists
  `{sha256, bytes, media_type, added_at, text_source_id}`; the same bytes again are one entry (200, revision
  unchanged); a new one is 201. The route returns the session view.
- A snapshot is a reference, not a source: it has no source ID, `derived.sources` never lists it, and the source
  read, concepts and notes cannot cite it. The owner types its text as a new version (POST `/sessions/{id}/versions`
  with `image_sha256`, which must name a listed image, else 422 before anything is stored); that version's
  transcript source ID goes into the entry's `text_source_id`. No model reads images (O8 off in code).
- Screen: "Public link" and "Read page" on the new-session form fill title (when empty), text and source label
  for the owner to save; "Snapshots" on the session page uploads a file and "Type its text as a new version"
  sends `image_sha256` with that version. The app has no route that serves the image back.
### S4.6 Assess the current level
- Two purposes, both for `course_private` only: `diagnose` (area `teaching`) and `question_gen` (area `practice`).
  Neither is granted by default, so with AI off or the purpose not granted the routes are 403 from the consent gate
  and nothing is stored; the owner records concepts and writes questions by hand as before.
- POST `/sessions/{id}/propose-concepts` (`propose_concepts`) sends the current transcript as numbered lines
  (`line N: ...`) inside one `<transcript>` block with `unfenced`; a line with pay wording (`has_pay`, `owner_pay`)
  is sent as `PAY_WITHHELD`. The system text says the block is data only. The reply is `{"concepts": [{name,
  source_start, source_end, quote}]}`; at most `MAX_PROPOSED_CONCEPTS` = 20 are read.
- POST `/concepts/{id}/propose-questions` (`propose_questions`) sends the concept name (`model_label`), its lines and
  the same transcript block. The reply is `{"items": [PracticeIn fields without concept_id]}`; at most
  `MAX_PROPOSED_ITEMS` = 5 are kept. A concept on an older session version is 409 before any call.
- Every draft goes through the same checks as an owner's record (`ConceptIn`/`PracticeIn`, `_span_ref` on the stored
  source). A draft whose quote is not in its cited lines, out of range, blank or without a quote is dropped and
  counted in `dropped_unverifiable`; nothing about it is stored. Kept records carry `origin` `{producer: "model",
  model_call_id}`; a proposed concept has no `skill_id`. A proposed practice item's rubric starts
  `ai_drafted_unreviewed` with author `model`, so it is not eligible until the owner confirms the rubric.
- The model is asked outside any transaction. Inside the write transaction the session version and transcript hash
  are read again; if either changed the reply is 409 and nothing is stored.
- Each run stores one `learning_proposal` record `{purpose, target_id, input_sha256, model_call_id, record_ids,
  dropped_unverifiable, at}`. The input hash covers the purpose, session version, transcript source ID and hash (and
  for questions the concept name and span). The same input returns the stored records with `replayed: true` and no
  model call; `{"force": true}` asks again. The reply is `{concepts|items, dropped_unverifiable, replayed}`.
- POST `/concepts/{id}/rubric-review` `{decision, note?, items: [{id, revision}]}` applies the single-item rubric
  review to each listed item of that concept in one transaction: all or nothing, each item's own revision (412 when
  stale), an item listed twice or belonging to another concept 422. It returns `{items}`.
- Screen: Learning Studio shows "Propose concepts (AI)" (disabled with AI off, with the hint to record concepts from
  the selected lines), "AI drafted" on proposed concepts, "Propose questions (AI)" and "Confirm AI-drafted rubrics"
  (asks first, then sends every active `ai_drafted_unreviewed` item of the concept). Settings names both purposes;
  Practice labels the rubric "AI-drafted, not reviewed".
### S4.7 Teach at that level
- Two purposes, both for `course_private` only and in area `teaching`: `teach` (a lesson) and `tutor` (an answer to
  the owner's question). Neither is granted by default, so with AI off or the purpose not granted both POST routes
  are 403 from the consent gate and nothing is stored. GET `/concepts/{id}/lessons` needs no AI.
- POST `/concepts/{id}/lessons` `{mode?, force?}` (`build_lesson`) sends the concept name (`model_label`) and lines,
  `MODE: <mode>` with what that level means, and the numbered transcript in one `<transcript>` block as in S4.6
  (`unfenced`; a pay line is `PAY_WITHHELD`). Without `mode` the level follows `assessment()`: `unknown` or
  `introduced` gives `beginner`, `can_explain` `program_product`, `can_apply` `deep_technical`; `can_transfer`, which
  the current policy never awards, also gives `deep_technical`. The owner may pick any of the four; another value is 422.
- The reply is `{"steps": [{text, kind, source_refs: [{source, start, end, quote}]}]}` (gap 11); at most
  `MAX_LESSON_STEPS` = 12 steps and `MAX_STEP_REFS` = 5 references per step are read, and a blank step is dropped. A
  step stays `from_source` only when the model said so and at least one transcript reference passes `_span_ref` on
  the stored source; only the references that pass are kept. Every other step (no quote, a quote not in its lines, a
  line out of range, a `code` reference, any other kind) is `added_guidance` with no references. Code never turns
  added guidance into a source step.
- Each run stores one `lesson` `{concept_id, session_id, session_version, mode, steps, model_call_id, input_sha256,
  created_at}`. The input hash covers the purpose, concept name and span, mode, session version and transcript source
  ID and hash, not the stage. The same input returns the newest stored lesson, 200 with `replayed: true` and no call;
  a new lesson, or `{"force": true}`, is 201 with `replayed: false`. GET lists the concept's lessons newest first
  with `derived {stale, revoked, interpretation}`; after a revocation the quotes are withheld.
- POST `/concepts/{id}/ask` `{question, force?}` (`ask_tutor`; 1 to 2000 characters, trimmed) sends the same concept
  header and transcript block and the question in a `<question>` block (`unfenced` for both tags); the system text
  says both blocks are data only. A question with pay wording (`has_pay`, `owner_pay`) or a secret
  (`check_source_text`) is 422 before any call. The answer has the lesson's step shape and cleaning and is stored as a
  private `session_note` on the concept's session: `label` `tutor_answer`, `note_type` `question`, `authorship`
  `model`, `question`, `steps`, `text` (the step texts), `span: null`, `concept_id`, `model_call_id`, `input_sha256`,
  `counts_as_work_evidence: false`. Like an owner's note it moves the session `notes_revision`; it is listed in
  `derived.notes` with interpretation `model_answer_not_verified` and, being private, never exported. The same
  question on the same source replays the stored note (200).
- Before any call both routes need the concept on the current session version and an unrevoked session (409). The
  model is asked outside any transaction; inside the write transaction the concept, session version and transcript
  hash are read again (409 and nothing stored if any changed). No If-Match.
- `generated_walkthrough` in the session analysis stays `not_configured` (lessons are their own kind, gap 13).
### S4.8 Questionnaire and grading
- One purpose, `grade`, for `course_private` and `answers` in area `practice`. It is not granted by default, so
  with AI off or the purpose not granted POST `/practice/{id}/attempts/{attempt_id}/propose-grade` is 403 from the
  consent gate and nothing is stored. The owner's own review needs no AI and stays the fallback.
- `propose_grade` sends the question in `<question>`, the rubric points numbered from 0 in `<rubric>` and the answer
  in `<answer>` (each `unfenced` for all three tags; a question or point with pay wording is `PAY_WITHHELD`). No
  transcript and no career fact is sent. An answer with pay wording (`has_pay`, `owner_pay`) or an I-don't-know
  attempt is 422 before any call; a retired item or a revoked source is 409.
- The reply is `{"points": [{index, met, quote_from_answer}], "verdict"}` (gap 11). Code keeps the first entry per
  rubric index and ignores others. A point is met only when the model said so and its quote, spacing aside, is in
  the answer (`quote_check` `in_answer`); otherwise it is not met and its quote is not kept (`missing`, `no_quote`,
  `not_in_answer`). A verdict outside meets, partial, not_yet and unsure becomes `unsure`, and `meets` with an unmet
  point becomes `partial`; `model_verdict` keeps what the model said.
- The result is stored on the attempt as `ai_grade {points, verdict, model_verdict, status: "proposed",
  model_call_id, rubric_version, created_at}`, not as a review: it changes no stage, and the attempt keeps
  `grading: "not_graded"`. The route returns the attempt with `replayed` (201 new, 200 stored); a second call returns
  the stored grade without a call (gap 12). The model is asked outside any transaction; inside it the attempt and
  rubric are read again (409 if the rubric changed or the item closed).
- The review route gains `accepted_ai_grade` (default false). True needs a stored proposal with the same rubric
  version, verdict and points met (422 otherwise; a change is sent as an `owner` review). The review stores
  `basis: "ai_proposed_owner_accepted"`, else `basis: "owner"`; a review stored before S4.8 reads as `owner`.
- Counting an accepted AI grade is O12. Until it is decided, an attempt whose latest review has that basis is
  excluded with "AI-proposed grade (policy pending)" whatever the verdict, after every existing reason (hint,
  reveal, repeat, dispute, verdict). `POLICY_VERSION` is unchanged. `assessment()` adds `valid_by_basis` `{owner,
  ai_proposed_owner_accepted}` and its `basis` text states both numbers. Attempt states gain `basis`.
- Practice page: each attempt without a proposal offers "Propose a grade (AI)", enabled only when `/ai` grants
  `grade` for `course_private` and `answers` (else one line says why). A proposal is shown as text, labelled
  "AI-proposed grade, not a review", with each point's quote; "Accept AI grade" posts its verdict and points with
  `accepted_ai_grade: true`, and the owner's own review stays beside it. Settings labels the `grade` purpose.
### S4.9 Revisit schedule
- No model. `concept.revisit` is `{step, due_at, paused, snoozed_until, moves}`; a concept no one has reviewed has
  none and is never due. `REVISIT_DAYS = (1, 3, 7, 14, 30)` gives the days to the next revisit at each step.
- The review route (`move_revisit`) moves the ladder in its own transaction when the attempt has no exclusion other
  than its verdict (`attempt_states`): `meets` one step up (at most 4), `partial` or `not_yet` one step down (not
  below 0), `unsure` no move. A hint, a reveal, "I don't know", a repeat, an open dispute or an unreviewed rubric
  moves nothing. `due_at` is the review time plus `REVISIT_DAYS[new step]`. Each attempt moves the ladder once
  (`moves` keeps `{attempt_id, review_id, verdict, from_step, to_step}`); a new review of the attempt that moved it
  last replaces that move, and a review of an older one moves nothing.
- GET `/learning/due?limit=10` (`due_queue`, 1 to `DUE_LIMIT_MAX` = 50) lists concept records whose `due_at` has
  passed, not paused, not snoozed and not on a revoked source, oldest `due_at` first. When the newest attempt is
  more than `WELCOME_BACK_DAYS` = 14 days old it returns at most `WELCOME_BACK_CAP` = 5 with "Welcome back. Here
  are 5 to start." (the number is how many it returns). It writes nothing.
- POST `/concepts/{id}/revisit` `{action, days?}`: `pause` and `resume` set `paused` (resume also ends a snooze);
  `snooze` hides it until now plus `days` (1 to `MAX_SNOOZE_DAYS` = 30, default 1; `days` with another action is
  422). The same action twice writes nothing. It returns the concept view and never touches the assessment.
- Time never changes the stage or the step, and nothing is labelled forgotten: a long gap only makes concepts due.
- Screen: Learning Studio opens with "Due to revisit" (the message, each due concept with its date, "Snooze 1
  day" and "Pause"); on a session page a concept with a revisit date shows it, or "Revisits paused", with
  "Pause revisits" or "Resume revisits".
### S4.10 Progress view and "Ask"
- No model. GET `/learning/progress` (`progress`) gives one row per live, unmerged skill: `demand` (its
  `demand(scope="saved")` row, or null), `work_facts` `{confirmed, unconfirmed}` (usable facts that name it,
  counted by `evidence_use`; merged IDs and the migration's `sources` count), `learning_stage` (highest over its
  concepts), `last_practised_at` (newest attempt), `next_due_at` (earliest revisit: `due_at`, or a later
  `snoozed_until`; none while paused or on a revoked source) and `plan_status` (plan item, else `proposed`, else
  null). Skills saved roles ask for come first, in demand order. Work facts and stage are never combined into one
  number and neither changes the other. It writes nothing.
- POST `/ask` `{question}` (`ask`, purpose `query` in area `ask`, needs `jd_public`, `career_private` and
  `course_private`; AI off is 403 and nothing is stored). A blank question, pay wording or a secret is 422. The
  context holds IDs and short labels only (`model_label`): the progress rows without the facts excluded from
  models, the roles behind them and `gap_actions(..., ask_questions=False)`; never a fact's text or ID or pay. The
  question is fenced (`unfenced`) inside `<question>`. With nothing to cite it answers `NO_RECORDS_ANSWER` without
  a call.
- The reply `{answer, cited_ids}` is cleaned by code: a cited ID that was not sent is dropped (at most
  `MAX_CITATIONS` = 10, each `{kind, id, label, href}` with an in-app link); a sentence naming pay, a hiring
  chance or percentage, an instruction or an unsent ID is removed, and an answer with nothing left is
  `WITHHELD_ANSWER`. Ask writes nothing but the `model_call`.
- Screen: Learning Studio's "Progress" choice shows the table (a stage bar with its label, never a percentage)
  and the Ask panel; the answer is text marked "AI drafted" and its citations link to the skill or role.
### S4.11 The bridge rule stays
- `check_bridge_wording` and `BRIDGE_PREFIXES` are unchanged: a learning note starts "Studied ", "Self-study:" or
  "Assessed in practice:" (the last only from `can_explain` up), states no career term and no number, and an
  accepted proposal writes a private note with `career_effect: "none"` and `counts_as_work_evidence: false`.
- `test_no_uc13_route_creates_or_approves_career_evidence_from_learning` walks the slice twice, with AI off and with
  the model mocked, behind a middleware that records each request's route template, status and the store events it
  wrote. Every route in `UC13_ROUTES` (09-REFERENCE 9.1 plus the bulk rubric review and the review route that gained
  `accepted_ai_grade`) and both bridge routes answer a success; the seven model routes only in the mocked run. Every
  `workspace_skills` route must be in the list, so a new one fails the test until it is added.
- A route of this slice writes only this use case's kinds (`skill`, `evidence_question`, `learning_plan`, `lesson`,
  `learning_proposal`, `session`, `session_source`, `session_note`, `concept`, `practice`, `practice_attempt`,
  `practice_review`, `practice_challenge`, `bridge`, `model_call`). Two exceptions, both checked: the answer route
  creates exactly one `evidence` record (201), and the merge route updates `opportunity` records whose compared
  revisions differ in `skill_ids` alone.
- The only facts learning made are the owner's answers: each is at revision 1, `staged`, `private`, with
  `approval: null`, no decisions and the `evidence_question_id` of the question that asked for it, and each answered
  question names it back. In the whole walk the one route that updates an `evidence` record is the owner's
  `POST /evidence/{id}/decision`; no learning route approves, rejects or edits a fact, and none touches a `resume`,
  `resume_candidate`, `resume_release` or `application` record.
- Exit criteria met: S4.1 to S4.4 and S4.9 to S4.11 pass with AI off (the AI-off walk exercises them); every model
  proposal is quote-checked by code (S4.6 to S4.8); nothing AI-drafted counts toward a stage without an owner action
  (the rubric review, and an accepted AI grade excluded while O12 is open); no employment claim changes.
- Not verified: a browser walk, a live model call, and the frontend build and lint (no Node on this machine).

## Spec gaps (from the two planning views)
1. Line numbers are stale; functions are found by name. `_confirm_opportunity` is at `workspace_career.py:441`
   (spec :395), `EvidenceIn.skill_ids` at :74 (spec :71), `MatchIn.gap_type` at :109 (spec :105), `read_job_link` at
   `workspace_tailor.py:436` (spec :326); the `workspace_learning.py` references hold.
2. Response shapes the spec leaves open, fixed here and used by the oracle: demand `{"scope", "skills": [...],
   "unassigned_requirements"}`; gap actions a list of `{"opportunity_id", "requirement_index", "skill_id",
   "gap_type", "action", ...}`; plan `{"plan": record | null, "proposals": [...]}`; answer `{"question",
   "evidence"}`; propose-concepts `{"concepts", "dropped_unverifiable", "replayed"}`; propose-questions `{"items",
   "dropped_unverifiable", "replayed"}`; a lesson is the record plus `replayed`; due `{"items", "message"}`;
   progress `{"skills": [...]}`; skills list rows carry `usage {"requirements", "facts", "concepts"}`; the image
   and revisit routes return the session and concept views.
3. S4.1: `_requirements` is shared by create and confirm, so proposed requirements gain `skill_ids` too and are
   checked the same way. `POST /skills` by the owner creates a `confirmed` skill (origin `owner`); `ensure` creates
   `proposed` ones. A merged skill is listed with `merged_into`, its key no longer blocks a new skill, and the
   name moves into the target's aliases.
4. S4.1 "validated for new writes" would 422 the free-text concept skill in 16 kept-green tests in
   `test_workspace_learning.py` and the existing comma-separated skill field on the fact form. Decided: a value
   shaped like a record ID (32 hex) must name the owner's live skill, else 422 naming it; any other text is
   resolved through `ensure` (origin `concept` or `owner`) and stored as that skill's ID with the typed text under
   `skill_text`. New requirement `skill_ids` accept registry IDs only.
5. S4.1 merge and migration: rewriting `fact.skill_ids` changes an approved fact's revision and `fact_sha256`, and
   `_ref_problem` then makes every match, draft and release that cites it stale. Decided: facts are never
   rewritten; their old IDs resolve through `merged_into` at read time, and the migration stores the fact mapping
   on the skill record (`sources`). Requirements (`requirements[]` only, not `confirmations[]` history) and
   concepts are rewritten in place; staleness keys on `confirmation_id`, which does not change.
6. S4.2: `applied` scope means an application whose stage is not `prepared` and whose history records
   `applied_confirmed_by_user`. `roles` and `as_must` count roles, not requirements. A skill requirement with no
   current match counts as classification and gap type `unknown`. `window` is the earliest and latest confirmation
   time of the counted roles.
7. S4.3: the table has no row for `gap_type` `none` (no item) or `unknown` (item with `action: "none"` and a note to
   set the gap type). A `constraint` note is the match's `reason`. `GET /learning/gap-actions` creates questions
   (it writes); it is idempotent by `dedupe_key`, which uses the requirement's first skill ID, else its normalised
   text, so one answer covers that skill in every role. "At most three open" is the owner's total, not only per call.
   A second answer to an answered question is 409 and creates nothing.
8. S4.4: the first `PUT /learning/plan` creates the plan with no `If-Match`; later ones need it (428, 412).
   Body `{"weekly_minutes", "items": [{"skill_id", "status"}]}`; list order is the owner's priority. Proposals
   never include a skill whose only gaps are `real-experience`; an explicit owner add is allowed and keeps the
   note "Experience gap. Study does not close it." (open, gap 17). Learning stage per skill is the highest stage over
   its concepts; a skill with none reads `unknown`.
9. S4.5: there is no multipart parser (`python-multipart` is not a dependency), so the image body is the raw file
   with `Content-Type: image/png` or `image/jpeg`. `_write_once` writes `.pdf` only; images need their own
   write-once file by hash. The link preview reuses `discovery_fetch.safe_get` and `_page_text` but not the
   Firecrawl fallback of `read_job_link` (that sends the URL to a third party); a fetch error is 502 naming the
   code, as the job link does. Adding an image's text as a new version makes concepts on the old version stale
   (today's rule); `VersionIn` gains `image_sha256` to record the source ID on that image entry. The same image
   twice is one entry (stored by hash).
10. S4.6: concepts have no rubric; a proposed concept carries `origin` only. A proposed practice item whose quote
    fails is dropped and counted like a concept. The bulk review route is not in 09-REFERENCE: body
    `{"decision": "confirm", "items": [{"id", "revision"}]}`, all or nothing. `_span_ref` raises 422 rather than
    returning false, so the proposer catches `DomainError` per proposal. Eligibility is read at query time, so an
    attempt the owner reviewed before confirming the rubric counts once the rubric is confirmed (two owner actions;
    `item_eligibility` stays unchanged).
11. S4.6 to S4.8: model reply shapes, fixed for the oracle: `diagnose` `{"concepts": [{name, source_start,
    source_end, quote}]}`; `question_gen` `{"items": [PracticeIn fields without concept_id]}`; `teach` and `tutor`
    `{"steps": [{text, kind, source_refs}]}`; `grade` `{"points": [{index, met, quote_from_answer}], "verdict"}`;
    `query` `{"answer", "cited_ids"}`.
12. S4.8: `accepted_ai_grade: true` needs the review's verdict and points to equal the checked proposal (422
    otherwise; a change is an `owner` review). When a point fails the quote check, a `meets` proposal becomes
    `partial`. A second propose-grade returns the stored grade. `POLICY_VERSION` is bumped only when O12 turns
    counting on; until then the exclusion reason is "AI-proposed grade (policy pending)" whatever the verdict.
13. S4.7: enabling "Generate walkthrough" must keep the contract strings `'not a generated lesson'` and
    `'External model processing stays off'` (show the second only while `teach` is not granted). Lessons are a
    separate kind, so `generated_walkthrough` in the session analysis stays `not_configured`.
14. S4.9: the review route writes `concept.revisit` in its transaction (the concept revision moves; no route
    checks it). "Valid" for the ladder means no exclusion other than the verdict; `unsure` does not move.
    `due_at` is the review time plus `REVISIT_DAYS[new step]`, so a miss is due in 1 day and a first success in 3.
    A dispute resolved later does not rewind the ladder (scheduling, not assessment).
15. S4.7 tutor `POST /concepts/{id}/ask` and S4.10 `POST /ask` are different routes with different purposes
    (`tutor` sends `course_private` only; `query` never sends fact text, pay or excluded fact IDs). `/ask` reads gap
    actions without creating evidence questions, so it writes nothing but the `model_call`.
16. Model calls in tests are mocked at `llm.call_json`, so no `model_call` record is written there; "Ask changes
    no record" is checked over every kind the walk touches.
17. Open (owner): O8 (image text by a model), O12 (count accepted AI grades), whether an owner may plan a skill
    whose only gap is real experience, and the S4.1 resolve-by-name rule in gap 4.
18. S4.10: progress lists every live skill (a skill nobody asks for still shows its facts and stage), and a
    proposal counts as plan status `proposed`. Ask's work-fact counts leave out excluded facts; only skill and
    role IDs can be cited, since fact IDs are never sent. With S4.10 both oracle walks pass, so their strict
    `xfail` reports XPASS until S4.11 removes it.
19. S4.11: "every new route of this slice" cannot be read back from the app, because `include_router` keeps one
    nested router object in `app.routes` under FastAPI 0.165, with no per-route path. Decided: the routes are listed
    in the test (`UC13_ROUTES`, `BRIDGE_ROUTES`, the model ones in `MOCKED_ONLY`), the walk must answer a success on
    each, and every route of `workspace_skills.build_router` must be in the list; a new route in another module has
    to be added by hand. What a route wrote is read from the store event log around each request, so a write through
    a helper of another module is caught too.
