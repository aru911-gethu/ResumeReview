# forge_resume — PLAN

The source of truth for what this is, how it's built, and what's next. The living decision ledger is
in carrycontext (project `forge_resume`): `cd carrycontext && uv run python -m carrycontext.cli brief -p forge_resume`.

## 1. Purpose and use cases

| ID | Use case |
|---|---|
| U1 | Paste a JD, see a true, line-by-line fit (not a guessed number) |
| U2 | See a skills graph: best-at, gaps, learn-next, from real JDs |
| U3 | Tailor the resume unit by unit, with every bullet tagged to the JD requirements it serves |
| U4 | Never invent facts — a guard flags any name/number/credential not in the profile |
| U5 | Refine by chat (Undo; declines if it needs a fact you don't have) |
| U6 | Finalize to a PDF in Arun's exact format |
| U7 | Extras: company research, interview prep, upskill plan |

## 2. Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.12 |
| Web | FastAPI + uvicorn |
| DB | SQLite (Stage 1) |
| Graph | networkx (reuse proofcv) |
| Resume file | python-docx (Stage 9) |
| Brain | Claude (Stage 2) |
| UI | server-rendered HTML + vanilla JS (Stage 8) |
| Package/deploy | uv + Docker |

## 3. Architecture (target)

```
 BROWSER (HTML/JS)  ──►  FastAPI (api)  ──►  Claude (judgment/writing)
                              │
                              ├─ deterministic code: fact-guard, score-sum, graph build, docx+format
                              └─ SQLite (profile, jobs, reviews, graph)
```
Rule: must-be-identical-every-time → code; needs-judgment → Claude.

## Integrated Career and Learning Workspace (local branch, in progress)

The user authorized implementation against the proposed v0.2 PRD on 2026-11-30. The source of truth for the new incremental work is [IMPLEMENTATION.md](IMPLEMENTATION.md); [WORKSPACE-API.md](WORKSPACE-API.md) defines a provisional shared contract. This is not an approved/released product or a completed PRD acceptance suite. GitHub authentication/push and external-model activation remain paused. Baseline before new code: 187 passing offline tests. FDE selectable rubric and unapproved source/model egress are off.

- [x] Read repository guidance and create local implementation branch.
- [x] Add separate owner-scoped workspace record/revision/event store and hard-closed model gateway (197 offline tests passed at the foundation checkpoint; later modules still in progress).
- [x] Disable public signup, add transactional local owner bootstrap, and reject cross-origin/unknown-host API requests (targeted 22/22; extended negative tests 5/5).
- [x] Add persistent local login-attempt limits, direct-peer CLI handling, bounded credentials and redacted credential-validation errors (auth, limits, middleware and mounted-source checks: 31/31; prefixed auth/body-limit subset: 29/29 independently rerun; no blocker in static review; not approval for LAN/tunnel).
- [ ] Deliver reviewed evidence/JD/resume/manual application core and truthful candidate PDF release (evidence list has local text/status filtering; no graph/alias equivalence inferred).
- [ ] Deliver source-grounded learning/practice/bridge with independent assessments (local learning form now accepts a user-supplied code-version label and shows a bounded text-source/unknowns/permissions summary; no multi-file upload, generated walkthrough or external model processing; export requests can check an exact session revision atomically; the local study-pack preview hides on writes/revocation or fetched-state mismatch, and invalidates the visible preview on tab visibility or window focus before refreshing current permission (another tab changing an actively focused view is not detected until refresh); typed user-authored private-default annotations retain source identity, flag older/revoked source versions and use session-revision concurrency checks; full regeneration and note re-affirmation remain absent; inferred code candidates remain unconfirmed; Practice source drawer now requests exact historical cited source, withholds ID/version/hash mismatches and rechecks on tab/window return; actively focused remote revocation still needs refresh; shared source viewer now supports keyboard start/end line citation in JD, learning and practice, pending actual browser/assistive-tech verification).
- [ ] Deliver offline discovery source/intent/listing/ranking APIs with authenticated mounting and exact-version listing-to-role handoff (closed-group split refused, per-copy freshness and eligible handoff separated from scored copy); network connectors remain disabled until terms review (career/Discovery/UI-contract focused suite passed 72/72 after selected-release download, withdrawal and latest-release stage rules; application/UI contract subset 41/41, and executable TypeScript application + Discovery contract fixtures 4/4 after bound-release link and inherited-confirmation cleanup; role detail now displays saved Discovery structured fields with a historical-snapshot label).
- [x] Bind browser-submitted concept citations to the selected source ID, digest and session version (focused concept/UI subset: 11 passed, including same-text reimport rejection; no browser check).
- [x] Run an opt-in synthetic resume through the sandboxed loopback Chromium renderer and verify byte-identical candidate preview and approved download.
- [ ] Build the integrated React frontend and verify the resume workflow, keyboard access and PDF inspection in a browser. Locked dependency download remains unapproved.
- [ ] Deliver and verify Docker/worker operations separately; Docker was not run for this checkpoint.
- [ ] Run complete regression/build/container/browser/restore/security checks and independent verification (historical full offline Python suite: 421 passed, 1 skipped in 128.92s before the current annotation, drawer and task/resume changes; previous counts are historical. Root-path/auth/body-limit subset: 29/29, independently rerun; no blocker in static auth/exact-source review. Line-range TypeScript fixture: 12 executable cases. Bun parsed final Learning and Practice TSX, but this is not typecheck/build/browser verification. Cache-only frontend install failed because required packages were absent; it left partial node_modules but no lock/manifest changes. Network dependency install did not execute because approval expired. Actual typecheck/build, React browser/assistive-tech, container and fresh-instance restore remain unverified).

## 4. Done (with evidence)

- [x] Stage 0 — skeleton: FastAPI `/health`, config from env, `forge serve`, Docker, test. Evidence: `uv run pytest` green.
- [x] Stage 1 (FR-01) — profile model + SQLite store (src/forge_resume/profile.py, data_dir/forge.db). Evidence: `uv run pytest` green (tests/test_profile.py round-trip).
- [x] Stage 2 (FR-02) — JD ingest → numbered requirements + posting-guard (src/forge_resume/ingest.py, llm.py). Evidence: `uv run pytest` green (tests/test_ingest.py, tests/test_llm.py).
- [x] Stage 3 (FR-03) — fit scorer: model answers per-requirement/overall questions, pure fit_percent sums them (src/forge_resume/scoring.py). Evidence: `uv run pytest` green (tests/test_scoring.py). Per-requirement colour display is deferred to the UI stage.
- [x] Stage 4 (FR-04) — fact-guard: pure-code check that flags numbers/percentages/years, likely names, acronyms and credential words not found in the profile or JD (src/forge_resume/guard.py). Evidence: `uv run pytest` green (tests/test_guard.py).
- [x] Stage 5 (FR-05) — tailor: builds the resume as units (summary, one per role, one per project, skills), each tagged with the requirement numbers it serves; omitted roles/projects fall back to profile bullets, skills restricted to the profile, and each unit's invented facts listed in `unverified` via the fact-guard (src/forge_resume/tailor.py). Evidence: `uv run pytest` green (tests/test_tailor.py).
- [x] Stage 6 (FR-06) — refine: proposes targeted edits to the tailored units by unit id; code drops edits with unknown ids or unchanged text, keeps `previous_text` on each edit for undo, cleans `serves` to valid requirement numbers, lists invented facts in `unverified` via the fact-guard, and passes through the model's honest refusal (`declined`) with no edits (src/forge_resume/refine.py). Evidence: `uv run pytest` green (tests/test_refine.py).
- [x] Stage 7 (FR-07) — skills graph: `build_graph` builds a bipartite networkx graph (job nodes, skill nodes) from scored jobs, with job->skill edges carrying `must` and `covered`; `best_at` / `gaps` / `learn_next` are pure code over the scoring answers and return lists of `{skill, jobs, demand}` — best-at = skills covered in the most jobs, gaps = demanded-but-uncovered skills with must-haves first, learn-next = uncovered skills that sit beside covered strengths in the same jobs (src/forge_resume/graph.py). Evidence: `uv run pytest` green (tests/test_graph.py).
- [x] Stage 8 (FR-08) - job store plus API plus minimal web UI: jobs.py keeps jobs (title, company, raw JD, requirements, answers, fit, units) in SQLite; main.py serves /api/jobs, /api/jobs/{id}, /api/jobs/{id}/tailor, /api/graph and /api/profile; a plain HTML + vanilla JS UI in src/forge_resume/web/ has Jobs, Job and Graph views (src/forge_resume/jobs.py, src/forge_resume/main.py, src/forge_resume/web/). Evidence: `uv run pytest` green (tests/test_jobs.py, tests/test_web.py).
- [x] Stage 9 (FR-09) - finalize to .docx in Arun's style (Times New Roman, navy headings) using the STDLIB only (zip + WordprocessingML, no python-docx/lxml, which Windows Application Control blocks); format_report reads it back for layout warnings; route POST /api/jobs/{id}/finalize returns the file (src/forge_resume/finalize.py). Evidence: `uv run pytest` green (tests/test_finalize.py). Built by hand after rolecall was blocked by the lxml DLL policy.
- [x] Stage 10 (FR-10) - extras: echo-traps (echo.py, voice-word reuse), upskill (upskill.py, gaps + learn-next over the graph), company research with a SQLite cache (research.py), interview prep with STAR stories (interview.py); routes for each. Evidence: `uv run pytest` green (tests/test_extras.py, tests/test_research_interview.py). 90 tests total.
- [x] Stage 11 (FR-11) - deploy: dependency-light Dockerfile + compose.yaml (no lxml, so it builds on Windows and Linux); DEPLOY.md covers local run, Docker, Cloudflare Tunnel (laptop) and VPS + Caddy (always-on) with the domain. Evidence: the app runs live via uvicorn (/health, /api/jobs, /api/graph, /api/upskill all respond). CAVEAT: the containerized `docker build` is not yet verified here because Docker Desktop's engine was not running; start Docker Desktop and run `docker compose up --build` to confirm.
- [x] Improvement A - refine chat wired: routes POST /api/jobs/{id}/refine and /unit, Refine box with Undo in the job view (src/forge_resume/main.py, src/forge_resume/web/app.js). Evidence: `uv run pytest` green (tests/test_refine_route.py).
- [x] Improvement B - extract-profile onboarding: paste an existing resume (text/Markdown only), extract.py parses it into the Profile, POST /api/profile/import saves it, Profile view in the UI (src/forge_resume/extract.py, src/forge_resume/main.py, src/forge_resume/web/). Evidence: `uv run pytest` green (tests/test_extract.py).
- [x] Improvement C - hidden features exposed in the web UI: Finalize download, Echo check, Interview prep on the job view; Upskill view with Company research box (src/forge_resume/web/). Evidence: `uv run pytest` green (tests/test_ui_wiring.py).
- [x] Work-graph W1 (FR-12) - evidence graph store + node model: workgraph.py keeps a networkx DiGraph (ME -> work edges with rel = contribution role, work -> fact edges, fact -> source provenance) persisted as node_link_data JSON at data_dir/work_graph.json; stakeholder facts are private by default and evidence() excludes private facts unless include_private is True; pure code, no LLM (src/forge_resume/workgraph.py). Evidence: `uv run pytest` green (tests/test_workgraph.py).
- [x] Work-graph W2 (FR-12) - chat extraction + import/read routes: workextract.py has WorkItem/WorkItems models and extract_work(), which uses llm.call_json to pull work items from a pasted AI chat (tagged <chat> as data, never instructions; never invents facts), and ingest_work(), which adds each item to the work graph via add_work/add_fact with the source recorded; main.py serves POST /api/workgraph/import (extract, ingest, save, return summary) and GET /api/workgraph (summary + works) (src/forge_resume/workextract.py, src/forge_resume/main.py). Evidence: `uv run pytest` green (tests/test_workextract.py).
- [x] Work-graph W3 (FR-12) - gap questions + Work-graph UI view: workquestions.py is pure code with no LLM; gap_questions() scans each work node for missing outcome/metric/stakeholder/decision facts and returns {work_id, kind, question} entries phrased with the work title, and apply_answer() adds the fact via workgraph.add_fact; main.py serves GET /api/workgraph/questions and POST /api/workgraph/answer (returns the summary); the web UI has a Work-graph view listing works and gap questions with answer boxes (src/forge_resume/workquestions.py, src/forge_resume/main.py). Evidence: `uv run pytest` green (tests/test_workquestions.py).
- [x] Work-graph W4 (FR-12) - evidence in tailoring and the fact-guard: guard.fact_sources(profile, jd_text='', extra_facts=None) folds extra fact strings into the supported words and numbers; tailor() loads the work-graph, computes workgraph.evidence (shareable facts only, private stakeholder facts excluded), adds it to the prompt as optional data and passes it to the guard; refine() folds the same evidence into its guard sources, so a unit backed by a work-graph fact is not flagged unverified (src/forge_resume/guard.py, src/forge_resume/tailor.py, src/forge_resume/refine.py). Evidence: `uv run pytest` green (tests/test_evidence.py).
- [x] M1 (FR-13) - multi-user auth: users + sessions in forge.db; PBKDF2-HMAC-SHA256 password hashing (stdlib only, no bcrypt/argon2 compiled deps that Windows Application Control blocks); opaque server-side session tokens with expiry; first registered user becomes admin; /api/auth/signup|login|logout|me, current_user/require_admin deps (src/forge_resume/auth.py, main.py, config.py cookie_secure). Evidence: `uv run pytest` green (tests/test_auth.py, 12 tests).
- [x] M2 (FR-13) - per-user data isolation: profiles table keyed by user_id; jobs.user_id column; one work_graph_<user_id>.json per user; tailor()/refine() thread user_id; every data route Depends(current_user) and scopes by user.id, anonymous -> 401 (src/forge_resume/profile.py, jobs.py, workgraph.py, tailor.py, refine.py, main.py). Evidence: `uv run pytest` green (tests/test_isolation.py proves two users can't see each other's data). 156 tests total.
- [x] M3+M4 (FR-13) - per-user LLM backends: usersettings.py stores a Fernet-encrypted Anthropic key + backend choice per user (key in data_dir/fernet.key); llm.call_json routes per request via a ContextVar - 'api' uses the anthropic SDK with the user's key, 'subscription' shells out to the local `claude` CLI (admin only, and non-admins are forced back to 'api' in the request context); GET/POST /api/settings. Built by rolecall (branch rolecall/20261129-090906, 14 model calls, passed all 4 steps first try, zero fixes on review). Evidence: `uv run pytest` green (tests/test_usersettings.py). 173 tests total. CAVEAT: the subscription path's `claude -p` JSON robustness is unproven until a live smoke test.
- [x] M5 (FR-13) - login/settings UI: web/app.js boots via GET /api/auth/me and gates the app behind an auth screen (login/signup toggle, error display); user bar with username/role + logout; Settings view (GET/POST /api/settings) to choose backend (subscription shown only to admin) and paste an API key (password field, cleared after save, never rendered). Built by rolecall (branch rolecall/20261129-091659, 11 model calls, 3 steps first try). Evidence: `uv run pytest` green (tests/test_ui_auth.py); live smoke confirmed 401-before-login, signup->admin, settings set, key not leaked. 177 tests total.
- [x] M6 (FR-13) - deploy: DEPLOY.md updated for the host (uvicorn) run mode required by the subscription backend, FORGE_COOKIE_SECURE=true behind the Cloudflare Tunnel, per-user BYOK vs admin subscription, and the "trusted people only, no rate limit yet" caveat. README status -> multi-user v0.2.

## 5. Backlog

| ID | P | Task | Where | Done when |
|---|---|---|---|---|
| FR-01 | P0 | Profile model + SQLite store | src/forge_resume/profile.py, data/ | can load Arun's profile and read it back |
| FR-02 | P0 | Ingest a JD → numbered requirements (+ posting-guard) | ingest.py | pasted JD → clean requirement list |
| FR-03 | P0 | 6-question fit scorer, app sums it | scoring.py | JD shows fit % + per-req 🟢🟡🔴 |
| FR-04 | P0 | Fact-guard (names/numbers/credentials/%/years) | guard.py | invented "53%" flagged, real number passes |
| FR-05 | P0 | Tailor (units + serves) | tailor.py | tailored resume as units with serve-tags |
| FR-06 | P1 | Refine chat (Undo, decline-on-invented) - DONE: route + UI wired (Improvement A) | refine.py | "lead with eval work" rewrites + undo |
| FR-07 | P1 | Skills graph (best-at/gaps/learn-next) | graph.py | names best-at + real gaps from JDs |
| FR-08 | P1 | Web UI (Jobs, Review, Graph, Profile) | web/ | tailor+refine in the browser |
| FR-09 | P1 | Finalize: docx in Arun's format + format guard | finalize.py | PDF matches the master |
| FR-10 | P2 | Extras: echo-traps, company research, interview, upskill - DONE: echo.py, upskill.py, research.py, interview.py built (API plus UI wired, Improvement C) | echo.py, upskill.py, research.py, interview.py | each as a tab (UI wired, Improvement C) |
| FR-11 | P2 | Deploy: Docker + domain (Cloudflare Tunnel / VPS) | — | domain opens the app |
| FR-13 | P1 | Multi-user: auth + isolation (M1-M2 DONE), per-user LLM backends/BYOK (M3), admin subscription backend via Agent SDK (M4), login + settings UI (M5), Cloudflare Tunnel deploy (M6) | auth.py, llm.py, web/ | each user has a private login, profile and resume; admin can use the Claude subscription, others BYOK |
| FR-12 | P2 | Work-graph: persistent career evidence graph beneath the resume - Work, Contribution role, Outcome, Stakeholder, Skill, Metric, Decision, Source; confidential detail stays private and is never auto-published. W1 (store + node model), W2 (chat extraction + routes), W3 (gap questions + UI), W4 (evidence in tailoring and the fact-guard) DONE - W1-W4 complete | workgraph.py | evidence graph saves/loads and evidence() returns only shareable facts |

## 6. Structure gaps and target layout

Target matches the project-standard layout. Stages add one module each under `src/forge_resume/`.

## 7. Naming

Decision: `forge_resume` (PyPI free; package `forge_resume`; CLI `forge`). Suggested GitHub description:
"Tailor a resume to a job description, honestly — true fit, a skills graph, no invented facts."
Topics: resume, job-search, fastapi, llm, claude, networkx.

## 8. Decisions log

Mirrors carrycontext. Key ones: build our own on the proofcv spine (learn by doing); re-implement
Dossier ideas (AGPL-safe) + copy ai-job-search (MIT) + reuse proofcv & the Vercel app; build with
rolecall; deploy via Docker + domain. Rejected: adopt Dossier wholesale; keep the Vercel serverless
app; rewrite in Next.js.

## 9. UC-09 one job end to end (2026-12-02)

Status: built on `work/uc09-one-job` (S1.0-S1.9), not merged. The end-to-end test `tests/test_uc09_one_job.py`
passes with AI off and with the model mocked; full suite 695 passed, 5 skipped. Owner review (REVIEW-UC09) pending.

| Decision | Built default | Answered? |
|---|---|---|
| O1 block release until every cited fact is confirmed | `FORGE_REQUIRE_CONFIRMED_FACTS_FOR_RELEASE=false` | no |
| O2 unconfirmed facts may support a fit match | `FORGE_ALLOW_UNCONFIRMED_FACTS_IN_FIT=false` | no |
| O3 unconfirmed and private fact text may go to a model | yes, under the `career_private` consent | no |
| O4 target salary | none until the owner enters one; no currency conversion | no |

Still open: a browser walk of the new screens; a live AI walk (needs a key); the S1.1 auto-link-to-owner rule;
Quick start navigating straight to an existing draft. Next: UC-10 AI routing, then UC-11 to UC-13.

## 10. UC-10 AI routing and UC-11 daily job inbox (2026-12-02)

UC-10 built on `work/uc10-ai-routing` (R0, R1, R2, R4): a model, reply size, connection and daily budget per
usage, write-only connection keys, no fallback, AI work in the background queue. R3 (other providers) waits for O6.
UC-11 built on `work/uc11-job-inbox` (S2.0 to S2.6): check all due sources once (interval O5, default 6 hours),
triage and the inbox in rank order, offline evidence overlap and an optional cached AI opinion that never
reorders, the daily check through the queue (`forge discover-run`; the owner creates the scheduler entry), and
prepare up to 5 selected rows (O11) into unconfirmed roles. Both end-to-end tests pass; reviews pending.

## 11. UC-12 shortlist to mock interview (2026-12-02)

UC-12 built on `build/uc12b` (S3.1 to S3.4): the owner records `shortlisted` (never automatic, O7 default); an
interview pack from the PDF that was sent and its JD confirmation (template with no model, or the model behind the
grant), talking points only from usable facts; the owner's company notes; a mock interview with append-only
attempts, the owner's own verdict (works with AI off) and AI feedback with a server check of numbers no cited fact
states; save an answer as a staged, private fact; Today asks for interview prep until practice starts. No score,
no hiring prediction, no stage change. Both end-to-end tests pass; the mock interview screen was written but not
built or linted (no Node on the build machine); reviews pending. Still open: O7 and the rest of UC-12 gap 11.

## 12. UC-13 one learning plan fed by the job search (2026-12-02)

UC-13 built on `work/uc13-learning-plan` (S4.0 to S4.11): one skill registry per owner with owner-only merges; a
demand view that counts the owner's own saved roles ("Asked by n of your N saved roles", no market claim and no
percentage); each role gap sent to its action (reword a line, answer an evidence question, a plan item, or nothing
for an experience or constraint gap); a plan the app proposes with reasons and the owner orders, pauses and times;
material from a link preview that stores nothing and snapshots kept as references nothing can cite; with AI on,
concepts, practice items, a lesson at the assessed level, a tutor answer and a proposed grade, each quote checked
against the stored source lines and the unverifiable ones dropped and counted; a revisit ladder and bounded due
queue with no model; progress per skill that keeps work facts and the learning stage apart; and a read-only "Ask"
that cites only records it was sent. Learning never strengthens an employment claim: the only facts the slice
creates are the owner's answers to evidence questions, staged and private, and an AI-drafted rubric or grade counts
only after an owner action (an accepted AI grade stays excluded while O12 is open; O8 image text is not built).
Both end-to-end tests pass with AI off and with the model mocked, and S4.11's test walks the slice again watching
what each route wrote. The new screens were written but not built or linted (no Node on the build machine);
reviews pending. Still open: O8 and O12, gap 17 (an owner-planned experience gap) and a browser and live AI walk.

Last updated: 2026-12-02 (UC-09 to UC-13 built; awaiting owner review).
