# UC-14 Agentic résumé review: the job agent (phase 1)

Requested by the owner on 2026-12-05 (fewer touchpoints, components handing work to each other). Not part of
the 2026-12-01 build kit. Oracle: `tests/test_workspace_agent.py`.

## Goal
One press on a role does every machine step and stops only where the owner's judgement is needed. About 13
owner steps per job become 4 checkpoints.

## What the agent does (in this order, driven by the job page's own `next_step`)
| Step | Machine work | With AI off |
|---|---|---|
| Requirements | Pulls requirements out of the JD (purpose `requirements`) into `proposed_requirements` | Skipped; checkpoint asks the owner to add them |
| Fit | Suggests a fit per requirement (`fit`, model producer) | Keyword overlap (offline producer) |
| Draft | Starts a draft from the master résumé named at prepare time, else the newest master | Same |
| Tailor | Fit-aware tailoring (`tailor`, S1.4) | Skipped |
| Line check | Every AI line is checked: a number not in the original line or a cited fact, a cited fact that is no longer usable, or no cited fact marks it (`critic` on the alternative). Nothing is removed or selected. | Nothing to check |
| PDF | Renders a candidate once the owner has reviewed the lines | Same |

## Owner checkpoints (the agent stops and says what is waiting)
1. `confirm_jd` / `paste_requirements`: confirm what the JD asks for.
2. `confirm_fit`: accept the suggested fit in one click (POST `/opportunities/{id}/fit/accept`, If-Match) or correct it. Accepting saves supporting suggestions with their facts and everything else as `unknown`, never as a claim.
3. `review_lines`: pick the wording; "I reviewed the lines: continue" sends `lines_reviewed: true`.
4. `approve_pdf`, then `record_application`: release and application stay the owner's.

## Rules
- The agent never confirms requirements, saves a fit, selects a line, releases a PDF, records an application,
  changes a stage or approves a fact.
- Every press is logged as an `agent_run` record: steps (name, outcome, detail, `model_call_id`), the checkpoint,
  whether AI was on. A repeat press at the same checkpoint with nothing changed returns the last run (no new work,
  no model call). `POST /agent-runs/{id}/stop` stops a run.
- All AI goes through the existing gateway: consent, routing, budgets, fact exclusions, no pay in prompts.

## Routes
POST `/opportunities/{id}/agent` `{lines_reviewed?, master_id?}` → 201 new run / 200 repeat (`created`);
GET `/opportunities/{id}/agent` (latest run); POST `/opportunities/{id}/fit/accept`; POST `/agent-runs/{id}/stop`.

## Screens
Job page Overview: "Let the agent prepare this job", the waiting checkpoint with its one-click action, Stop, and
"What the agent did". Review cards show "agent check passed" or the reasons.

## Not built yet (phases 2+)
Reacting to changes (event consumer), running the agent in the background worker, an AI reviewer on top of the
deterministic line check, standing rules for the inbox, one approval screen, the Ask box as a command surface,
and an MCP server.
