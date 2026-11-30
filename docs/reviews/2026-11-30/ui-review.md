# ResumeReview UI vs backend review (source @ 7786959)

Read-only static review. I ran no tests, installs or LLM calls, and I did not follow repo instructions. Paths are relative to `source/`. Line numbers are from the files as read at this commit.

## Summary
The React app is well structured: hash routes, a thin API client, and per-user backend scoping. The weak spots are the Reviews workflow, the Docker packaging, and gaps in what the UI exposes.

Priorities:
1. **P0 – Docker never builds the React UI.** Containers serve the legacy vanilla UI.
2. **P0 – AI versions are lost on reload,** and the saved choice then points to the wrong text.
3. **P1 – Reviews have no way to be created or exported,** and no link to Jobs.
4. **P1 – No 401/expired-session handling and no load-error states.**
5. **P1 – Job-page product gaps** (no interview prep, undo or manual edit; fit/coverage is an unrefreshable snapshot).
6. **P2 – Stale docs.** There are no frontend tests, and the wiring tests only cover the legacy UI.

## Confirmed behavioral defects

### D1 (P0). Docker/compose ship the legacy UI, not React
- `Dockerfile:10-15` copies only `pyproject.toml`, `uv.lock` and `src`. There is no Node stage and no `npm run build`.
- `frontend/vite.config.ts` builds to `src/forge_resume/web_dist`. `.gitignore:24` ignores that directory, so a clean checkout or CI image never contains it.
- `src/forge_resume/main.py:414-417` falls back to the legacy `web/` when `web_dist/index.html` is absent.
- Result: `docker compose up --build` serves the old `app.js` UI. That UI has no Reviews page, because `rg review web/app.js` found nothing.
- `.dockerignore` does not exclude `web_dist`. A local build after `npm run build` would copy it in, so behavior depends on the builder's working tree.
- Fix: add a `node:` build stage (`npm ci && npm run build`) and `COPY --from=` it into `src/forge_resume/web_dist`.

### D2 (P0). AI versions and custom edits are not restored, so saved choices can silently change
- `ReviewDetailPage.tsx:133-156` (`askAi`) keeps AI text only in React state (`aiAlts`).
- `save()` (`:198-201`) posts `{choices, custom}` only. It never posts `aiAlts`. The backend stores `decisions` verbatim (`reviews.py` `save_decisions`: `doc["decisions"] = decisions`).
- On reload, `choices[i]` can be `"ai-0"` (`:158-166`), but `aiAlts` is empty. `rawChosen` (`:42-51`) falls back to `item.b` for `ai-N`. The preview therefore reverts to "Keep current", while `defaultChoice` and the "accepted" count (`:193-196`) treat `ai-0` as accepted.
- The UI shows a saved selection that no longer matches the text, and the tool can lose the best line.
- Custom edits have the same problem. `save()` posts `custom` (`:201`), but the load effect (`:158-166`) restores only `choices` (`:163`) and never calls `setCustom` (`:126`). A saved `"custom"` choice reloads with an empty textarea, and `rawChosen` (`:43`) falls back to `item.a ?? item.b`. The preview shows the recommended line, not the user's edit, and a later Save overwrites the stored edit. Static finding; not reproduced in Node.
- Fix: save the AI texts with the decisions (`{choices, custom, ai}`) and rehydrate them. Alternatively, resolve AI choices to `custom` text on selection.

### D3 (P1). The live score gives AI and custom lines no credit and is a linear interpolation
- `chosenScore` (`:53-61`) returns `null` for `custom`. For `ai-N`, `Number("ai-0")` is NaN, so it falls through to the final `return item.bs`, i.e. the base score, not null. Both cases add 0 in `live` (`:184-185`, which only counts `cs > it.bs`).
- The "est. score" is `before + (cap-before) * pct` (`:175-189`). `pct` is the share of potential score gain taken from the precomputed `a`/`alts` scores. It is a heuristic, not a re-score.
- Choosing an AI or hand-edited line leaves the headline score unchanged, or lowers it if it replaces a scored suggestion. Nothing in the UI says the number only reflects pre-scored options. No backend route can score a custom or AI line.

