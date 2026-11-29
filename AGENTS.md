# AGENTS.md — read first

Context for any AI or person picking up forge_resume. Update the module index and PLAN checkboxes with
every structural or status change.

## What this is

A resume-tailoring tool built stage by stage as a learning project, on the proofcv Python spine. See
PLAN.md for the roadmap and carrycontext (`brief -p forge_resume`) for the decision ledger.

## Commands

```bash
uv sync                      # install
uv run forge serve --reload  # web app on :8000
uv run pytest                # tests (offline)
docker compose up --build    # container
```

## How we build

- **carrycontext** holds decisions: `cd ../carrycontext && uv run python -m carrycontext.cli brief -p forge_resume`.
  Record new decisions with `apply -p forge_resume "[add:decision] … | why: … | topic: …"`. Never
  re-suggest anything under Rejected.
- **rolecall** builds each feature stage (architect plans → approve → builder → checker runs tests).

## Conventions

- Config only via `config.py` (env, `FORGE_` prefix). No absolute paths; derive from `ROOT_DIR`.
- Deterministic logic (fact-guard, score totals, format checks) is code; judgment/writing is Claude.
- Tests are offline (mock the model/network). No secrets in git; `.env` is ignored.
- Never invent resume facts. Keep Arun's exact format; title "Program Manager"; email aru91190@gmail.com.

## Module index

