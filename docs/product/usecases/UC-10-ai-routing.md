# UC-10 Choose which AI does which job (AI routing)

PRD refs: BUILD-SPEC-2026-12-01 section 5 (Track R), D17, D22. Builds on UC-05 (consent and budget) and UC-09 S1.5
(atomic reservation). Oracle: `tests/test_ai_routing.py`.

## Goal
The owner picks, per usage, which connection and model answers, how long a reply may be and how much it may
spend per day. A usage with no working route is blocked with a clear code; it never falls back to another model
or another provider on its own.

## Context
- **Grant** (`model_grant`, UC-05): purposes, data classes, daily caps; from R1 also `routes`.
- **Purpose**: one kind of model call, a key of `workspace_ai.PURPOSES` (for example `tailor`).
- **Area**: a named group of purposes configured together (`resume`, `job_search`, `interview`, `import`,
  `teaching`, `practice`, `ask`). Every purpose belongs to exactly one area.
- **Route**: for a purpose, the model and reply size, resolved per field: purpose, then area, then default,
  then the owner's legacy settings.
- **Connection** (R2): one place a call can go (provider, write-only key, model list).
- **Call log** (`model_call`): one record per call with `area`, `purpose`, `model` (R2 adds `connection_id`,
  `provider`); never prompt or reply text.

## Rules for every step
1. Fail closed: a missing, disabled or over-budget route blocks the call. No automatic fallback.
2. Consent is checked twice: the grant allows the purpose and its data classes; the connection allows them.
3. Grant and area budgets are checked and reserved in the same transaction as the `model_call` record.
4. A key is write-only; nothing returns it.
5. The `claude` CLI is for an administrator only.
6. Compensation and preferences are never sent, whatever the route.

## Rules

### R1 A model and a reply size per usage
- `workspace_ai.AREAS` groups every purpose into exactly one area (`test_every_purpose_has_exactly_one_area`
  fails when a later step adds a purpose without an area).
- The grant stores optional `routes` (default, per area, per purpose). `resolve_route` picks each field on its
  own: purpose, area, default, then the owner's model setting and `llm.MAX_TOKENS` (4096).
- `llm.call_json` resolves the route once; the estimate, the `model_call` record (`area`, `model`, `max_tokens`)
  and the SDK request all use it. The `claude` CLI has no reply-limit flag; its reservation still uses the
  route's size.
- A reply that stops at the limit is settled as spent and raises `ReplyTruncated`, shown as 502
  `model_reply_truncated` with how to fix it.
- Settings → AI use has "Which model does what": model and reply size per area, a per-task override, what is
  in effect and where it came from, and calls used today per area.
- Tests: `tests/test_ai_routing.py` (R1).

### R2 Named connections, keys and a budget per usage
- The existing backend and key are the built-in connection `default`, built on read and never stored. Extra
  connections are `model_connection` records; their keys are encrypted in `forge.db` table
  `connection_secrets` under the same Fernet key, and key custody counts them.
- A route may name a connection; area routes may carry daily caps. The gateway resolves the target per call:
  missing, off, deleted, model not offered, or a CLI connection for a non-administrator → `blocked_route_not_configured`;
  a connection that does not allow the data → `blocked_data_class_not_permitted`; a named connection never uses
  the default key. Area caps are checked and reserved in the same transaction as the grant caps
  (`blocked_route_budget`).
- `workspace_ai.bind(owner, role)` sets the gateway context for a request (and, in R4, for the worker).
- A reservation with 5,000 stored calls took 53 ms in the test run, so no store change was made.
- Settings → AI use shows Connections (add, edit, replace key, test, delete) and a Connection column and
  daily budget per area in the routing table, with a warning list of usages that cannot run.
- Tests: `tests/test_ai_routing.py` (R2), including the test-gap additions.

### R4 AI work in the background queue
- A handler registered with `uses_model=True` and a `purpose` may run when the owner's AI is on and the grant
  allows that purpose and its data classes (`workspace_ops._model_block`); without a purpose it stays refused.
  The check runs at enqueue (409 with the code) and again at execute (the grant may have changed).
- The worker binds the task's own owner (`workspace_ai.bind`) around the handler and clears it after; a
  gateway block (`blocked_budget` and others) fails the task with its code and is not retried. A model task
  whose lease was lost still goes to `awaiting_input` (`paid_call_outcome_unknown`), never retried blindly.
- `workspace_handlers.register_all()` is the one place real handlers are registered; the web process and the
  worker both call it. R4 registers none (S2.3 and S2.4 do).
- Operations report `model_jobs` from the owner's AI state; the task launcher offers a model task when the
  server says it may run, and otherwise shows the reason.
- Tests: `tests/test_workspace_ops.py` (R4 block).

### R3 Providers other than Anthropic
Not built: needs owner decision O6.