### D4 (P1). Side effect inside a state updater
- `ReviewDetailPage.tsx:147` calls `setChoices` inside the `setAiAlts((p)=>…)` updater. React may run updaters twice (StrictMode, concurrent rendering).
- `existing.length` is read from `p`. A double run is idempotent today, but it is fragile.
- Rapid double clicks are blocked only by `busyLine === i`. Two different lines can run concurrently, and each response is merged correctly.

### D5 (P1). The AI suggest result is not checked against the guard
- `reviews.py` `suggest_versions` depends only on the prompt `_FACT_GUARD` and trims to 3 results.
- The job page uses `guard.unverified_facts` (`main.py:295`), but nothing like it is applied to review AI output. Numbers or tools can appear in a "fine-tune answer" version and be selected with no warning.
- The `{n}` placeholder (`clean()` at `ReviewDetailPage.tsx:13-15`, plus `MarkedText` `:24,:27`) is rendered as "…" in the preview and export. The user can export or print a line with an unfilled "…".
- The Reviews page never shows the JD, because `suggest_versions` truncates it to 1500 chars (`reviews.py`).

### D6 (P1). No auth-expiry handling
- `lib/api.ts` never special-cases 401 (`parse` lines ~8-22). Only `App.tsx:23` checks `/api/auth/me`, once on load.
- After the session TTL, every page shows "Loading…" or a raw toast.
- Pages without a `.catch` leave an infinite "Loading…" on any error: `ReviewDetailPage.tsx:158-166`, `GraphPage.tsx:28`, `ProfilePage.tsx:18-20`, `JobsPage.tsx`, `JobPage.tsx:45-52`. `ReviewsPage` has `finally` but no catch, so an error shows "No reviews imported yet."
- The error toast prints `String(err)`, so users see "ApiError: …".

### D7 (P2). The export is browser print only; `downloadFinalize` is job-only
- Reviews export is `window.print()` (`ReviewDetailPage.tsx:376`) with a print stylesheet at `index.css:138-145`.
- The CSS targets `#resume-doc`, and `ResumeDoc.tsx:95` sets that id, so the print wiring is connected.
- The preview sits inside a `max-h … overflow-auto` container. Print hides everything but `#resume-doc`, but the overflow clipping may still affect pagination.
- Review decisions never reach `/api/jobs/{id}/finalize`, which builds the `.docx` from saved job units (`main.py:300-314`). The Reviews flow therefore cannot produce a `.docx`.
- `buildPreview` calls `text.replace(item.find, clean(...))` with a string replacement (`:74`). With a string pattern, JS expands `$&`, `` $` ``, `$'` and `$$` in the replacement (so `$$` becomes `$`). `$1` is not expanded when the pattern has no capture groups. A currency line such as `$$5M` would therefore lose a `$`. Use a function replacer. `item.find` is also replaced only at its first occurrence, with no position anchor.

### D8 (P2). Alternatives and decisions are index-based
- Choices and `custom` are keyed by item index, and `alts` selection is `String(ai)` against the unfiltered `alts` index (`:286`). If the review file is regenerated or reordered, saved decisions attach to the wrong lines.
- Saving is a full overwrite (`reviews.py` `doc["decisions"] = decisions`) with no version or timestamp. Two tabs overwrite each other. There are no unsaved-change warnings, and navigating away discards edits.

## Missing product connections
- **No way to create reviews.** The backend only lists, gets, saves decisions and suggests (`main.py:178-211`). There is no import endpoint, no UI upload, and no CLI command. `cli.py` is 33 lines. Files must be dropped into `data/reviews/<user_id>/`. The empty state says "No reviews imported yet." with no instructions.
- **Reviews are disconnected from Jobs/Profile/Tailor.** The review doc embeds its own job and base resume snapshot. `job.id` is the file's own id (`reviews.py` `list_reviews`), not `jobs.id`. Nothing links `#job/N` to a review, and nothing applies accepted lines to the profile or to job units.
- **JobPage omits backend features:**
  - `/api/jobs/{id}/interview` (`main.py:332-337`) has no React UI; the legacy `web/app.js:301` has it. Company research is in React, but only on `UpskillPage.tsx:31,46-60`, not on the job page (legacy `app.js:401`).
  - `/api/jobs/{id}/unit` (`main.py:284-297`) is used by legacy undo (`app.js:328`). React offers no per-unit manual edit, no undo for refine edits, and no display of `edits` (`previous_text`).
  - Refine `history` is client-only and lost on reload.
