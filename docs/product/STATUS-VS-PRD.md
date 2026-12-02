# Status against PRD v0.2 (checked 2026-11-30)

Sources: `PRD.md`, `TECHNICAL-DESIGN.md`, `DELIVERY-PLAN.md` in this folder. Status comes from reading the code
and from runs on this machine: 549 Python tests passed, the React build passed, and the HTTP smoke test passed
37/37 on a throwaway instance. **No PRD acceptance case (A01–A38) has been run as specified.**

Legend: **Done** = built and exercised · **Partial** = built in part or manual only · **Missing** = not built.

## Update 2026-12-01 (UC-01 to UC-07)
Full suite **609 passed, 5 skipped**; React build and lint clean. Use-case specs and oracles: `usecases/`.
| Item | PRD | State |
|---|---|---|
| Your data in the workspace: 3 reviews, forge profile, proofcv cards/bullets/tracker/4 masters | §13.2, OP-10 | **Done** (UC-01, 02, 04): 120 staged facts, 9 unconfirmed roles, 3 drafts, 4 masters |
| Today lists pending work and AI state | S01 | **Done** (UC-03, 05) |
| AI consent: owner grant, purposes, data classes, daily caps, send-time check, call log without text, 403 codes | OP-06, OP-07, OP-09, D04 | **Done** (UC-05) + Settings → AI use panel; off until you switch it on |
| PDF in your original format; candidate = released bytes | RS-08, RS-09, RS-10, RS-11, A08.3, A09 | **Done** (UC-06): real 2-page PDF of your master passes all checks; full release path verified end to end on a test instance with the local renderer |
| India discovery: freehire, Adzuna, Greenhouse, Lever, Ashby; job-alert email import; safe fetcher | OD-01, OD-03, OD-10, OD-11, JD-02 rules | **Done** (UC-07): live-verified freehire 50 (47 India), Razorpay 22, Paytm 198 (174 India), Sarvam 37; Adzuna needs your key |
| Still missing | | AI features as reviewed proposals in the new screens (requirement extraction, tailoring, interview); JD URL intake (JD-02 route); CSRF token (OP-02); Docker run; restore drill (A02); accessibility audit (A37); work-graph gap questions; Citi partial-line suggestions; Legacy area removal |

## Update 2026-12-01 evening (UC-08, P0 Resume Studio)
Full suite **619 passed, 5 skipped**. Spec and evidence: `usecases/UC-08-resume-studio-review.md`.
| Item | State |
|---|---|
| Vercel-style line review beside the live page (PDF template) | **Done**: `#/resumes/<id>`; old compare view at `#/resumes/<id>/compare` |
| AI suggestions you pick from: tailor whole draft, ask for another version, job-question fine-tune (RS-02) | **Done**; AI is on (subscription, résumé purposes only) |
| Job link intake (JD-02) and AI requirement extraction (JD-03) | **Done**: LinkedIn guest view and public https pages; Firecrawl optional |
| Draft from a master, split into line cards | **Done** |
| Release rule | **Changed (D-12)**: picking approves; numbers must be grounded in the line or a cited fact |
| Next | Career Evidence as an AI interview plus a read-only graph (the AI walks through the 120 facts); scraper adapters (Apify, Firecrawl) plus a daily `forge discover-run` via Task Scheduler; Learning and Practice fed from the graphs |

## Update 2026-12-02 (UC-12 shortlist to mock interview)
Spec: `usecases/UC-12-shortlist-to-interview.md`. Its end-to-end test passes with AI off and with the model mocked;
the full suite was not run in this step, and the mock interview screen was not built or linted (no Node here).
| Item | PRD | State |
|---|---|---|
| `shortlisted` stage with history, recorded only by the owner | AP-02 | **Done** (S3.1) |
| Interview pack from the PDF that was sent and its JD confirmation; talking points only from usable facts, none on a gap | PQ-01 | **Partial** (S3.2 template, S3.3 model behind the grant): a work interview mode only |
| Mock interview: append-only attempts, reveal recorded, the owner's own verdict with AI off, AI feedback that cites facts and a server check of unsupported numbers; no score | PQ-05, PQ-06, PQ-07 | **Partial** (S3.4): no grading; attempts never feed the learning assessment; no browser or live AI walk |
| An answer becomes a fact only on request, staged and private, naming its attempt | PQ-09, CE-07 | **Done** (S3.4 save-as-fact) |

