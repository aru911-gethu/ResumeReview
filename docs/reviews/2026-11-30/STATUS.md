# Status after syncing from the other machine (2026-11-30)

Source: `Downloads/ResumeReview-2026-11-30` (git clone, branch `feature/career-learning-workspace`).
PRD v0.2 content lives in `IMPLEMENTATION.md` (plan), `WORKSPACE-API.md` (API spec),
`DEPLOY-WORKSPACE.md` (ops), `PLAN.md` / `BUILD-CHECKPOINT-2026-11-30.md` (status).

## What was copied
- Branch `feature/career-learning-workspace` fetched with history: `db5a097` (docs), `09347aa` (WIP workspace + PDF renderer).
- Uncommitted work laid on top: `.dockerignore`, `DEPLOY.md`, `Dockerfile`, `compose.yaml`, `DEPLOY-WORKSPACE.md`,
  `renderer/.dockerignore`, `renderer/Dockerfile`, `tests/test_deferred_workspace_compose.py`.
- `data/workspace.db` (gitignored runtime data).
- Review docs into this folder. Content verified identical to the bundle (differences were line endings only).
- Previous branch `feature/model-selection` is untouched.

## Done (verified on this machine)
- Python suite: **549 passed, 5 skipped** (offline, 80s).
- Workspace backend: owner-scoped record/revision store, If-Match concurrency, career evidence, opportunities,
  resume studio + history, learning studio + notes, practice, offline discovery, ops/task worker, PDF render checks.
- Security hardening: public signup off, local owner bootstrap, host/origin checks, login rate limits,
  bounded credentials, body-size limit, key custody, egress to models default-off.
- Sandboxed loopback PDF renderer (`renderer/`), synthetic A4 PDF matched preview hash.
- React workspace pages: Today, Opportunities, Resume Studio, Career Evidence, Learning Studio, Practice, Settings/Ops, Discovery.

## Verified on this machine (later the same day)
- React build: fixed 8 TypeScript type errors (`capabilities.ts`, `LearningStudioPage.tsx`, `PracticePage.tsx`;
  type-only, no behaviour change). `npm run build` passes; lint has warnings only. First successful build anywhere.
- HTTP smoke test on a throwaway instance (synthetic owner, temp data dir, port 8001): **37/37 passed**.
  Covers login, signup disabled, cross-origin rejected, 428/412 version checks, evidence approve, opportunity
  confirm + matches, resume create/patch, candidate blocked without renderer, application blocked without release,
  learning session/concept/note/export guard, practice item + attempt, discovery source/import/intent/ranking,
  ops status, legacy jobs/reviews. Root serves the React workspace bundle, not the legacy UI.
- `WORKSPACE-API.md` is behind the code: candidate POST needs `If-Match`; `gap_type` values are
  `none|missing-evidence|wording|conceptual-knowledge|real-experience|constraint|unknown`; practice source-fact
  items need `quotes`; `run_key` must be 8-128 chars; new discovery sources start disabled.

## Needs to be done
1. Browser walkthrough of the integrated workflows, keyboard/PDF inspection.
3. Docker: build and run the stack (React stage, renderer, data volume) — never executed.
4. Backup/restore on a fresh instance — not tested.
5. Commit the uncommitted Docker/deploy files above (and decide whether `09347aa` WIP gets squashed).
6. REVIEW.md open items: one versioned resume model linking Jobs → Reviews → export; honest score labels;
   claim-level approval before export.
7. Push to GitHub only when ready (remote `main` is still `7786959`).