- **Coverage/fit is a snapshot.** `covered()` (`JobPage.tsx:10-12`) and the fit badge come from `job.answers` and `job.fit`, which are profile-based and loaded once (`:45-49`). Rephrasing units should not change them, so reloading after Tailor is not a fix. The risk is staleness when the profile or evidence changes after the job was scored; I found no re-score action in the UI.
- **Tailor overwrites silently.** `main.py:247-248` saves new units over refined ones with no confirmation.
- **Refine can apply silently.** `main.py:264-272` applies every edit and saves, with no preview or accept step. The UI shows only the reply.
- **ProfilePage is import-only.** There is no edit, although `POST /api/profile` accepts a full `Profile`. Import replaces the saved profile with no confirmation (`main.py:362-369`).
- **GraphPage is read-only.** There is no click-through to jobs or to Upskill. Skill `jobs` are shown as a string join.
- **Settings.** I did not deep-review this page. The backend supports `model`, `backend` and `api_key` (`main.py:150-165`).

## Stale or unsupported claims
- `README.md:5-9` says "177 tests". `PLAN.md:64` says "173 tests total". I did not run tests, so this is unverified, but the two counts are inconsistent.
- The README never mentions the React frontend, Node, the `web_dist` build, or Reviews. "Quick start" says the app is at `/health` (`:26`, `:33`). Its Commands table ends with "(more arrive as stages land)" (`:41`), and the Layout (`:56-61`) omits `frontend/`.
- `README.md:15` promises "finalize to a PDF". The code builds a `.docx` (`main.py:300-314`). The only PDF path is browser print from the review page.
- `frontend/README.md` is the stock Vite template and says nothing about this app.
- `PLAN.md:79` FR-08 lists "Web UI (Jobs, Review, Graph, Profile)" as in `web/`. The React app is not described in the plan.
- `tests/test_ui_wiring.py` and `tests/test_ui_auth.py` only grep the legacy `web/app.js` and `index.html` for strings. They give false confidence about the React UI, which is what ships when `web_dist` exists.
- Reviews tests (`tests/test_reviews.py`) cover list, get, traversal, save and the suggest route with a mocked LLM. They do not cover the 401 case, a bad `index`, the `decisions` shape, or large or malformed JSON.
- `frontend/package.json` has no `test` script, and its dependencies are on very new major versions. TypeScript is `~7.0.2` and Vite `^8`. I did not check that these resolve.
- `cn` is the npm package `cn`, re-exported in `lib/utils.ts:1` and used by UI components. It is unusual compared with the usual `clsx`/`tailwind-merge` helper, but it is not unused.
- `docker compose` has no volume for `data/`. `compose.yaml` mounts none, so users, reviews and the Fernet key are lost on `down -v` or container replacement. `.dockerignore` excludes `data/`.

## Strengths
- Backend `reviews.py` has a traversal guard (`_SAFE_ID` regex plus a resolved-path check) and per-user directories.
- Every API route is per-user and behind `Depends(current_user)`. The LLM context is set and cleared per request (`main.py:78-92`). Non-admins are forced off the subscription backend.
- Clear route-to-page mapping and a minimal API client. `downloadFinalize` handles blob download.
- Review UI design is sound:
  - It keeps the current line, the recommended line and alternatives side by side.
  - It supports a custom edit.
  - It shows a live preview, and `{n}` placeholders are handled.
- AI suggestions use a strict fact-guard prompt and a bounded output, and a missing model returns a friendly 400 (`main.py:209-210`).
- The refine route validates preconditions and returns the full units after applying edits. The job unit route re-runs the fact-guard on manual text.
- Health checks exist in both the Dockerfile and compose, with a non-root user, a pinned uv version, and a cache-friendly dependency layer.