## Update 2026-12-02 (UC-13 one learning plan fed by the job search)
Spec: `usecases/UC-13-learning-plan.md`. Its two end-to-end tests and the S4.11 route walk pass with AI off and with
the model mocked; the full suite was not run in this step, and the learning screens were not built or linted (no
Node here). The requirement-family table below still reads as checked on 2026-11-30.
| Item | PRD | State |
|---|---|---|
| Skill registry with reviewed aliases, owner-only merge, shared by requirements, facts and concepts; no expert flag | LG-01, BR-01 | **Done** (S4.1) |
| Demand view across the owner's saved roles with confirmation dates and requirements that name no skill | LG-05 | **Partial** (S4.2): the owner's own roles only, as counted signals; no curricula or dated official references |
| JD requirement → skill → evidence → gap type → next action, with an evidence question for a missing-evidence gap | BR-02, CE-06 | **Done** (S4.3): questions come from role gaps, not from the work graph |
| Learning plan ordered by must-have and role count, with reasons, owner order, pause and weekly time | LG-06 | **Partial** (S4.4): no prerequisite model; an experience gap never enters the plan |
| Material from a public link and image snapshots; fetched and pasted text stays untrusted data | LI-01, LI-02 | **Done** (S4.5): a snapshot is a reference nothing can cite; no image text extraction (O8 open) |
| Concepts and practice items proposed by a model from the numbered source lines, kept only with a verified quote | LI-05, PQ-03, PQ-04 | **Done** (S4.6): an AI-drafted rubric counts only after the owner reviews it |
| Lesson at the assessed level and a tutor answer, each step marked from source or added guidance | LI-04, LI-08, LI-10 | **Partial** (S4.7): lessons are their own kind, so the session's `generated_walkthrough` stays `not_configured`; no diagrams (LI-09) |
| AI-proposed grade per attempt, quotes from the answer only, not a review | PQ-05 | **Partial** (S4.8): an accepted AI grade records its basis and is excluded from the stage while O12 is open |
| Spaced revisits: a ladder step per valid owner review, bounded due queue, snooze and pause; time alone never lowers a stage | LG-08, PQ-08 | **Done** (S4.9) |
| Progress per skill with work facts and learning stage apart, and a read-only Ask that cites only records it was sent | LG-02, LG-03 | **Done** (S4.10): no percentage, no blended number |
| Learning never strengthens an employment claim | BR-03, BR-04 | **Done** (S4.11): the only facts the slice creates are the owner's staged, private answers; approval stays on the career decision route |

## The main gap: the existing app was not folded in

The PRD says to extend the existing app (PRD §1, §3). TECHNICAL-DESIGN §3.1 gives each old component a new
home, and §13 migrates the old data, after which the legacy UI retires. None of those moves has happened:

| Existing feature | PRD destination | State now |
|---|---|---|
| `tailor.py`, `refine.py` | RS proposals generated in the worker | Not moved; Resume Studio is manual only |
| `reviews.py` + 3 imported reviews | RS document model (§13.2) | **Done (UC-01, 2026-11-30)**: migrated as unconfirmed roles + `legacy_unreviewed` drafts; Resume Studio shows stored alternatives, "needs your decision" and unplaced suggestions. The old Reviews screen still exists until parity. |
| `workgraph.py` + gap questions | CE records + CE-06 questions | **Migrator built (UC-02)**; no work-graph file exists on this machine, so nothing was moved. Gap questions not yet moved to CE |
| `scoring.py` fit score | JD evidence matches (JD-05/06) | Manual matches only; the old score is not converted |
| `ingest.py` requirement extraction | JD intake (JD-01/03) | Requirements are typed in by hand |
| `profile.py` | Source artifact + staged CE claims | **Done (UC-02, 2026-11-30)**: 19 staged private facts; Amazon end date missing (flagged); contact details stay in the account |
| Today screen (S01) | Next actions for pending work | **Done (UC-03)**: shows staged facts, unconfirmed roles and undecided draft sections |
| `interview.py` | Practice (PQ) | Not moved; the workspace has its own interview pack and mock interview (UC-12, `workspace_interview.py`) |
| `upskill.py`, `graph.py` | Learning graph / Bridge | Not moved; the workspace has its own skill registry, demand view, plan, revisits and progress (UC-13, `workspace_skills.py`) |
| `research.py` | Owner-scoped task (OD) | Not moved |
| `finalize.py` DOCX | RS-13 from the shared model | Not moved |
| Legacy React screens | Retired after parity | Still reachable as "Legacy utilities" |

**AI is off for everything.** `llm._egress_permitted()` always returns `False`. PRD OP-06/D04 allows that as the
default, but the design's way to switch AI back on was never built: model grants, per-data-class consent, a
budget ledger and a worker model gateway (TECHNICAL-DESIGN §11.2, §12). So the old AI features now fail (500)
instead of waiting behind a consent setting.

## By requirement family

