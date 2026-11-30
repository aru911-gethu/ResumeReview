# ResumeReview: current state and recommended next steps

**As of:** 30 November 2026, IST. **Reviewed revision:** [`77869592dd01686e966a888621b35ca8ae57fe0c`](https://github.com/aru911-gethu/ResumeReview/commit/77869592dd01686e966a888621b35ca8ae57fe0c), `main`, committed 29 November at 22:35 IST. This is a review of that snapshot, not a claim about the deployed website or subsequent commits.

## 1. Bottom line

This is a substantial prototype with implemented evidence-aware resume tailoring, called **forge_resume** inside the repository. It has a real Python backend, persistent storage, authentication and a newly added React review interface. The best product idea is retaining career evidence and explaining which job requirements a resume line serves.

**Recommendation: keep the stack, pause feature expansion, and make one reliable evidence-to-approved-export workflow.** It is appropriate to develop locally; I would not widen access yet. The largest problems are silent changes after save/reload, uneven factual safeguards, disconnected workflows, and deployments that depend on uncommitted local build output.

The implementation is further along than the README, but the promises “true fit” and “never invent facts” are stronger than the controls currently justify. Tests with mocked model replies verify application logic, not the model's factual accuracy.

## 2. What has happened so far

The Git history is a fast, mostly staged build over 28–29 November:

| Period | Development | Meaning |
|---|---|---|
| 28 Nov: stages 0–3 | FastAPI/CLI skeleton, profile storage, JD extraction, weighted fit scoring | A resume and JD can become a structured, scored job record. |
| 28 Nov: stages 4–9 | Token-based fact guard, tailoring by units, chat refinement, skills graph, web UI, DOCX export | The main single-user application takes shape. |
| 28 Nov: stage 10 and improvements | Company brief, interview preparation, upskill priorities, resume text import, exposed UI actions | Additional helpers and onboarding are added. |
| 28 Nov: work-graph W1–W4 | Career evidence graph, extraction from pasted chat, gap questions, evidence in tailoring | Career context can persist beyond a single resume. |
| 29 Nov: M1–M6 | Users/sessions, private data scopes, encrypted per-user API keys, admin CLI backend, settings and deploy docs | The personal tool becomes a small multi-user application. |
| 29 Nov evening | Model selection; React/Tailwind/shadcn migration; imported line-by-line Reviews, live preview/score, custom editing, AI rewrites | A second, more interactive review experience is layered on top. |

The newest commit adds AI alternatives and question-based fine-tuning. It does not connect the new Reviews documents to the original Jobs pipeline. Some commit messages describe three imported reviews, but the runtime JSON snapshots are git-ignored and not present in a fresh clone, so their contents and deployed availability were not verified.

Sources: Git history; [PLAN](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/PLAN.md); [latest change](https://github.com/aru911-gethu/ResumeReview/commit/77869592dd01686e966a888621b35ca8ae57fe0c).

## 3. What the repo actually does today

### A. Original Jobs workflow

1. Sign up/log in and configure an Anthropic key, or use the admin-only local Claude CLI backend.
2. Paste a resume as text/Markdown. A model converts it into a profile and immediately replaces the saved profile.
3. Paste a JD. Regex removes some suspicious lines; a model extracts numbered requirements.
4. A model judges coverage, experience, education, seniority and location. Python calculates a weighted 0–100 score from those judgments.
5. Tailor the resume into a summary, one unit per experience/project, and skills. Units carry requirement references and unsupported-token warnings.
6. Chat refinement proposes edits, but the API applies and saves them immediately rather than waiting for approval.
7. Download a generated DOCX. The default Jobs path does not generate a PDF.
8. Aggregate scored jobs into strength/gap/learn-next lists. This is a graph-backed analysis, not an interactive visual graph in the current UI.

### B. New Reviews workflow

- Reads per-user JSON snapshots from `data/reviews/<user_id>/<id>.json`.
- Each snapshot embeds a base resume, job data, line-level options, explanations and precomputed scores.
- Lets the user keep a line, use a recommendation/alternative, edit it, or request AI versions.
- Constructs a formatted preview by replacing matching text in the base resume.
- Saves choices; PDF is the browser's Print/Save as PDF feature.
- **No committed API/UI/CLI entry point creates or imports these snapshots. No Job-to-Review or Review-to-DOCX connection exists.** A new user's Reviews list starts empty unless an external process populates the files.

### C. Career work-graph

Pasted chats become work nodes with contribution roles and facts such as outcomes, metrics and decisions. Stakeholder facts default to private and are excluded from normal tailoring evidence. Deterministic questions ask for missing kinds of information.

However, extraction is immediately ingested. Facts do not have a candidate-approved/verified status, raw source quote, source hash or full metric context. Tailoring receives a flat list of fact text, without its work/role/source relationships. Thus “stored evidence” is not equivalent to “approved, correctly attributed evidence.”

### D. Supporting features and limitations

- Company research is a model-written, globally cached brief. It does **not** fetch current news or cite external sources; there is no cache expiry.
- Interview preparation exists in the API but is not exposed on the React Job page.
- React has company research in Upskill, but lacks the legacy Job page's refine Undo control.
- Profile import is text/Markdown only, not PDF/DOCX file ingestion. Education and certifications are not structured profile fields and have no dedicated DOCX sections.
- Per-user model selection changes model IDs within the Anthropic/Claude backends; this is not a multi-provider abstraction.

## 4. Architecture

```mermaid
flowchart TD
    U[Browser] --> R[React UI when built]
    U --> V[Legacy UI fallback]
    R --> API[FastAPI routes and session auth]
    V --> API
    API --> DB[(SQLite: users, profiles, jobs, settings, company cache)]
    API --> WG[Per-user work-graph JSON]
    API --> RV[Per-user review JSON]
    API --> LLM[Per-request model router]
    LLM --> A[Anthropic API with user key or server fallback]
    LLM --> C[Admin-only host Claude CLI]
    API --> G[Deterministic scoring, token checks and graph analysis]
    API --> D[DOCX builder for Jobs]
    R --> P[Browser print for Reviews PDF]
```

The small modules and separation of model judgment from deterministic calculations are sensible. SQLite is reasonable for this stage. A database/vector-store/framework rewrite is not the next useful investment.

## 5. What is good and should stay

- Small, understandable backend modules and typed model-output schemas.
- Weighted score arithmetic is explicit and deterministic given the model's answers.
- Tailoring restricts selected skills to profile skills and falls back to original bullets when model entries are missing.
- Job/profile access is user-scoped, SQL is parameterized, and review paths are restricted. This review found no direct cross-user lookup bypass in the inspected routes.
- PBKDF2 password hashes use random salts and 600,000 rounds; sessions are opaque, server-side, expiring and revocable.
- API keys are encrypted at rest and not returned to the browser. Subscription access is admin-restricted.
- The preview beside line-level choices is a useful product direction.
- Dependency lockfiles, offline-oriented tests and a non-root container are good foundations.

## 6. Highest-priority findings

Severity below reflects product impact; it is not a formal security rating. “Reproduced” means the limited synthetic probes described in section 10, not a browser or production test.

### F1. Saved Reviews do not reliably restore the same resume

**Priority: P0, correctness. Reproduced pure-function fallback behavior plus confirmed state/persistence mismatch.**

`ReviewDetailPage.tsx:198–201` saves `choices` and `custom`, but `158–166` restores only choices. AI alternatives exist only in `aiAlts` state and are never saved. `rawChosen`, lines 42–50, falls back to the original line for a missing `ai-N`, or to the recommended line for a missing custom value.

Observed synthetic outcomes: an AI selection resolves to “Original line.” after alternatives are absent; a custom selection resolves to “Recommended line.” after custom state is absent. The saved selection key can remain unchanged while the preview text changes; a missing AI alternative no longer has a visible option card.

**Fix:** persist selected text and all supporting state in a versioned server record. Restore it completely. Use stable line IDs rather than item positions. Add save/reload tests covering every option and account changes.

[Source](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/frontend/src/pages/ReviewDetailPage.tsx#L123-L208).

### F2. Factual safety is inconsistent and cannot establish claim truth

**Priority: P0 for trustworthy output. Reproduced selected-function behavior.**

- `guard.py` pools supported words/numbers across all profile entries and extra facts. It checks token presence, not relationships, ownership, period or units. `_norm_number` removes `%`, so even units are not preserved.
- In a **synthetic example, not a candidate accomplishment**, a profile says “Supported ... 27%” and separately “55 million ... cumulatively.” Both “Led ... 55%” and “55 million ... annually” return no warnings.
- `reviews.py:27–61` has an instruction prompt named `_FACT_GUARD`, but never calls the deterministic guard. A mocked model reply adding a fabricated financial result is returned unchanged.
- The finalize route only checks whether units exist. It does not block unresolved `unverified` warnings.
- Recommended existing lines are selected by default; the first new AI version is auto-selected. Refinements are saved automatically. These are weak approval boundaries for a truth-sensitive tool.

**Fix:** create claim-level evidence records, require user confirmation of extracted facts, validate attribution/context, and gate export on unresolved material claims. Treat a token checker as a warning tool, not proof. A model may propose; the user approves the claim and wording.

Sources: [guard](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/guard.py#L47-L107), [Reviews suggestions](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/reviews.py#L27-L61), [finalize route](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/main.py#L300-L314).

### F3. Public access needs explicit bootstrap, access and spending controls

**Priority: P0 before widening access. Conditional code findings, not reproduced attacks.**

- A user without a personal key falls back to the server's `ANTHROPIC_API_KEY` if configured. With open signup, another user can therefore incur owner charges. No fallback key means that particular exposure does not apply.
- The first registrant becomes admin. The count-then-create operation is not atomic. A fresh instance exposed before owner registration can give admin access to somebody else; the deploy guide registers after exposing the tunnel.
- No login/request throttling or per-user model-spend quotas were found.
- Secure cookies default off, which is acceptable for local HTTP but requires explicit production configuration.
- Admin subscription requests invoke host `claude -p` with untrusted input and no explicit tool/cwd isolation. Tool execution was **not verified**, so this is a hardening concern, not a proven host compromise.

**Fix:** bootstrap admin locally before exposure, use invite-only access, require non-admin users' own keys, add rate/spend limits, and enforce production cookie settings. Isolate any host CLI process and validate its supported non-tool mode before use.

Sources: [key fallback and CLI](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/llm.py#L46-L93), [registration](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/auth.py#L109-L124), [deploy guide](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/DEPLOY.md#L70-L93).

### F4. Clean deployments do not reproduce the newest UI, and data is not durable by default

**Priority: P0 before deployment. Confirmed configuration mismatch, container not built.**

The Dockerfile copies `src` but does not build React. `web_dist` is git-ignored, and FastAPI falls back to legacy `web/` when it is absent. A clean clone built as documented therefore serves the older interface without Reviews. A developer's locally generated `web_dist` can change this outcome, making it working-tree dependent.

`compose.yaml` has no persistent data volume. Replacing the container loses users, profiles, reviews and encryption keys unless the operator adds persistence. Encryption-key creation is also non-atomic, and storing the key beside the database protects against a database-only leak, not a full data-folder leak.

**Fix:** build React in an image stage, fail a production build if its assets are missing, include a data volume by default, and test backup/restore including the encryption key. Keep one supported frontend after parity is restored.

Sources: [Dockerfile](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/Dockerfile), [fallback](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/main.py#L412-L417), [compose](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/compose.yaml).

### F5. The two resume workflows need one versioned document model

**Priority: P1, product completeness. Confirmed source finding.**

Jobs stores profile-derived units in SQLite; Reviews stores a separate base resume and decisions in JSON. There is no built-in way for a new user to generate a Review from a Job, and approved Review choices cannot use the Jobs DOCX exporter.

**Fix:** keep the interactive Reviews UI, backed by a shared resume version record linked to profile version, job version, evidence IDs and approval state. Generate previews and exports from the same selected-text snapshot. Do not maintain two separately mutable resumes.

### F6. Scores suggest more precision than the evidence warrants

**Priority: P1. Arithmetic reproduced; interpretation is a product assessment.**

- Jobs fit is a weighted rubric over model judgments, not an ATS result, hiring probability or independently validated “true” fit.
- Coverage is a boolean. There is no deterministic check that a covered answer's evidence exists in the profile. A synthetic answer with `covered=true`, empty evidence and maximum other ratings produces 100.
- Reviews' 0–10 estimate interpolates between imported `before` and `cap` based on selected pre-scored alternatives. It is not a fresh evaluation of the preview. Custom text is unscored; AI text inherits the base line score in the calculation.
- Job fit remains the original profile-based snapshot. Tailoring better wording should not magically increase genuine experience fit. A profile/evidence change should explicitly invalidate the snapshot or offer re-scoring.

**Fix:** separate requirement coverage, evidence confidence and writing quality. Show the rubric/model/version and real evidence per requirement. Mark new text “not evaluated” until independently reviewed. Never turn accepting suggestions into apparent hiring-likelihood improvement.

Sources: [scoring](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/scoring.py), [live estimate](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/frontend/src/pages/ReviewDetailPage.tsx#L174-L189).

### F7. Export fidelity and upgrades need real acceptance tests

**Priority: P1. Mixed source findings and limited probes.**

- The standard tailoring label includes role/company but not stored employment dates; DOCX receives units and basics, not full experience. Standard export omits those dates. There are no dedicated education/certification sections.
- `format_report` checks heading strings and the presence of a font name. A synthetic 15,000-word summary returns no warnings. This does not validate page count, clipping, content completeness or matching the master template.
- Reviews print CSS does not establish a tested A4/two-page layout or Word/PDF parity. Print clipping inside the scroll container is an unverified risk, not an observed failure.
- Text replacement does not verify anchor matches. Synthetic unmatched text silently leaves the base unchanged. Literal `$&` in replacement text expands to the matched line rather than staying literal.
- The original single-user database uses table `profile`; current code reads `profiles` and does not copy the old row. The synthetic legacy row remains stored but `load_profile(1)` returns `None`. Legacy work-graph filenames also changed without an explicit migration.

**Fix:** render a complete structured resume including chronology and education, use stable section/line IDs, and test generated documents. Add versioned migrations and an upgrade fixture rather than relying on “self-heal” comments. Do not delete legacy data during migration.

Sources: [tailoring assembly](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/tailor.py#L113-L146), [DOCX](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/finalize.py#L75-L135), [profile storage](https://github.com/aru911-gethu/ResumeReview/blob/77869592dd01686e966a888621b35ca8ae57fe0c/src/forge_resume/profile.py#L48-L79).

## 7. How this relates to your existing resume work

Your earlier local resume workflow has stronger editorial and release discipline than this app currently encodes. The app is a useful interface foundation, but should not automatically supersede that workflow.

I read `resume-rebuild/full-resume/v13-program-balanced/BUILD-NOTES.md` for this comparison. It records the unchanged official title, distinct mechanisms and attribution, candidate-asserted versus independently corroborated evidence, two-page A4 layout checks, text parity and hashes. Those are documented baseline properties, not checks re-run on the earlier files during this repository audit.

Bring those controls into the app:

| Existing need | App improvement |
|---|---|
| Official employment title remains unchanged | Immutable employment facts; target-role headline as a separate field. Remove the global hard-coded “Program Manager” rewrite instruction in a multi-user app. |
| Program vs Product variants | Explicit role lens with its own rubric and version, rather than mixing scores or facts. |
| Candidate assertions are not external proof | Claim statuses such as extracted, candidate-confirmed, corroborated, unresolved and rejected, independent of privacy status. |
| Metrics retain personal share, time period and context | Store each metric with unit, denominator, baseline/end state, period, annual/cumulative basis, attribution, maturity (prototype/pilot/production) and source. |
| Approval is program-by-program | Keep approved sections locked until explicitly reopened; additions remain proposed, not auto-applied. |
| Stable section-review configuration | Save rubric version, source snapshot hash, model version and reviewer output. A style score is not a JD fit or ATS score. |
| Two-page approved output | Test A4, section ordering, bullet limits, PDF pagination/clipping, and normalized text parity against the selected resume version. |

Do not bulk-import full internal Amazon chat histories into a personal/external model-backed tool. Use redacted, approved career facts and comply with your employer's data policy. “Private” in a graph is a tailoring visibility flag, not permission to send confidential data externally; chat extraction already transmits the pasted source to the configured model.

## 8. Recommended next milestone

**Milestone: “A new user can produce a truthful, approved resume that saves and exports exactly as reviewed.”**

Work in this order:

| Order | Work | Done when |
|---|---|---|
| 1 | Stabilize persistence and preview | Original/recommended/alternative/custom/AI selections survive save, reload and navigation with identical text; anchor failures are visible; stable IDs and optimistic version checks prevent silent overwrites. |
| 2 | Close truth and approval gaps | Extraction is proposed until confirmed; every material claim has evidence/context; unsupported model additions are flagged; edits require acceptance; unresolved claims cannot silently reach final export. |
| 3 | Make deployment reproducible and private | Clean build includes React; persistent storage and restore are tested; admin bootstrap precedes exposure; invites, throttling, BYOK enforcement and production cookies are in place. |
| 4 | Connect Jobs to Reviews and exports | One profile/JD produces a versioned Review inside the app; approved choices feed the exact document snapshot used by DOCX/PDF renderers. |
| 5 | Add quality gates and honest score labels | Frontend save/reload tests, real-auth isolation tests, export content/layout checks, upgrade tests and CI run for each change; all score types have clear meanings. |

Start with correctness rather than a framework rewrite, extra agents, additional model providers or more career-advice tabs. Keep company/news helpers secondary until they have dated citations or clearly say they are non-current model summaries.

## 9. Additional improvements after the milestone

- Add profile editing and import preview/diff rather than replacing the profile immediately.
- Restore refine Undo and interview access in React; centralize expired-session handling and error/retry states.
- Generate TypeScript types from the API schema. Currently `GraphItem.jobs` is typed as a string array although the backend returns a count; the UI hides that value. `Unit.serves` is also typed as strings despite backend integers.
- Add atomic file writes or move graph/review documents into SQLite transactions. Back up and restore them consistently.
- Fix the login timing dummy hash: unknown users currently take 1 PBKDF2 round rather than 600,000. Signup already reveals taken usernames, so this is lower priority than access/spend controls.
- Expose safe key removal/rotation; handle missing/corrupt encryption keys without turning every authenticated route into an opaque error.
- Add model-call timeouts, typed failure handling, bounded inputs, usage/cost records and controlled retries. Never log resume source or keys by default.
- Update README/PLAN/frontend documentation and release versions. README says v0.2 while package/app metadata still says 0.1.0; React/Reviews and build requirements are missing from the main docs.
- Add a license and document third-party reuse before opening the project for broader contribution.

## 10. Review method and verification limits

### Completed

- Read the GitHub repository and history, cloned an isolated snapshot, and inspected the core backend, routes, React pages, deployment files and tests.
- Independent static security and UI reviews were performed; the synthesized findings above take precedence over their ancillary notes.
- Counted **187 test functions across 26 test files** via Python AST. This is not a pytest collection count and not a passing-test claim. README's 177 is stale relative to current source functions.
- Ran stdlib-only synthetic probes of selected real Python functions using minimal import/model stubs and AST extraction. Results are in `verification-results.json`.
- Ran extracted pure TypeScript preview/selection functions on synthetic input using the installed local runtime, without package installs. Results are in `ui-verification-results.json`.
- Synthetic temporary DOCX/DB files were automatically cleaned by the probe. No repository source edits or remote changes were made.

### Blocked or not performed

- Full pytest did **not** run: the lead's offline locked uv command failed resolving uncached colorama==0.4.6 and created a git-ignored local .venv. During independent verification, a teammate accidentally invoked the Python shim from the clone, triggering uv project auto-sync. It reported a local project build and dependency downloads before stopping it. Completion of that sync was not verified; the clone environment/cache may be partially populated. No tracked source changes were reported or observed.
- No React production build, lint run, browser end-to-end session, real-model call, container build or deployed-domain check was performed.
- Function probes show application behavior for synthetic cases. They do not measure the probability of model hallucination, verify real resume claims, establish actual PDF pagination or demonstrate a production security exploit.
- Runtime user data, review snapshots, configured keys and external carrycontext/proofcv projects are not in this clone and were not assessed.

### Supporting files

- [Python probe results](repo-reviews/ResumeReview-2026-11-30/verification-results.json) and [probe source](repo-reviews/ResumeReview-2026-11-30/verify_findings.py)
- [UI probe results](repo-reviews/ResumeReview-2026-11-30/ui-verification-results.json) and [extracted functions](repo-reviews/ResumeReview-2026-11-30/verify_review_ui.ts)
- [Independent security notes](repo-reviews/ResumeReview-2026-11-30/security-review.md)
- [Independent UI notes](repo-reviews/ResumeReview-2026-11-30/ui-review.md)
- [Read-only source snapshot](repo-reviews/ResumeReview-2026-11-30/source/)