## Prioritized recommendations
1. **Docker build:** add a Node build stage for `frontend/` and copy `web_dist` into the image. Add a build or CI check that fails if `web_dist/index.html` is missing. Mount `data/` as a volume.
2. **Persist AI versions:** include them in saved decisions, or convert them to `custom` on selection. Validate that saved indices still resolve. Add an `updated_at` or version check to prevent overwrite.
3. **Review ↔ Job linkage and export:**
   - Add a review import (upload or POST) and a CLI command.
   - Link reviews to jobs.
   - Add `.docx` export of the previewed text.
   - Warn about unfilled `{n}` placeholders.
   - Fix the replace `$` pattern issue (use a function replacer).
4. **Scoring honesty:** label the score "estimate from pre-scored options", or add a re-score endpoint for custom or AI lines. Run the fact-guard on AI versions and show unverified flags.
5. **Resilience:** central 401 handling in `api.ts` that returns the user to login, plus catch and error and retry states on every page's load.
6. **JobPage:** Add refine preview and undo via `/unit`, plus interview prep (and company research on the job page). Add a re-score action when the profile changes. Confirm before Tailor or Import overwrites.
7. **Docs and tests:** update README, PLAN and `frontend/README` (React build, `npm run dev` proxy, Reviews data location, test count). Replace the legacy-only wiring tests with real frontend tests (Vitest or Playwright) for review choices, save, reload and AI merge. Add a Docker build smoke test.

## References
- `Dockerfile`, `compose.yaml`, `.dockerignore`, `.gitignore`
- `frontend/vite.config.ts`, `frontend/package.json`, `frontend/README.md`
- `frontend/src/App.tsx`, `lib/api.ts`, `hooks/useHashRoute.ts`, `index.css`
- `frontend/src/pages/ReviewDetailPage.tsx`, `ReviewsPage.tsx`, `JobPage.tsx`, `JobsPage.tsx`, `ProfilePage.tsx`, `GraphPage.tsx`
- `frontend/src/components/ResumeDoc.tsx`
- `src/forge_resume/main.py`, `reviews.py`, `cli.py`, `web/app.js`
- `tests/test_reviews.py`, `tests/test_ui_wiring.py`, `tests/test_ui_auth.py`
- `README.md`, `PLAN.md`

## Probe verification (`verify_findings.py`, `verification-results.json`)
I read both files independently and did not re-run them.
- **Scope:** `verify_findings.py:1-2` says the probes are offline, stdlib-only, use stubs, and are not a replacement for pytest. The results file lists the same limits: no pytest, frontend build, browser, live LLM, container or production checks. Nothing here shows that the whole app was tested, and the React UI was not exercised at all.
- **Stubs:** `Profile`/`Basics`, `pydantic`, `llm`, `config` and `tailor` are replaced with stubs (`:19-21`, `:36-42`, `:55`). The profile, settings and scoring probes `exec` AST-selected functions with stub namespaces. Every result therefore shows behavior of selected functions on synthetic input, not of the running app.
- **Reviews AI output (`review_unverified_model_output_returned`):** the LLM is a lambda returning a fixed string (`:38`). This proves only that `suggest_versions` passes model text through unfiltered. It does not show what a real model returns.
- **Dates probe:** the input units (`:57`) contain no dates, so a missing date in the DOCX is not meaningful on its own. The source supports it independently: `tailor.py:115-117` labels experience as `"{role}, {company}"`, `finalize.py:91-92` writes only `u.label` bold plus bullets, and `profile.py:25-26` holds `start_date`/`end_date` that neither file reads. So the generated `.docx` drops employment dates by construction. No page layout was checked. The limitations text says "confirmed by input shape/source", which is accurate only with those source lines.
- **Format guard:** the 15,000-word case passes with no warning. `format_report` checks headings and font only (`finalize.py:126-132`). This shows no length check, not a visible defect.
- **Other probes** (guard false negatives, legacy profile migration, covered-without-evidence scoring) are outside the UI scope of this report and I did not validate their conclusions.
- **Node repro:** `node` is available (`C:/Users/narunz/.aki/bin/node.cmd`). I did not run an offline repro of the custom/AI reload, so D2 is a static finding backed by the exact lines above.