| Family | Done | Partial | Missing |
|---|---|---|---|
| **OP** Operations | Owner bootstrap, signup off, Origin/Host checks, login limits, versioned records with If-Match (412/428), immutable event log, task leases, external key file, backup/restore CLI, WAL, loopback compose with volume and renderer, Node build stage, strict web_dist readiness | OP-13 events are logged but there is no outbox consumer framework (invalidation is recomputed on read) | OP-02 CSRF header token · OP-06 model grants/consent · OP-07 budgets · OP-09 log redaction/debug capture · OP-10 **legacy data migration** · Docker never run · restore drill never run · A37 accessibility audit |
| **CE** Career Evidence | CE-01 source text + hash · CE-02 approve/reject/revoke/dispute · CE-04 metric context fields · CE-07 private by default · CE-08 title/period conflict check · CE-09 list + text/status filter | CE-03 work-record fields (no structured mechanisms or interfaces) | CE-02 extraction of claims from an imported resume · CE-06 focused questions · migration of work-graph facts |
| **JD** intake and fit | JD-01 paste + confirm · JD-05 manual match classes · JD-06 separate fit dimensions (UC-09 S1.3: work, salary, freshness; no blended score) · JD-08 gap types · JD-09 JD treated as data | JD-04 corrections (confirm step exists) · JD-07 lenses (TPM/TPdM; FDE not selectable per D01) | JD-02 safe URL fetch · JD-03 automatic requirement extraction |
| **RS** Resume Studio | RS-03 original selected first, explicit decisions · RS-04 exact text persisted · RS-05 version checks + history · RS-09 candidate PDF = released bytes (verified on the other machine with synthetic data) · RS-10/11 approve, freeze, download · RS-12 stale issues on reads | RS-01 draft is created by **pasting** sections, not from the job analysis or profile · RS-06 deterministic heading/text checks only | RS-02 AI alternatives (the old "ask AI" and JD fine-tune) · RS-07 evaluation state · RS-08 chronology/education/certification sections in the template · RS-13 DOCX |
| **AP** Applications | AP-01–AP-03 package, stages, confirmed "applied" | — | AP-04 reminders (deferred) |
| **OD** Discovery | OD-01 source registry · OD-02 intents · OD-04 raw listing versions · OD-05 dedupe/unmerge · OD-06 freshness/closure · OD-07 deterministic ranking · OD-09 bounded catch-up | OD-10 manual import only | OD-03 Greenhouse/Lever/Ashby adapters (registered but disabled) · OD-08 model ranking |
| **LI** Learning intake | LI-01/02 text + code sources with hashes, no execution · LI-03 intake summary · LI-05 provenance labels + quote checks · LI-11 typed notes · LI-12 Markdown export | LI-06 ambiguous references (candidates shown, no resolution flow) | LI-04 generated walkthrough ("not_configured") · LI-08 explanation modes · LI-09 diagrams · LI-10 tutor |
| **LG** Learning graph | LG-02 separate exposure/assessment · LG-03/04 stages (unknown → can_transfer) | LG-01 concepts with citations (no alias review) · LG-07 misconceptions | LG-05 demand view from JDs · LG-06 learning plan · LG-08 spaced retrieval |
| **PQ** Practice | PQ-03 items with rubric/source · PQ-04 source-checked items · PQ-06 challenge · PQ-07 hints excluded | PQ-01 concept/production/work-interview modes, no generation | PQ-05 grading (no AI grading) · PQ-08 scheduling · PQ-09 work details → CE proposals |
| **BR** Bridge | BR-03/04 learning-note-only proposals, no career mutation | BR-07 accept/reject/defer | BR-02 JD gap → learning action · BR-05/06 event-driven re-evaluation |

## Against the delivery plan gates (PRD §18)

| Gate | State |
|---|---|
| G0 Confirm and measure | Partial. Test and build baseline captured today; Docker/hardware inventory, provider/budget decision (D04) and fixtures not done |
| G1 Trustworthy Resume Studio | Not passed. Biggest blockers: legacy migration (A22), restore drill (A02), JD URL intake (A03.3), template sections (A09), accessibility (A37), one real JD → released-PDF walkthrough |
| G2a Discovery | Not started beyond the offline/manual subset |
| G2b Learning + basic practice | Partial. Intake, citations, concepts, notes and basic practice exist; walkthrough, tutor and plan missing |
| G3 Bridge + full practice | Early. Learning notes only |

## Recommended order (keeps one app)

1. **Migrate the old data into the new records** (§13): ~~the 3 reviews → RS drafts~~ (UC-01), ~~profile → CE
   claims~~ (UC-02), work-graph migrator ready (no file here; run `forge migrate-profile` on the other machine if one
   exists there). Legacy jobs: 0 rows, nothing to move. Still to do: partial-line review suggestions (10 in Citi),
   work-graph gap questions → CE-06, then remove the "Legacy" area.
2. **Build the model consent path** (OP-06/07, TECH §11.2, §12): owner-only grant, data classes, budget,
   send-time check. That brings AI back under control instead of failing.
3. **Move the AI features into the new screens as proposals:** requirement extraction (JD-03), alternatives and
   JD fine-tune (RS-02), claim extraction (CE-02), interview practice (PQ).
4. **Close G1:** template sections (RS-08), URL intake (JD-02), CSRF (OP-02), restore drill, Docker run,
   accessibility audit, real walkthrough.
5. Then G2a/G2b items.