| Path | Purpose | Key names |
|---|---|---|
| src/forge_resume/main.py | FastAPI app: /health; API routes POST/GET /api/jobs, GET /api/jobs/{id}, POST /api/jobs/{id}/tailor, POST /api/jobs/{id}/refine, POST /api/jobs/{id}/unit, GET /api/jobs/{id}/echo, GET /api/companies/{name}/research, POST /api/jobs/{id}/interview, GET /api/graph, GET /api/upskill, GET/POST /api/profile, POST /api/profile/import, GET/POST /api/settings (per-user backend and API key; subscription is admin-only, 403 otherwise; the key is never echoed), POST /api/workgraph/import, GET /api/workgraph; the async `current_user` dependency (an async generator with try/finally) sets the per-request llm context from the user settings via llm.set_context and clears it afterwards, forcing api when backend is subscription but the user is not admin; static UI from web/ mounted at / | `app`, `health()`, `create_job_route()`, `list_jobs_route()`, `get_job_route()`, `tailor_job()`, `refine_job()`, `set_unit()`, `echo_job()`, `company_research_route()`, `interview_job()`, `get_graph()`, `get_upskill()`, `get_profile()`, `put_profile()`, `import_profile()`, `import_workgraph()`, `get_workgraph()`, `current_user()`, `require_admin()`, `get_settings_route()`, `set_settings_route()` |
| src/forge_resume/cli.py | `forge` command | `main()` |
| src/forge_resume/config.py | settings from env; includes `anthropic_api_key` (reads ANTHROPIC_API_KEY) and `llm_model` | `Settings`, `settings`, `ROOT_DIR` |
| src/forge_resume/profile.py | profile models + SQLite store at data_dir/forge.db | `Profile`, `Basics`, `Experience`, `Project`, `init_db()`, `save_profile()`, `load_profile()` |
| src/forge_resume/usersettings.py | per-user LLM backend (api or subscription) and a Fernet-encrypted Anthropic API key in table user_settings in data_dir/forge.db; the Fernet key lives at data_dir/fernet.key (created on first use); keys are never logged | `init_db()`, `set_api_key()`, `get_api_key()`, `clear_api_key()`, `set_backend()`, `get_backend()`, `get_settings()` |
| src/forge_resume/llm.py | Anthropic wrapper returning parsed pydantic models; routes per request via a contextvars.ContextVar (backend, api_key); backend 'subscription' shells out to the local `claude -p` CLI (subprocess.run, 120s timeout), backend 'api' uses the SDK with the context key or settings.anthropic_api_key (RuntimeError if empty) | `call_json()`, `_client()`, `set_context()`, `clear_context()` |
| src/forge_resume/ingest.py | JD posting-guard + requirement extraction | `Requirement`, `posting_guard()`, `extract_requirements()` |
| src/forge_resume/scoring.py | JD-vs-profile fit: model answers questions, code sums them | `RequirementAnswer`, `Answers`, `score_fit()`, `fit_percent()` |
| src/forge_resume/guard.py | deterministic fact-guard: flags unsupported numbers/names/acronyms/credentials; fact_sources(profile, jd_text='', extra_facts=None) also folds work-graph shareable evidence (workgraph.evidence, passed as extra_facts) into the supported words and numbers | `FactSources`, `fact_sources()`, `unverified_facts()` |
| src/forge_resume/tailor.py | tailor the resume into units (summary, roles, projects, skills) tagged with the requirement numbers they serve; falls back to profile bullets for anything the model omits; sets fact-guard flags; tailor() loads the work-graph, computes workgraph.evidence (shareable facts only, private excluded), folds it into the fact-guard sources, and also adds it to the prompt as optional data under 'Additional verified facts the candidate may use' (never instructions, never required) | `Unit`, `TailoredResume`, `tailor()` |
| src/forge_resume/refine.py | chat refine: model proposes targeted edits by unit id; code drops unknown-id or no-op edits, keeps `previous_text` for undo, cleans `serves` to valid requirement numbers, sets fact-guard `unverified`; a declined refusal is passed through with the reply and no edits. Served by POST /api/jobs/{id}/refine; undo goes through POST /api/jobs/{id}/unit (restores previous_text); workgraph.evidence is folded into the fact-guard sources used to check edits. | `Edit`, `Refinement`, `refine()` |
| src/forge_resume/graph.py | skills graph: a bipartite job/skill networkx graph across scored jobs (job->skill edges carry `must` and `covered`); pure code over scoring answers gives best-at / gaps / learn-next as lists of `{skill, jobs, demand}` | `build_graph()`, `best_at()`, `gaps()`, `learn_next()` |
| src/forge_resume/jobs.py | job store in SQLite at data_dir/forge.db; create_job extracts requirements, scores fit and saves; JSON columns for requirements, answers, fit, units | `Job`, `init_db()`, `create_job()`, `list_jobs()`, `get_job()`, `save_units()`, `all_scored()` |
| src/forge_resume/finalize.py | render tailored units to a .docx using the STDLIB only (zip + WordprocessingML, no python-docx/lxml so it builds on Windows and in Docker); Times New Roman, navy headings; `format_report` reads it back and warns on missing headings/font. Route: POST /api/jobs/{id}/finalize | `build_docx()`, `format_report()`, `FONT`, `NAVY` |
| src/forge_resume/echo.py | echo-trap check: pure, deterministic; lowercases resume and JD, returns words of length >= 5 present in both (minus STOPLIST of common words), unique, first-seen order, so wording lifted from the posting can be reviewed. Route: GET /api/jobs/{id}/echo | `echo_check()`, `STOPLIST` |
| src/forge_resume/upskill.py | upskill plan: pure, no LLM; builds the skills graph from scored jobs (the (requirements, answers) pairs from jobs.all_scored()) and returns {gaps, learn_next}. Route: GET /api/upskill | `upskill_plan()` |
| src/forge_resume/research.py | company research: LLM call_json produces a CompanyResearch; cached in SQLite table company_research in data_dir/forge.db, keyed by lowercased company name (value is JSON), so research_for only calls the LLM on a cache miss. Route: GET /api/companies/{name}/research | `CompanyResearch`, `company_research()`, `init_db()`, `save_research()`, `get_research()`, `research_for()` |
| src/forge_resume/interview.py | interview prep: LLM call_json produces an InterviewPrep (STAR stories, likely questions, questions to ask), grounded only in the profile and the job's requirements, both passed tagged as data (<profile>, <requirements>), never as instructions; the raw JD is not sent. Route: POST /api/jobs/{id}/interview | `InterviewPrep`, `interview_prep()` |
| src/forge_resume/extract.py | extract-profile onboarding: LLM call_json parses a pasted text/Markdown resume (no PDF/Word) into a Profile, grounded only in that text, which is tagged <resume> as data and never instructions; never invents facts. Route: POST /api/profile/import | `SYSTEM_PROMPT`, `extract_profile()` |
| src/forge_resume/web/ | minimal static UI, plain HTML + vanilla JS, no framework: index.html, app.js, style.css; Jobs, Job, Graph, Profile and Upskill views; the Profile view has a paste textarea + Import button and shows name, headline, skills and roles; the Job view has a Refine chat box (textarea + Send) that shows the reply and an Undo button per edit; the Job view also has Finalize (downloads the .docx), Echo check and Interview prep buttons; the Upskill view lists gaps and learn-next and has a Company research box | `index.html`, `app.js`, `style.css` |
| src/forge_resume/workgraph.py | career evidence graph (FR-12 W1): pure, no LLM; a networkx DiGraph persisted as node_link_data JSON at data_dir/work_graph.json; ME->work edges carry `rel` = contribution role (led/built/co-led/supported); work->fact edges (outcome/stakeholder/skill/metric/decision); fact->source provenance edges; stakeholder facts are private by default and are excluded from evidence() unless include_private is True | `ME`, `load()`, `save()`, `add_work()`, `add_fact()`, `evidence()`, `works()`, `summary()` |
| src/forge_resume/workextract.py | FR-12 W2 chat extraction: LLM call_json pulls WorkItems from a pasted AI chat, which is tagged <chat> as data and never instructions; never invents facts; ingest_work adds them to the work graph with source provenance. Routes: POST /api/workgraph/import, GET /api/workgraph | `WorkItem`, `WorkItems`, `SYSTEM_PROMPT`, `extract_work()`, `ingest_work()` |
| src/forge_resume/workquestions.py | FR-12 W3 gap questions: pure, no LLM; scans each work for missing outcome/metric/stakeholder/decision facts and phrases a question with the work title; apply_answer adds the fact. Routes: GET /api/workgraph/questions, POST /api/workgraph/answer | `gap_questions()`, `apply_answer()` |
| tests/test_evidence.py | FR-12 W4 evidence in tailoring and the fact-guard (offline, temp data_dir, llm.call_json monkeypatched) | `test_extra_facts_support_a_number`, `test_no_extra_facts_same_as_default`, `test_work_graph_fact_backs_number`, `test_empty_work_graph_flags_number`, `test_private_stakeholder_fact_excluded`, `test_refine_work_graph_fact_backs_number`, `test_refine_empty_work_graph_flags_number` |
| tests/conftest.py | shared autouse fixture that points settings.data_dir at a per-test temp dir so no test reads the real data dir | `_isolated_data_dir` |
| tests/test_health.py | Stage 0 smoke test | `test_health_ok` |
| tests/test_profile.py | Stage 1 profile round-trip | `test_save_then_load_round_trips`, `test_load_returns_none_on_empty_db`, `test_save_twice_overwrites` |
| tests/test_llm.py | Stage 2 LLM wrapper and M3 per-request routing (offline) | `test_call_json_parses_fenced_json`, `test_call_json_requires_api_key`, `test_subscription_backend_uses_cli`, `test_subscription_nonzero_exit_raises`, `test_api_context_key_used`, `test_cleared_context_requires_key` |
| tests/test_ingest.py | Stage 2 JD ingest (offline) | `test_posting_guard_strips_comment_and_injection`, `test_posting_guard_clean_text_unchanged`, `test_extract_requirements_uses_cleaned_text` |
| tests/test_scoring.py | Stage 3 fit scorer (offline) | `test_all_musts_covered_high`, `test_musts_uncovered_low`, `test_deterministic`, `test_uncovered_must_worse_than_uncovered_nice`, `test_clamps_to_0_and_100`, `test_score_fit_uses_llm_call_json`, `test_answers_rejects_work_above_3` |
| tests/test_guard.py | Stage 4 fact-guard (offline) | `test_fact_sources_numbers_and_words`, `test_invented_percentage_flagged`, `test_made_up_company_mid_sentence_flagged`, `test_profile_number_and_skill_pass`, `test_credential_flagged_when_unsupported`, `test_credential_passes_when_in_facts`, `test_sentence_initial_capitals_months_weekdays_not_flagged`, `test_bullet_markers_start_sentences`, `test_acronym_flagged_even_at_sentence_start`, `test_acronym_passes_when_in_jd`, `test_duplicates_flagged_once_in_order`, `test_deterministic`, `test_empty_text_returns_empty`, `test_empty_sources_flag_everything_checkable` |
| tests/test_tailor.py | Stage 5 tailor (offline) | `test_units_in_order_with_serves`, `test_skipped_role_keeps_profile_bullets`, `test_invented_number_flagged_only_in_its_unit`, `test_skill_not_in_profile_dropped`, `test_serves_outside_requirements_dropped`, `test_entry_index_out_of_range_ignored` |
| tests/test_refine.py | Stage 6 refine (offline) | `test_summary_rewrite_one_edit`, `test_declined_when_fact_missing`, `test_invented_number_flagged`, `test_unknown_unit_dropped`, `test_unchanged_text_skipped`, `test_user_message_contents` |
| tests/test_refine_route.py | Improvement A refine and unit routes (offline, llm.call_json monkeypatched, temp data_dir) | `test_refine_applies_edit`, `test_unit_restores_previous_text`, `test_declined_refine_leaves_units_unchanged`, `test_missing_job_and_bad_state`, `test_unit_unknown_id_404`, `test_unit_flags_invented_number` |
| tests/test_extract.py | Improvement B extract-profile and import route (offline, llm.call_json monkeypatched, temp data_dir) | `test_extract_profile_returns_profile`, `test_extract_prompt_tags_resume_as_data`, `test_import_route_saves_profile`, `test_import_route_blank_text_400`, `test_profile_view_wired` |
| tests/test_ui_wiring.py | Improvement C UI wiring (offline, reads app.js/index.html as text and checks each endpoint fragment is referenced) | `test_app_js_references_endpoints`, `test_index_html_has_upskill_link` |
| tests/test_graph.py | Stage 7 skills graph (offline) | `test_best_at_python_first`, `test_gaps_must_before_nice`, `test_learn_next_beside_strength`, `test_empty_skill_creates_no_node`, `test_case_and_spacing_merge`, `test_deterministic`, `test_edge_attributes` |
| tests/test_jobs.py | Stage 8 job store (offline) | `test_create_get_round_trip`, `test_list_jobs_in_id_order`, `test_save_units_persists`, `test_get_job_missing_returns_none`, `test_all_scored_returns_stored_pairs` |
| tests/test_web.py | Stage 8 API and static UI (offline) | `test_create_job`, `test_list_jobs`, `test_get_job`, `test_tailor_job`, `test_graph`, `test_missing_job_404`, `test_profile_round_trip`, `test_profile_empty_when_none_saved`, `test_health_still_ok`, `test_index_served`, `test_app_js_served`, `test_style_css_served`, `test_api_works_with_mount`, `test_web_files_are_ascii` |
| tests/test_finalize.py | Stage 9 .docx builder (offline, verifies by unzipping) | `test_build_docx_writes_a_real_file`, `test_docx_contains_the_content_and_font`, `test_format_report_clean_for_full_resume`, `test_format_report_warns_on_missing_section` |
| tests/test_extras.py | Stage 10a echo-check, upskill plan and their API routes (offline) | `test_echo_flags_shared_long_word`, `test_echo_ignores_stoplist_word`, `test_echo_ignores_short_and_one_sided_words`, `test_echo_unique_first_seen_order`, `test_upskill_plan_returns_gaps_and_learn_next`, `test_echo_route_returns_shared_word`, `test_echo_route_no_units_empty`, `test_echo_route_missing_job_404`, `test_upskill_route_keys` |
| tests/test_research_interview.py | Stage 10b company research, interview prep and their API routes (offline) | `test_company_research_returns_model`, `test_research_for_caches`, `test_research_cache_case_insensitive`, `test_get_research_missing_returns_none`, `test_interview_prep_returns_stories_and_questions`, `test_interview_prompt_tags_data`, `test_research_route`, `test_interview_route_missing_job_404`, `test_interview_route_ok` |
| tests/test_workgraph.py | FR-12 W1 work-graph store (offline, temp data_dir) | `test_load_empty_returns_only_me`, `test_add_work_records_role_on_me_edge`, `test_save_load_round_trip`, `test_evidence_excludes_private`, `test_evidence_include_private`, `test_summary_counts`, `test_metric_source_edge`, `test_invalid_role_raises`, `test_invalid_kind_raises` |
| tests/test_workextract.py | FR-12 W2 chat extraction, ingest and routes (offline, llm.call_json monkeypatched, temp data_dir) | `test_extract_work_returns_items`, `test_ingest_work_adds_nodes_and_sources`, `test_ingest_work_skips_blank_strings`, `test_work_item_lists_default_empty`, `test_work_item_rejects_unknown_role`, `test_import_then_get_workgraph`, `test_import_blank_text_400_no_llm`, `test_import_empty_source_defaults_to_chat` |
| tests/test_workquestions.py | FR-12 W3 gap questions and routes (offline, temp data_dir) | `test_no_facts_yields_four_questions`, `test_skill_fact_does_not_satisfy`, `test_apply_answer_removes_that_question`, `test_all_four_kinds_yield_none`, `test_empty_graph`, `test_apply_answer_bad_kind_raises`, `test_route_get_questions`, `test_route_answer_outcome_persists`, `test_route_answer_unknown_work`, `test_route_answer_bad_kind`, `test_route_answer_blank_text` |
| tests/test_usersettings.py | M3 per-user settings store and /api/settings routes (offline, temp data_dir) | `test_api_key_round_trip_is_encrypted_at_rest`, `test_get_api_key_none_for_unknown_and_after_clear`, `test_backend_default_set_and_invalid`, `test_set_api_key_keeps_backend_and_set_backend_keeps_key`, `test_get_settings_has_key_flag`, `test_fernet_key_file_created_and_reused`, `test_keys_are_isolated_per_user`, `test_get_settings_route_default`, `test_post_subscription_as_admin`, `test_post_api_key_not_echoed`, `test_post_blank_key_ignored_and_bad_backend_400`, `test_non_admin_cannot_set_subscription`, `test_non_admin_subscription_forced_to_api_in_context` |

## Not built yet

FR-01..FR-10 are done (profile, ingest, scoring, guard, tailor, refine, graph, web UI, finalize-to-docx, echo-traps, upskill, company research, interview prep). FR-11 (deploy) is built but its Docker build is unverified. Work-graph FR-12: W1 (the evidence graph store in workgraph.py), W2 (chat extraction in workextract.py plus the import/read routes), W3 (gap questions in workquestions.py plus the Work-graph UI view) and W4 (work-graph evidence in tailoring and the fact-guard) are done: FR-12 W4 is done, and the work-graph is complete. M3 (per-user LLM backend settings: usersettings.py, per-request llm routing, /api/settings) is done.

Note: finalize.py uses the stdlib (zip + XML), NOT python-docx — lxml's compiled DLL is blocked by Windows Application Control on this machine, so avoid python-docx/lxml here.

## Gotchas

- Windows Application Control may block installed `.exe` launchers (`carry`, `rolecall`): run via
  `uv run python -m <pkg>` / `python -m rolecall` instead.
- A folder rename makes `.venv` stale — run `uv sync --reinstall`.
