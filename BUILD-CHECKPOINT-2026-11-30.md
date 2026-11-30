# Local build checkpoint: 2026-11-30

## Status
The integrated PRD implementation remains in progress. The local synthetic PDF workflow passed; the React production build, integrated browser walkthrough and deployment are unverified. The earlier **421 passed, 1 skipped** full Python run is a historical snapshot.

## Added in this continuation
- Practice opens the exact immutable cited source, not the session current text. Owner/session membership and current revocation are checked transactionally; stored source hash is recomputed. The viewer compares citation ID, role, version and hash and mounts a fresh fetch each time the drawer opens.
- Study-pack previews clear on local writes/revocation and tab/window return; late exports are ignored. Refresh errors block export without discarding draft forms. Persistent status and focused-preview restoration received independent static review.
- Local login reservations persist in SQLite: 10 attempts per direct peer and 30 instance-wide per 60-second fixed window. All accepted attempts count. Reservation is atomic and precedes password work. Storage failure fails closed; 429 carries Retry-After. Missing users incur the current KDF cost.
- Credentials are length-bounded, and invalid credential errors do not echo input. Host/origin and redaction checks use route-relative paths, including a mounted prefix. The CLI server does not trust forwarded peer headers.
- Repository plan, module index, API contract and deployment cautions are updated.

## Follow-up after the full regression snapshot
- Learning Studio has private-default typed annotations with revision-checked writes. Attached citations preserve their source ID, hash, version and selected lines. Changed or revoked citations are invalidated and omitted from study-pack export; revoked quotes are withheld.
- Concept creation from the browser now submits the selected source identity. Reimporting identical text at a new version cannot silently rebind an older selection. The server also rechecks source integrity before creating the concept.
- Career Evidence has local text and status filtering over already-loaded records. It does not persist search queries or infer skill aliases.
- Focused checks, not a new full-suite result: learning regression 60 passed, note concurrency plus source-level UI contracts 12 passed, and concept identity plus UI contracts 11 passed. These do not establish frontend build or browser behavior.

## Local PDF and frontend checkpoint
- Sandboxed installed Chrome 158.0.8127.37 with Playwright 1.62.0 and locally available DejaVu fonts produced a one-page A4 PDF from synthetic text over IPv4 loopback. The preview's SHA-256 matched the approved download and another owner could not access the preview. The tests do not establish visual clipping or an authorised real-resume walkthrough.
- React separates candidate inspection from approval and offers an unapproved reader copy if the browser cannot display a sandboxed inline PDF. Font licence is reported as information, not verified. The renderer layout report measures the print template separately from the PDF-byte checks. Font files and the native browser have not been pinned as a distributable package.
- No Docker work, GitHub authentication or push was part of this checkpoint.

## Verification actually performed
- Latest focused native-PDF, career, render, resume-history and source-level UI contract run: **99 passed in 109.29s**. It used fictional data and the running sandboxed loopback renderer; it is not a full-suite, React production-build or visual-browser acceptance result.
- Historical full Python suite: 421 passed, 1 skipped, foreground exit success.
- Final root-path/auth/body-limit subset: 29 passed; independently rerun.
- Historical-source Learning/UI subset: 35 passed. UI contracts are source-text assertions, not browser behavior.
- Mounted exact-source auth/host/revocation case: 1 passed after restart.
- Line-range fixture: 12 executable cases passed. Learning and Practice TSX parsed with Bun; syntax parsing is not TypeScript checking or a frontend production build.
- Independent static reviews found no blocker after corrections. They did not establish browser, assistive-tech or deployment behavior.
- git diff --check passed for tracked changes (line-ending warnings only).

## Frontend blocker
A cache-only Bun install with --offline --ignore-scripts --no-save --frozen-lockfile --no-env-file failed because the required packages were not cached. It left a partial ignored node_modules directory. No bun.lock was created; package.json and package-lock.json are unchanged.

The subsequent network dependency-install command **did not execute** because its approval prompt expired. It must not be retried without approval:

```
bun install --cwd repo-reviews/ResumeReview-2026-11-30/source/frontend --ignore-scripts --no-save --frozen-lockfile --no-env-file
```

This would download locked public packages into the local frontend only, without lifecycle scripts or a system/global install. Then run the actual TypeScript check and Vite build, resolve real errors, and verify the integrated local browser workflows. The fallback legacy shell cannot verify the React workspace.

## Boundaries and remaining work
GitHub authentication/push, external-model processing, source network connectors and deployment remain off/paused. FDE remains provisional and nonselectable. No uploaded code was executed.

The login limiter is for local guessing protection, not DoS protection. A proxy/Docker gateway may make all clients share the same peer budget; anyone who reaches the port can exhaust shared budgets. Fixed-window boundary bursts and wall-clock changes remain residuals. Keep loopback binding; this does not approve remote access.

A source revoke made while a view stays actively focused is detected only on refresh, not pushed live. Browser focus/scroll and screen-reader behavior are unverified. Docker/network/key-readability, integrated React browser verification, fresh-instance restore and complete PRD acceptance remain open. Open minor review findings: cited-source reload swaps the source viewer for Loading and can reset drawer scroll/focus; a disabled trigger can lose return focus; get_route_path uses a private Starlette helper and needs upgrade regression coverage. These remain unverified in a real browser. See IMPLEMENTATION.md and PLAN.md; all broad completion boxes remain open.
