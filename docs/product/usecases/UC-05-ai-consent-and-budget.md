# UC-05 AI consent, data classes and daily budget (model gateway)

PRD refs: OP-06, OP-07, OP-09, D04; TECHNICAL-DESIGN §11.1, §11.2, §12. Acceptance: DELIVERY-PLAN A26.1–A26.3,
A30.1–A30.3 (single-request scope). Oracle: `tests/test_ai_consent.py`.

## Goal
AI stays off until the owner grants it. A grant names which **purposes** may run and which **data classes** may
leave the machine, with daily caps. `llm.call_json` checks everything **at send time**, reserves budget before the
call, records each call **without prompt or response text**, and blocks with a specific code. Old features work
again once granted; without a grant they return a clear 403 instead of a 500.

## Context
`llm.set_context(backend, api_key, model=None, owner=None)`: owner is the user id; `main.current_user` passes
`owner=user.id`. `clear_context()` unchanged. Existing callers without `owner` keep working.

## Codes: `class EgressBlocked(RuntimeError)` with attribute `code`
`blocked_egress_not_configured`, `blocked_egress_revoked`, `blocked_data_class_not_permitted`, `blocked_budget`.
`str(error)` equals the code.

## `call_json(system, user, schema_model, *, purpose=None)`, in order, before any SDK or CLI call
1. `if not _egress_permitted()`: raise `blocked_egress_revoked` when the owner's grant exists and is revoked,
   else `blocked_egress_not_configured`. `_egress_permitted()` (no arguments, patchable by tests) is True only
   when the context has an owner whose grant is enabled.
2. When the context has **no owner** (tests that patch `_egress_permitted`), skip steps 3–5 (no reservation).
3. `purpose` must be in the grant's `purposes`, and all of `PURPOSES[purpose]` must be in the grant's
   `data_classes`; else `blocked_data_class_not_permitted`. `purpose=None` is never permitted with an owner.
4. Provider configured: `api` needs the **owner's own key** (no fallback to `settings.anthropic_api_key` when an
   owner is in context); `subscription` needs `shutil.which("claude")`. Else `blocked_egress_not_configured`.
5. Budget for the owner and the current UTC date: `estimate = ceil((len(system) + len(user)) / 4) + MAX_TOKENS`.
   If `requests_today + 1 > daily_request_cap` or `tokens_today + estimate > daily_token_cap` → `blocked_budget`.
   Otherwise create a `model_call` record (status `dispatched`, `reserved_tokens = estimate`) before sending.
6. After the call: success → status `succeeded`, `tokens_in`/`tokens_out` from `resp.usage` when present, else
   `usage_estimated: True`. An exception after dispatch → status `uncertain` (the reservation still counts), then
   re-raise. A record's counted tokens = `tokens_in + tokens_out` when known, else `reserved_tokens`.

`model_call` data: `{"purpose", "data_classes", "backend", "model", "status", "reserved_tokens", "tokens_in",
"tokens_out", "usage_estimated", "day", "at"}`. Never prompt, response or key text.

## Catalogue (module `src/forge_resume/workspace_ai.py`)
`DATA_CLASSES = ("career_private", "career_public_wording", "jd_public", "course_private", "answers")`
`PURPOSES` (purpose → required classes): `requirements`→{jd_public}; `fit`, `tailor`, `refine`, `suggest`,
`interview` → {jd_public, career_private}; `profile_import`, `work_import` → {career_private}; `research`→{jd_public}.
Call sites pass their purpose: `ingest.extract_requirements`→requirements, `scoring.score_fit`→fit,
`tailor.tailor`→tailor, `refine.refine`→refine, `reviews.suggest_versions`→suggest,
`extract.extract_profile`→profile_import, `workextract.extract_work`→work_import,
`research.company_research`→research, `interview.interview_prep`→interview.

## Grant record (kind `model_grant`, one per owner) and API (router in `workspace_ai.py`, registered in `main.py`)
Data: `{"enabled", "purposes", "data_classes", "daily_request_cap", "daily_token_cap", "granted_at",
"revoked_at", "actor"}`.
- `GET /api/workspace/ai` → `{"grant": record or None, "purposes": {name: [classes]}, "data_classes": [...],
  "usage_today": {"requests", "tokens"}, "provider": {"backend", "configured"}}`.
- `PUT /api/workspace/ai` body `{"enabled": bool, "purposes": [...], "data_classes": [...],
  "daily_request_cap": 1..1000, "daily_token_cap": 1000..2_000_000}` (unknown fields, purposes or classes → 422).
  Creates the grant when none exists (no If-Match needed); otherwise `If-Match` is required (428 missing, 412 stale).
  Enabling sets `granted_at` and clears `revoked_at`.
- `POST /api/workspace/ai/revoke` with `If-Match` → `enabled: False`, `revoked_at` set. Takes effect on the next
  send.
- PUT and revoke return the grant record (`{id, kind, revision, data, ...}` as `workspace_store` returns it).
- Outside a model call (GET, summary), `provider.configured` is computed from `usersettings`: backend
  `usersettings.get_backend(owner)`; `api` → `bool(usersettings.get_api_key(owner))`; `subscription` →
  `shutil.which("claude") is not None`. Call these through the module (`usersettings.get_api_key(...)`) so tests
  can patch them. `usage_today` sums today's `model_call` records as defined in step 6.

## Errors over HTTP
`main.py` handles `EgressBlocked` anywhere as **403** `{"detail": code, "message": <plain sentence>}`.
`/api/reviews/{id}/suggest` keeps returning 400 for other `RuntimeError`s.
`GET /api/workspace/summary` adds `"ai": "enabled" | <block code>` for the owner.

## Out of scope
Background worker model tasks stay closed (existing `workspace_ops` behaviour and tests are unchanged).
Settings UI (built separately). No existing test may be edited.
