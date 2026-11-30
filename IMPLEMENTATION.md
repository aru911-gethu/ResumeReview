# Integrated workspace implementation

Authorization: user asked to build the integrated product according to PRD v0.2 on 2026-11-30. This supersedes documentation-only scope, not open product/security decisions. GitHub login/push remain paused. Local changes only; external-model processing stays disabled.

## Delivery sequence
- [x] Read applicable repository guidance and identify FastAPI/React entrypoints.
- [ ] 1. Foundation: owner-scoped transactional SQLite records, immutable revisions/events, conflict preconditions, default-off egress, safe local deployment.
- [ ] 2. Career and resume: staged evidence and permissions, explicit fact approval, confirmed JD/lens, evidence links, exact text decisions, candidate/release identity, application history.
- [ ] 3. Learning and practice: immutable supplied sources/spans, honest unresolved references, concept exposure distinct from assessment, reviewable practice and bridge proposals.
- [ ] 4. Integrated React navigation: Today, Opportunities, Resume Studio, Career Evidence, Learning Studio, Practice, Settings; usable manual paths with no external model.
- [ ] 5. Operations: durable task worker, isolated PDF rendering, backup/restore, deterministic frontend Docker build and bounded intake.
- [ ] 6. Verification: regression/unit/API security-negative tests, frontend build/lint, actual browser workflows, independent review; container/render/held-out evaluation reported separately.

## Engineering contract
New APIs live under `/api/workspace`. New domain storage is separate from legacy tables; no guessed migration ownership, no legacy file overwritten. Legacy model paths must also obey egress default-off. FDE is display-only/provisional, not selectable. No uploaded code execution, auto-application or learning-to-work conversion.

All returned records: `{id, kind, revision, created_at, updated_at, data}`. Mutations of an existing record require `If-Match: "<revision>"` (missing 428; stale 412). Source references use immutable record ID, SHA-256 and 1-based inclusive line ranges. Revisions and identifier-only events commit atomically. Owner checks return 404 for another owner's IDs.

Store module `workspace_store.py`: `create(owner, kind, data)`, `get(owner, kind, id)`, `list_records(owner, kind)`, `mutate(owner, kind, id, expected, transform)`; transform takes a copied data dict and returns replacement dict; `update` convenience; `require_version` parses If-Match. `DomainError(status, detail)` for safe API errors. Factory domain routers `build_router(current_user)` let main register before static mount.

Backend modules: `workspace_career.py` owns evidence/opportunities/resumes/applications; `workspace_learning.py` owns sessions/concepts/practice/bridge. `workspace_render.py` owns candidate rendering validation; no domain module trusts arbitrary user-uploaded PDFs as validated candidates. `workspace_ops.py` owns tasks/operations.

See `WORKSPACE-API.md` for shared endpoint shapes. This plan tracks implementation, not PRD acceptance or production readiness. No unchecked release gate is waived by a passing unit test.

## Active offline continuation: learning annotations and source navigation
Plan (2026-11-30):
1. Extend owner-authored session notes with explicit note/bookmark/glossary/question/correction/pinned-summary types and optional mechanically checked immutable source spans. Preserve old plain-note records and keep annotations separate from generated/source claims.
2. Preserve annotation text/history across source versions; mark source-bound notes stale/invalidated on version change or revocation, withhold revoked quotes, and exclude private or invalidated content from study-pack export. Add current-version preconditions when the UI writes against a fetched session.
3. Add typed-note controls to the existing Learning Studio layout, retaining failed drafts and private defaults. Keep generated lessons/external processing off.
4. Repair the shared drawer focus lifecycle and Practice cited-source reload status without displaying stale text during permission refresh.
5. Run focused offline API/privacy/ownership/concurrency tests, executable frontend fixtures and syntax checks; obtain independent review. Full frontend typecheck/build/browser and release acceptance remain blocked/unexecuted pending dependency-download approval.
