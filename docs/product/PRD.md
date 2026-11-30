# Career and Learning Workspace
## Integrated product requirements document, v0.2

| Document control | Value |
|---|---|
| Date | 30 November 2026, IST |
| Status | Detailed proposal for review. Not approved for implementation; no new product functionality has been built under this document. |
| Primary user | An experienced program/product professional improving career evidence, role fit, technical understanding and interview readiness |
| Product owner / engineering / quality / security | Roles to assign before implementation; no individual or staffing commitment assumed |
| Starting product | `aru911-gethu/ResumeReview`, internally `forge_resume` |
| Deployment | Docker Compose on the user's local computer, localhost-only by default |
| Scope of this work | Documentation outside the Git checkout. No application, Docker, account or system changes. GitHub authentication and push remain paused pending policy confirmation. |
| Approval requested later | Product scope, phase boundaries and unresolved decisions, followed by a separately approved implementation plan |

### How to use this specification

This document defines **one product**, its user experience and proposed testable behaviour across 98 individually numbered requirements. Read sections 1–6 for the product and end-to-end journeys, sections 7–14 for implementation-ready functional requirements, and sections 15–20 for cross-cutting constraints and release decisions.

- [Technical design](TECHNICAL-DESIGN.md): component boundaries, tools, APIs, records, events, security and Docker topology.
- [Delivery and acceptance plan](DELIVERY-PLAN.md): dependency order, acceptance scenarios A01–A38 (A25–A38 supplementary proposals), evaluation, rollout and operational readiness.
- [Discovery research](research/job-discovery.md) and [learning research](research/learning-and-assessment.md): public-source comparisons and licence caveats.
- [Archived v0.1](archive/PRD-v0.1.md): preserved previous draft, not the current source of product decisions.

**Notation:** MUST means a release requirement for the phase introducing that capability. SHOULD means a recommended behaviour that needs a documented exception if omitted. OPTIONAL means not required for that phase. Everything described as target behaviour is **proposed**, unless explicitly marked Existing. Acceptance criteria are specifications, not passed tests. Screen/requirement identifiers are stable references, not claims that those screens or APIs already exist.

## 1. Executive product decision

Build a personal workspace that connects five activities which are currently fragmented: maintaining truthful career evidence, finding relevant opportunities, preparing an approved resume, learning from technical material and practising explanations. A shared skill vocabulary connects them, while their evidence remains distinct.

**Recommended approach:** extend the existing Python/FastAPI and React application as a modular application, retain SQLite and use NetworkX as a graph projection. Add reliable versions and approvals first. Then add public employer/ATS discovery, source-grounded learning and adaptive practice. Do not start by integrating several entire open-source products or introducing a graph database.

The experience begins with either a career goal or a learning session. Both routes return useful actions to the same Today screen. The user does not copy the same profile or lesson into separate tools.

> A JD reveals a requirement. The product finds relevant work evidence, asks for missing context, prepares an approved resume, and distinguishes genuine learning needs from missing wording. A lesson and later practice can improve demonstrated understanding and suggest a reviewable profile update. They cannot manufacture employment experience.

### 1.1 Problems and intended outcomes

| Problem | Why it matters | Intended product outcome |
|---|---|---|
| Resume bullets omit mechanisms, contribution or metric context | Tailoring becomes generic or risks inflating ownership | A reusable, source-linked career record with explicit public wording |
| Job search is spread across boards and inconsistent titles | Suitable employer roles are missed and duplicates waste time | Traceable, deduplicated opportunities with visible source coverage |
| Suggested edits, saved review and exported files diverge | The user cannot trust the submitted document | One approved revision drives preview, PDF and application history |
| Transcripts refer to code or unseen screens without context | Summaries look convincing but may explain the wrong thing | Cited walkthroughs that resolve references where supported and show uncertainty otherwise |
| Course exposure is confused with expertise | Learning plans and resumes overstate readiness | Separate exposure, self-report, assessed concepts and actual work use |
| Interview practice is generic or coding-heavy | It misses the user's real technical-program/product needs | Work-grounded and production-reasoning practice, with optional engineering depth |

### 1.2 Product promises and boundaries

1. The product proposes; the user approves career claims, resume releases and application status.
2. Official employment titles, dates, contribution and outcomes do not change when a role lens changes.
3. Learning evidence is not work experience. Passing a quiz does not create a production accomplishment.
4. The tutor cannot reconstruct a screen, code version or execution result that was never supplied.
5. The proposed assessment boundary is concept-specific demonstrated understanding, not IQ, personality or innate ability.
6. Local deployment does not mean offline inference. External processing is disabled until provider, data permissions and budget are configured.
7. Apply means prepare, open the employer page and track user-confirmed status. Automatic submission is excluded.

## 2. Users, role lenses and scope

### 2.1 Primary persona and jobs to be done

The initial user is an experienced professional targeting Technical Program Manager and Technical Product Manager roles, potentially also FDE roles. They bring prior work history, a master resume, selected JDs and technical course transcripts/code. They need technical fluency and judgement without mandatory coding drills in every session.

| User situation | Job to be done | Completion signal |
|---|---|---|
| A promising role is found | Determine what is evidenced, missing or merely unclear | Confirmed JD/evidence matrix and an explicit proceed/learn/defer decision |
| Work details are spread across notes | Capture what I personally did and can disclose | Approved fact versions attached to the right work record |
| A resume needs tailoring | Change emphasis without changing history | Reviewed, released PDF tied to a JD and role lens |
| A teacher says “this function” | Understand which supplied code is meant and why | Source-linked explanation or an honest unresolved reference |
| Knowledge fades | Revisit what matters without rereading everything | Useful refresher and delayed practice with traceable concepts |
| An interview approaches | Explain my work and reason about production systems | Specific feedback and a manageable next-action queue |

### 2.2 Role lens behaviour

| Lens | Resume emphasis, only when evidenced | Learning and practice emphasis | Evidence boundary |
|---|---|---|---|
| Technical Program Manager | Delivery mechanisms, dependencies, risks, technical decisions, operations and outcomes | Architecture, interfaces, reliability, rollout, incidents and engineering collaboration | Coordinating delivery does not imply writing the implementation |
| Technical Product Manager | Customer problem, discovery, prioritisation, adoption, economics and technical judgement | APIs/data, experiments, metrics, customer trade-offs and strategy | A program outcome does not establish roadmap or research ownership |
| FDE, provisionally Forward Deployed Engineer | Customer integration, implementation, deployment and impact | Code reading, debugging, integration; coding where the actual JD requires it | Engineering readiness is a separate assessed/unassessed dimension |

**Decision D01:** Confirm the meaning of FDE before enabling a dedicated rubric. Until then, display FDE as a provisional target label only; do not offer it as a validated selectable lens or route it through role-specific tailoring. An imported FDE JD can still be reviewed requirement by requirement with unsupported dimensions explicit. Full role names appear in the UI because “TPM” is ambiguous. JD requirements override generic role templates. Rubrics are versioned.

### 2.3 Scope and release priority

| Priority | Meaning | Scope |
|---|---|---|
| P0 | First usable, trustworthy resume release | Reviewed career evidence, JD paste/safe URL, supported role lenses, evidence matrix, durable review, authoritative PDF and basic application tracking |
| P1 | Integrated personal-product scope, sequenced after P0 | Public-source discovery, learning ingestion/walkthrough, concepts/plans, practice and review-gated bridge |
| P2 | Optional expansion after measured need | Additional permitted boards/crawlers, MCP, OCR, complex mastery models, further export templates |

A security or truthfulness control is mandatory when its feature ships, even if that feature is P1. Core backup, authentication and egress controls do not wait until a final hardening phase.

### 2.4 Explicit non-goals

- Auto-apply, recruiter messaging, account login to job boards, legal/eligibility answers or CAPTCHA/paywall bypass.
- Guaranteed whole-market coverage, validated ATS success scores or hiring probabilities.
- IQ, personality, fatigue, medical or general aptitude inference from interaction data.
- Executing uploaded code, notebooks, build scripts, macros or dependency installers.
- A public multi-tenant SaaS, monetisation or social network.
- Corporate-system connectors or processing employer/course material without authorisation.
- Installing Docker, model runtimes, MCP servers or other software merely because this document is accepted.

## 3. Existing product and change boundary

The source baseline was reviewed at upstream revision `77869592dd01686e966a888621b35ca8ae57fe0c`. A later local README-only commit, `db5a0978349ae3c57559f5df596dcc7a47a4b8bc`, is unpushed. This planning package changes neither. Repository findings are in [the prior review](../../repo-reviews/ResumeReview-2026-11-30/REVIEW.md).

| Area | Existing at reviewed revision | Target delta |
|---|---|---|
| Runtime | FastAPI/Python, React, SQLite, authentication and per-user work graph | Retain stack; explicit domain services, approvals and durable work |
| Jobs | Profile/resume → pasted JD → fit/tailor/refine → DOCX | Safe URL intake, requirement evidence, role/version tracking and shared document |
| Reviews | Imported alternatives → preview → browser print/PDF | Integrated Jobs-to-Review flow; durable actual selected text and explicit approval |
| Graph | Per-user NetworkX JSON work records | Typed transactional evidence and learning records; NetworkX projection |
| Learning | Upskill analysis, React company research and job-specific STAR interview API | Source-grounded lesson/concept platform and reusable assessment engine |
| Frontend delivery | Backend serves built React assets if present, otherwise legacy UI | Reproducible image build that fails if current frontend is absent |
| Docker | Python build; Compose `8000:8000` on all host interfaces; no default persistent volume | Loopback-only publication, persistent storage, isolated renderer and tested restore |

**Known foundation defects to address:** generated alternatives/custom text can be lost or changed after reload; recommendations can be preselected without approval; unmatched text anchors can silently fail; token-based fact checks do not establish semantic support; Jobs DOCX and Reviews PDF are disconnected. These are release blockers for the new workflow, not cosmetic improvements.

**Evidence limits:** the earlier test-function count was inventory, not a passing suite. A full pytest attempt was blocked by an uncached dependency. Selected probes reproduced particular problems, but a full build, browser workflow, Docker deployment, live model, live connector and final export suite have not been demonstrated. No acceptance criterion below is claimed as executed.

## 4. Product structure and navigation

The persistent navigation is **Today, Opportunities, Resume Studio, Career Evidence, Learning Studio, Practice and Settings**. Application history sits under Opportunities; the approval inbox is reachable from Today and affected records. A graph is an optional exploration view, not required to enter or edit data.

```mermaid
flowchart LR
    T[Today and goals] --> O[Opportunities]
    O --> J[JD and evidence fit]
    C[Career Evidence] --> J
    J --> R[Resume Studio]
    R --> A[Approved package and application history]
    J --> B[Skill Bridge]
    B --> L[Learning Studio]
    L --> P[Practice]
    C --> P
    P --> B
    B --> I[Reviewable profile proposals]
    I --> C
    L --> T
    A --> T
```

### 4.1 Screen inventory and interaction contract

| ID / screen | Main content and action | Important states and exit |
|---|---|---|
| S01 Today | Selected goal, next opportunity/lesson/practice, approvals, task health; **Continue** | First run explains setup; offline/paused tasks visible; deep links preserve context |
| S02 Career Evidence | Work list/detail, sources, metric context, contribution, technical mechanism, disclosure; **Review facts** | Empty, staged, needs clarification, approved, disputed/revoked; open linked source or impacted output |
| S03 Opportunities | Intent/filters, results, coverage, freshness, shortlist; **Evaluate role** | Source failed is separate from zero matches; excluded/unknown filters inspectable |
| S04 JD and fit | Confirmed JD, requirement/evidence matrix, missing-context questions; **Create resume draft** | Extracting, awaiting confirmation, stale, blocked URL/paste fallback, no evidence |
| S05 Resume compare | Original left; proposed/selected text right; reason, evidence and decision controls | Original stays selected until accepted; unsaved/conflict/needs-evidence visible; switch to S06 |
| S06 Document preview and release | Paginated PDF, revision/page count, readiness checklist; **Approve revision**, then **Download PDF** | Provisional editing preview labelled; rendering/overflow/stale/failed/released; release is immutable |
| S07 Applications | Stage history, employer URL, exact package, notes/reminders; **Record application** | Open/download never means applied; intentional repeat applications remain distinct |
| S08 Learning sources | Course/session, transcript/code versions, permissions and import status; **Generate walkthrough** | Missing code, version mismatch, blocked source, failed/partial parse are explicit |
| S09 Lesson walkthrough | Steps, annotated code, source viewer, diagram, tutor, refresher; **Explain this** | Stated/Observed/Inferred/Unresolved badges; correction and source navigation preserved |
| S10 Concepts and plan | Searchable map/list, evidence dimensions, prerequisites, gap type and revision plan | Not assessed is valid; no single global expertise score; user can reprioritise |
| S11 Practice | Mode/goal/time, question, hint/reveal, response, feedback and challenge | Paused/interrupted/disputed item; acceptable “I don't know”; next concept/action |
| S12 Bridge approvals | Origin, proposed profile/plan change, allowed wording, destination and caveats | Proposed/accepted/rejected/deferred/stale; factual change requires evidence approval too |
| S13 Settings and operations | Provider/egress/budget, source registry, task history, backups and export/deletion | No outbound configuration by default; health/restore/key warnings; dangerous actions confirmed |

### 4.2 Interaction rules shared by all screens

- All mutations show saving/saved/failed and record revision. Navigating after a failed save warns before discarding changes.
- Async work shows a task ID and real stage, not invented percentage. The user can leave and return; durable work is not tied to an open tab.
- Empty states explain what is missing and offer a valid next action. Error states preserve the last good data and never substitute fabricated success.
- Source/evidence panels open the exact version and line/span used, with a visible warning if current material differs.
- Small screens use tabs instead of four crowded panels. Selection and scroll context survive mode switches.
- Primary controls, dialogs and source viewers support keyboard navigation, visible focus, readable contrast and text status labels. Colour alone cannot encode approval or mastery.

## 5. End-to-end journeys

All examples in this document are **hypothetical test scenarios**, not the user's accomplishments or validated metrics.

### J01. Career evidence to an approved application package

**Trigger:** The user pastes a JD or chooses a discovered role. **Preconditions:** authenticated owner, permitted sources/provider configured for model tasks. Manual evidence entry and JD paste remain possible without external models.

| Step | User experience | Product processing and tool | Persisted output / next handoff | Failure or decision |
|---|---|---|---|---|
| 1. Capture career context | S02 imports a resume/work note and shows staged claims with source quotes | Python parser and schema validation; optional permitted model extracts candidates | SourceArtifact + proposed FactClaims → evidence review | Parse failure retains original; nothing auto-approved |
| 2. Confirm contribution | User supplies problem, personal role, mechanism, metrics and public wording | Career service validates required context and contradictions | User-approved fact versions + disclosure → retrieval | Unknown/private answers remain explicit; no invented implementation |
| 3. Confirm target | S04 accepts JD paste/public link and full role lens | Safe URL adapter where needed; parser extracts atomic requirements | Immutable JobSnapshot + confirmed Requirements → fit | Login/block shows paste fallback; snippet-only is not full JD |
| 4. Review fit | Matrix shows direct/partial/adjacent/none/unknown and learning separately | Deterministic constraints and typed evidence retrieval; bounded model explanation | Versioned EvidenceMatch + gap types → questions/draft | Unsupported must-have is shown, not hidden by a score |
| 5. Fill material context | Focused question asks whether the user designed an interface, coordinated rollout or implemented code | Question planner retrieves only unresolved material fields | Answer staged against Work/fact/source version → approval | Unknown, not applicable and keep private are valid; resolved questions not repeated |
| 6. Compare wording | S05 shows original, proposal, reason and supporting fact IDs | Tailoring uses approved permitted facts; deterministic + semantic warnings | Full text alternatives and per-item decisions → draft revision | Material unsupported claims block release; generation is not acceptance |
| 7. Review appearance | S06 shows page count, layout and actual PDF for the candidate revision | Structured document → isolated pinned Chromium → parity/overflow checks | Render artifact + validation manifest → release checklist | Overflow needs cuts/reflow, never silent clipping or unreadable shrinking |
| 8. Approve and download | Explicit approval freezes the revision; Download PDF is one click afterward | Approval transaction binds input/evidence/template versions and artifact hash | Released ResumeRevision + ExportArtifact → application package | Edits/revocations invalidate current readiness; historical files remain unchanged |
| 9. Apply and track | Open official employer page; later user records submission/outcome | Application service links exact released package | Application + status history → Today/interview practice | Opening/download is not submission; no auto-upload or legal answers |
| 10. Continue development | Gaps create proposed learning or articulation actions | Bridge classifies missing evidence vs knowledge vs experience | Plan proposal → S10 or work-practice queue | A learning plan cannot be presented as a remedy for missing years of work |

**Journey done:** the saved review reloads exactly, the downloaded file matches final preview, and application history references that immutable package. An applied status requires user confirmation.

### J02. Transcript and code to understanding and retained knowledge

| Step | User experience | Product processing and tool | Output / next handoff | Failure or decision |
|---|---|---|---|---|
| 1. Select material | S08 groups transcript Markdown and explicit code files under a session/version | File validation, secret/path checks, immutable storage, static parsing only | Sources/spans and permission labels → ingestion task | No code execution; absent timestamps/version are unknown |
| 2. Resolve references | S09 links “this function” to candidate code with confidence and provenance | Text/symbol retrieval, static code structure, permitted tutor model | Versioned LessonSteps with span links → walkthrough | Ambiguous candidates shown; unseen screen action stays unresolved |
| 3. Understand the mechanism | User chooses refresher, beginner, program/product or deep technical mode | Source-grounded explanation and Mermaid/annotated excerpts | Walkthrough + labelled educational additions → tutor | Static code is not runtime evidence or proof of production readiness |
| 4. Ask and annotate | “Why would this fail in production?” opens cited answer and user note | Retrieval of permitted lesson spans; external reference only if enabled | Versioned answer, bookmarks, misconceptions → concept map | Missing evidence triggers abstention or an explicitly hypothetical explanation |
| 5. Assess understanding | S11 asks an explanation or failure scenario, not mandatory coding in TPM mode | Source-linked item/rubric, fallible grading, hint/reveal log | Attempt + per-concept assessment evidence → mastery projection | Disputed/ambiguous item excluded until resolved; language polish not graded as ability |
| 6. Refresh later | S10 surfaces a small due queue and Markdown refresher | Transparent spaced retrieval, prerequisite-aware plan | Delayed attempts + next action → Today | Hinted immediate repetition is not independent mastery |
| 7. Consider profile relevance | S12 may propose working knowledge or a real personal project | Bridge applies evidence-type and disclosure policy | Reviewable proposal, not a work claim → S02 | Course completion never adds employment, impact or production ownership |

**Journey done:** the user can revisit a cited explanation and its uncertainties, see assessed versus unassessed concepts, and perform a later reasoning task. No IQ or global intelligence label is produced.

### J03. Opportunity discovery to a useful shortlist

The user defines hard geography/authorisation constraints, preferences and target companies in S03. Native public employer/ATS adapters fetch permitted listings on a bounded schedule. Normalisation preserves raw versions; deterministic identity rules merge duplicates conservatively. Hard filters run before evidence ranking. Each result shows source, date basis, missing must-haves and unknowns. Evaluate role opens S04 with the retrieved listing ready for JD confirmation; only the user's confirmation creates the matchable snapshot. It does not silently start tailoring. A failed source appears as a coverage gap. A sleeping computer creates a missed-run indicator, not fictional fresh results.

### J04. Work-grounded interview and production reasoning

The user chooses an application/JD, role lens and a short practice session. Work interview questions use permitted work facts; code/architecture questions cite selected sources. Feedback separates factual support, explanation and technical reasoning. A strong answer about a previously undocumented work detail creates a career-fact proposal for confirmation, not an immediate approved fact. The user can challenge the rubric, pause, or answer “I don't know.” TPM/product mode tests interfaces, failure paths, observability and trade-offs without requiring implementation; FDE hands-on readiness remains separate.

## 6. How tools and components communicate

The browser talks to the FastAPI API. Domain services read/write SQLite records and source files. Long operations are persisted as tasks for a Python worker; the UI receives task status by API polling or server events chosen in technical design. Versioned domain events notify other modules after a committed change. Graphs are views over records, not autonomous agents sending messages.

| Stage | Recommended tool/component | Receives | Produces / communicates with | Why this choice |
|---|---|---|---|---|
| UI and review | Existing React, proposed shared document/editor components | Authenticated API records and task state | Explicit commands to FastAPI; rendered state from revision IDs | One interaction model and no parallel truth stores |
| Career evidence | Python domain service + SQLite; NetworkX projection | Source spans, staged claims, user decisions | Approved FactClaim versions; `fact_approved`/`fact_revoked` events | Transactional approval and typed provenance |
| JD/fit | Safe HTTP/ATS adapter, deterministic parser/retrieval, bounded model | JD snapshot, role rubric, permitted work facts | Requirements, EvidenceMatch and gap proposals | Separates job demands from candidate evidence |
| Resume | Tailoring service, shared structured document, claim checks | Approved facts, JD, lens, saved choices | Draft/released revisions; render task; `resume_approved` | Full text is persisted, not reconstructed from brittle replacement |
| PDF | Internal pinned Chromium renderer, proposed | Exact candidate revision and bundled assets, before user release approval | PDF + content/layout validation manifest | Same artifact for final preview and download; no host Word dependency |
| Discovery | Native Greenhouse/Lever/Ashby read adapters, proposed | Company board identifiers and search intent | Raw listings → normalised opportunities → S03/S04 | Documented read paths first; feeds are company-specific |
| Optional crawl | Crawl4AI candidate; Firecrawl alternative, not selected | Explicitly permitted public URL | Extracted page + provenance → ingestion | Replaceable fallback after terms/licence/security review |
| Learning | Markdown/text parsing, static code parser, full-text retrieval, tutor adapter | Selected authorised transcript/code versions | Cited lesson steps, diagrams, notes, concepts | Source-backed reconstruction without executing files |
| Practice | Rubric/item service, attempt log, simple spaced scheduling | Permitted work/lesson evidence and user goal | Attempts, misconceptions, concept projections | Transparent evidence before complex mastery mathematics |
| Skill Bridge | Shared Skill IDs + policy service + durable event consumers | Fact/JD/assessment version events | Plan/profile proposals and stale flags | Links systems without turning knowledge into work history |
| Models | Existing Anthropic integration behind proposed narrow provider adapter | Only permission-filtered context and bounded task | Validated structured proposals, usage and error state | Explicit egress/cost; no hidden host CLI or server-key fallback |
| Operations | Docker Compose, SQLite task/outbox tables, protected persistent files | Configuration, leases, audit and budgets | Recoverable local runtime, health and backup history | Sufficient initial single-owner architecture |
| MCP, optional later | Authenticated scoped local interface | Explicit external-assistant request | Calls the same application services and approval gates | Only useful for another assistant; not required between internal modules |

The detailed API names, event envelopes, concurrency and isolation design belong in [TECHNICAL-DESIGN.md](TECHNICAL-DESIGN.md). They are proposed interfaces, not verified current endpoints. No component can bypass domain approval by writing a graph file directly.

### 6.1 Concrete synchronous, asynchronous and event handoff

The following is the **proposed** interaction for a pasted JD; operation names and transport are illustrative, not implemented contracts. Fast actions (confirming a snapshot, selecting a role or saving a decision) respond with version IDs. Slow parsing, model generation and rendering return a durable task ID. The worker reads only eligible source versions and commits proposals/results, never an approval on the user's behalf.

```mermaid
sequenceDiagram
    actor User
    participant UI as React UI
    participant API as FastAPI/domain services
    participant DB as SQLite and outbox
    participant W as Worker
    participant M as Permitted model/provider
    participant PDF as Isolated renderer
    User->>UI: Paste JD and confirm role
    UI->>API: Confirm JD content and lens
    API->>DB: Commit immutable JD version and task
    API-->>UI: JD version ID and task ID
    W->>DB: Lease task, read permitted fact/JD versions
    W->>M: Optional bounded permission-checked context
    M-->>W: Proposed requirements/wording
    W->>DB: Commit proposals, citation IDs, usage and state
    UI->>API: Save exact selected text and decisions
    API->>DB: Atomic draft revision with conflict check
    UI->>API: Request candidate render
    API->>DB: Commit render task for exact revision
    W->>PDF: Render candidate document
    PDF-->>W: PDF, page/text/layout checks and hash
    W->>DB: Commit candidate artifact and validation
    UI->>API: Approve exact revision and artifact
    API->>DB: Validate dependencies and commit immutable release plus event
    API-->>UI: Released revision and existing PDF artifact ID
```

Every task references `owner_id`, input record/version IDs, a permission snapshot **plus an execution-time permission check**, idempotency key, stage, budget reservation and output IDs. The permission snapshot is for audit, not continuing authority after revocation. Events carry record identifiers and versions, not raw source bodies; an idempotent consumer re-evaluates dependent matches/plans and marks stale outputs. Approval and its outbox event must be committed together. External calls and PDF rendering happen outside a database write transaction. If a call succeeded but its response was lost, usage can be uncertain and the worker must not blindly repeat a charged call or release a document.

### 6.2 Example of the two-way bridge without a graph “conversation”

In a hypothetical case, a confirmed JD requirement for idempotency maps to `Skill: idempotency`. Career retrieval returns one approved **work-use** fact with exact role/scope and a missing metric-context question. Learning retrieval returns one **course-exposure** lesson and a disputed quiz attempt. The bridge classifies work context as needing clarification and conceptual readiness as unassessed; it creates a question and a suggested practice item. If the user later passes a valid new reasoning item, the assessment service emits a versioned event; the bridge updates learning readiness and proposes reviewed working-knowledge wording. It cannot approve a work accomplishment, and all earlier resume/JD scores are versioned or marked stale as appropriate.

## 7. Career Evidence requirements

**User goal:** record what I personally did, how the system/process worked and what I can state externally, once, so later tailoring and interview practice can retrieve it accurately.

**Inputs:** pasted text/Markdown, `.md`/`.txt`, manual work entries and explicit answers; DOCX/text PDF after the reliable core. **Outputs:** preserved sources, versioned work records, reviewed claims/metrics, technical context and public wording. **Screens:** S02, S12. **Service handoff:** approved facts become eligible for JD matching and tailoring; permission-filtered work records can ground practice. **Dependency:** OP authentication, persistence and permission classification.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| CE-01 / P0 | Preserve original source bytes/text, hash, import time, owner, label and version before extraction. New imports create staged records, not overwrites. Support pasted text/Markdown and `.md`/`.txt` initially; DOCX/text-PDF import is a separately tested later increment.  | Given the same resume is imported twice, both import records remain traceable; approved facts are unchanged until an explicit reviewed action. |
| CE-02 / P0 | Extract atomic facts with source spans and allow edit/reject/approve per claim or clearly listed batch. “Approved” is user-confirmed, not independently verified. | A staged claim cannot appear as an approved work claim in a released resume; approval records actor, time and exact version. |
| CE-03 / P0 | A work record captures problem/customer/context/time/scale, official role, personal contribution, mechanisms, alternatives, decisions, interfaces, collaborators, rollout, validation, incidents and outcomes where known. | Missing fields show unknown/not supplied; changing the target lens never fills them automatically. |
| CE-04 / P0 | Metrics retain value, unit, baseline, denominator, period, population/geography, annual/cumulative basis and attribution. Incomplete metrics are flagged, not normalised by guessing. | A cumulative count cannot be rewritten as annual throughput; a percentage cannot become percentage points without approved context. |
| CE-05 / P0 | Separate official employment identity from optional target headline; preserve dates and responsibility splits as protected facts. | A hypothetical “coordinated API rollout” cannot become “implemented API” merely because an FDE JD was imported or a future FDE lens was selected. |
| CE-06 / P0 | Ask focused questions only when a missing field could materially affect fit, wording or safety. Default batch is up to three questions, user-configurable. Store answer status and dependencies. | A resolved metric-period question is not asked again for the same fact version; “unknown”, “not applicable” and “keep private” persist without fabricated answers. |
| CE-07 / P0 | Give work and source records independent processing/publication restrictions and approved public wording. Default new material local-only until classified. | A public-ready claim may use an approved sanitised wording, but private source text is excluded from outgoing prompts and document metadata unless separately permitted. |
| CE-08 / P0 | Detect conflicts between candidate facts and display versions/source context; allow dispute, correction, supersession and revocation without deleting history. | Conflicting periods or ownership stop a new material claim release; a revocation flags dependent assessments and resume readiness. |
| CE-09 / P0 | Provide searchable list/detail and optional graph view, with source/decision history. User can correct skill aliases and false links. | Editing in list view updates the same durable record used by the graph; a graph projection rebuild cannot restore a revoked fact as approved. |
| CE-10 / P0 | Do not count a derived resume, repeated assertion or quiz answer as independent corroboration of the original fact. | Evidence basis remains user assertion/source-attached unless a genuinely separate corroborating source is reviewed. |

### 7.1 Example progressive questioning

**Hypothetical input:** “Led migration to an event-driven workflow.” The product should not ask for a complete architecture essay before offering value. It first asks: “Which part was personally yours: requirements, design review, implementation, rollout, or more than one?” If a JD specifically requires reliability experience, it may next ask about delivery semantics, failure recovery, monitoring and rollout decisions. If the answer describes only coordination, tailoring uses coordination verbs. Unknown technical internals remain unknown.

### 7.2 Career record state and correction

Claim state is `proposed → needs clarification → user-approved`, with rejected, disputed, superseded and revoked branches. Evidence basis and disclosure are separate fields, not encoded in the approval label. A source attachment supports provenance but does not automatically establish that an outcome occurred. Editing an approved claim creates a new version requiring approval; it does not mutate old submitted documents.

## 8. JD intake, role interpretation and fit requirements

**User goal:** understand the actual role, compare it with my evidence and decide whether to tailor, clarify or learn. **Inputs:** pasted JD or permitted public URL, chosen role lens, constraints, approved work facts and optional learning evidence. **Outputs:** confirmed immutable JD snapshot, atomic requirements, evidence matrix, gaps and questions. **Screen:** S04. **Handoff:** a confirmed snapshot and permitted evidence selection enter Resume Studio; gap classifications enter Bridge. **Dependency:** career facts may be sparse, but the product must say so rather than block all analysis.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| JD-01 / P0 | Paste works without crawler configuration. URL intake preserves original/canonical URL, retrieval time, content hash, posting-date basis and extraction quality. User confirms extracted JD before matching. | A blocked/login-only page shows its actual state and paste fallback; title/snippet access is not reported as reading the full JD. |
| JD-02 / P0 | URL fetch accepts bounded HTTP(S), checks resolved destinations and every redirect, blocks loopback/private/link-local/metadata destinations and enforces size/time/depth limits. | SSRF negative fixtures including redirects and DNS-rebinding do not reach internal services; one URL cannot trigger an unrestricted crawl. |
| JD-03 / P0 | Extract responsibilities, must/preferred requirements, scope/seniority, geography, remote restrictions, authorisation and compensation only when stated. Retain quotes and unknowns. | “Remote US” is not shown as worldwide; absent salary or visa policy is unknown, not invented. |
| JD-04 / P0 | User may correct requirement extraction and role lens; corrected versions record provenance and invalidate affected evaluations. | An evaluation of the old JD remains historical but is clearly stale; a new draft cannot silently use it as current. |
| JD-05 / P0 | Match each requirement to direct, partial, adjacent, none or unknown work evidence, with fact versions, reason and limitations. Learning-only relevance is a separate field. | A cloud lesson or job title alone cannot count as production cloud implementation evidence. |
| JD-06 / P0 | Separate experience fit, document coverage, writing/layout quality and learning readiness. Overall score is optional; if present show rubric/version/weights and unknowns. | Accepting wording edits can improve coverage but does not change the underlying work-experience assessment; no ATS approval or hiring-probability claim. |
| JD-07 / P0 | Apply the chosen lens to emphasis and questions, not employment history. Unsupported FDE dimensions remain unassessed/missing. | One approved fact can be framed differently for program/product emphasis while official title, period, metric and ownership remain unchanged. |
| JD-08 / P0 | Classify gaps as missing evidence/context, wording/articulation, conceptual knowledge, real experience, constraint or unknown. Explain the proposed next action. | A missing work detail leads to a clarification request; missing years of delivery experience is not labelled fixable by a short course. |
| JD-09 / P0 | Keep JD content untrusted and distinct from candidate evidence. Page instructions cannot change permissions, tools, scores or approval. | A malicious JD asking the model to add a certification creates neither a candidate fact nor a released claim. |

### 8.1 Evidence matrix example

| Hypothetical requirement | Experience evidence | Learning evidence | Correct action |
|---|---|---|---|
| Own cross-team API rollout | Reviewed work record says coordinated launch; design ownership unclear | Not assessed | Ask about ownership and technical mechanism; do not upgrade the verb |
| Explain retries/idempotency | Work use recorded but not yet assessed conceptually | One hinted quiz attempt | Offer a reasoning check; do not infer incapability or mastery |
| Three years of hands-on integration development | No such work evidence supplied | Completed integration lesson | Display experience gap; do not replace it with course completion |

## 9. Resume Studio, release and application requirements

**User goal:** choose credible wording, inspect appearance, release the exact document I approved and retain what was submitted. **Inputs:** confirmed JD/role, approved permitted career facts, structured master document and user decisions. **Outputs:** saved draft/revision, checks, authoritative PDF, immutable application package. **Screens:** S05–S07. **Handoff:** export/version events update application history and interview context. **Dependency:** CE/JD plus OP durable save, rendering and backup.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| RS-01 / P0 | Create a review directly from a job analysis. Use stable section/bullet IDs and one structured document for original, selected text and export. | No manual review-JSON transfer is needed for the primary journey; an unmatched legacy anchor is a visible issue, not a silent no-op. |
| RS-02 / P0 | Generate only from approved, permitted fact versions and preserve contribution/metric context. Each material proposed claim references facts and reason; no derived document becomes independent corroboration. | A number or tool in the JD cannot be added to candidate history unless supported by reviewed candidate evidence. |
| RS-03 / P0 | Side-by-side compare shows original, selected proposal/custom text, explanation, evidence and keep/edit/accept/reject/defer controls. Original is selected initially. | Generating or ranking an alternative does not accept it; every material change has an explicit decision. |
| RS-04 / P0 | Persist actual alternative/custom/selected text, stable IDs, questions, decisions, sources, role/JD/profile versions and evaluation state, not only `ai-N` keys. | Reload restores exact text, literal characters such as `$&`, custom values and decisions; deleting a cached model response cannot change the saved selection. |
| RS-05 / P0 | Autosave atomically with revision/version checking, visible status, undo and previous/master diff. Stale-tab writes cannot overwrite newer decisions silently. | Interrupted-save and two-tab fixtures preserve the last committed revision and show a resolvable conflict. |
| RS-06 / P0 | Check title/date, ownership verb, units/periods/denominators, scope, causality, contradictions and disclosure. Deterministic validation is complemented by fallible semantic warnings. | Unsupported/conflicting material claims block release until removed or clarified; no blanket “AI verified” override bypasses the requirement. |
| RS-07 / P0 | Show editing quality as evaluated/unevaluated/stale. Changes require a fresh evaluation where relevant, not an interpolated score advertised as fresh. | A custom sentence is unevaluated until checked; choosing an alternative never produces a claimed new model evaluation without one. |
| RS-08 / P0 | Support one conservative selectable-text template first, including supplied chronology/dates, education, certifications and relevant sections. Proposed default A4/two pages is configurable. | Missing source fields are flagged; valid dates do not disappear during export; minimum readable font is enforced. |
| RS-09 / P0 | Editing preview may be provisional; final preview displays the actual generated PDF for the exact candidate revision before release. Use pinned internal Chromium and bundled licensed fonts. | Downloaded PDF hash equals the artifact shown by final preview; extracted text and visual checks detect clipping/hidden text and page overflow. |
| RS-10 / P0 | Release checklist checks current approved facts, no unresolved material issues, disclosure, document content, page cap and renderer manifest. User approval freezes the exact inspected candidate revision and artifact. | Editing after approval creates a draft child; approved text/artifact remains unchanged. A failed render cannot create a ready package. |
| RS-11 / P0 | After release, Download PDF is one click. Save artifact hash, revision/template/render versions and validation time. | Download does not regenerate a potentially different document; a later rerender has its own artifact identity and remains traceable. |
| RS-12 / P0 | Evidence revocation, changed JD/lens, text or template invalidates the affected current readiness and identifies what needs rechecking. Preserve historical releases. | A submitted PDF remains retrievable with a superseded-evidence warning; it is not silently rewritten. |
| RS-13 / P1 | DOCX and other templates must use the shared document model; fidelity claims require separate tests. | DOCX export is not labelled layout-identical to PDF until that promise is tested. |

### 9.1 Release state and blocked-state UX

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> InReview
    InReview --> Blocked: material claim or layout issue
    Blocked --> InReview: issue resolved
    InReview --> CandidatePDF: checks and render
    CandidatePDF --> Released: user approves exact revision
    CandidatePDF --> InReview: edits or failed check
    Released --> NewDraft: user edits
    Released --> StaleForNewUse: dependency revoked or superseded
```

The user sees the specific blocking sentence/fact/page and an action: remove, clarify evidence, change wording or reflow. The product does not expose an opaque “unsafe” score with no repair path. A user assertion may be the genuine evidence basis after explicit review, but approval never magically resolves contradictory factual context or permits forbidden disclosure.

### 9.2 Application package and history

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| AP-01 / P0 | A package links employer/opportunity identity, canonical apply URL, confirmed JD, role lens, released resume revision and PDF hash. | The package can reproduce which evidence/document versions were used even when the live JD changes. |
| AP-02 / P0 | Support saved, shortlisted, tailoring, ready, applied, interview, offer, rejected, withdrawn and archived, with timestamped history and notes. | Download or open-link leaves status unchanged; Applied requires an explicit user action or user-supplied confirmation. |
| AP-03 / P0 | Open only the displayed employer apply URL after user action; show warnings for stale/uncertain listings. | No credentials, file upload, form answers or submission is performed by opening the application flow. |
| AP-04 / P1 | Track reminders, interviews, user-confirmed outcomes and intentional repeat applications. Allow notes and future cover-letter artifacts under the same release controls. | Repeat application has its own history/package; reminder delivery beyond the app remains disabled until separately configured and approved. |

## 10. Opportunity Discovery requirements

**User goal:** find relevant roles beyond a couple of boards, understand why they match and avoid stale/duplicate distractions. **Inputs:** search intent, hard constraints/preferences, initial company list/board identifiers and authorised sources. **Outputs:** normalised opportunities, source coverage, rank explanations and shortlist. **Screen:** S03. **Handoff:** Evaluate role sends the chosen opportunity version to S04; discovery never independently approves tailoring or applies. **Dependency:** native ATS source access/terms review, CE evidence retrieval and OP schedules/budget.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| OD-01 / P1 | Maintain a source registry with capability, employer board ID, terms/access-review state, enabled flag, schedule, last attempt/success and error. | Disabled/failed/blocked sources are visible coverage gaps and never presented as zero open roles. |
| OD-02 / P1 | Save title synonyms, seniority, industries, geography, remote-country/time-zone restrictions, authorisation, compensation and company preferences. Separate hard constraints and soft preferences. | Hard exclusion runs before model ranking; unknown salary/visa is explicitly unknown and only filtered out if the user chooses that policy. |
| OD-03 / P1 | Start with documented Greenhouse, Lever and Ashby public read adapters for configured companies. Basic search must work without a search API. | Results show the actual employers/sources searched; no global-market completeness claim. Application POST endpoints are not used. |
| OD-04 / P1 | Preserve raw listing version and normalise employer/requisition, title, location, remote scope, employment type, salary currency/pay period, dates/date basis and canonical apply link. | First seen is not relabelled posted date; a salary interval without pay period does not become an annual amount by guessing. |
| OD-05 / P1 | Deduplicate employer+requisition/canonical URL first, then conservative content/title/location similarity; preserve lineage, variants and unmerge. | Same role on two sources merges with both links; similarly named distinct requisitions do not silently collapse. |
| OD-06 / P1 | Track posted/updated/first-seen/last-checked separately. Recheck shortlist before preparing a package. Closure requires explicit signal or configured repeated successful checks. | A source outage or single missing listing cannot close all jobs; closure basis is inspectable. |
| OD-07 / P1 | Rank after hard filters using evidenced fit, preferences, freshness, confidence and readiness with reasons and unmet must-haves. | A lesson may improve readiness but never upgrades a work-experience match; a keyword cannot bypass location exclusion. |
| OD-08 / P1 | Perform deterministic filtering and cached retrieval before bounded model scoring of a shortlist. Expose source/compute cost and query limits. | A failed model rank preserves fetched results and deterministic ordering with a degraded-state label. |
| OD-09 / P1 | Schedules run only while the local system is awake. Show missed runs; use bounded deduplicated catch-up and in-app reminders initially. | Restart after a week cannot replay an unlimited backlog or issue duplicate notifications/applications. |
| OD-10 / P1 | Use permitted HTTP extraction/manual import as fallback; crawlers require explicit enablement after review. Bound pages, retries, rate and redirects. | Login, CAPTCHA or blocked site produces a blocked state/paste option, not stealth/proxy escalation. |
| OD-11 / P2 | Add other boards/imported alerts only with stated access/licence/reliability limits. JobSpy/Firecrawl/MCP are optional, not baseline dependencies. | A connector is not advertised available because a README lists support; enabled integration must pass its connector acceptance suite. |

### 10.1 Source selection and trade-off

Native public ATS reads are the recommended initial source. They are company-specific and need board identifiers; this is a deliberate coverage limit, not a universal job-search engine. Crawl4AI is a candidate permitted-page fallback, not a required service. Firecrawl is an alternative subject to AGPL and hosted/self-hosted feature review. LinkedIn scraping and access-control circumvention are excluded. Public visibility and robots allowance alone do not establish permission to scrape or republish. Detailed public-source evidence and limitations are in [the research memo](research/job-discovery.md).

## 11. Learning intake and grounded walkthrough requirements

**User goal:** understand what the teacher did, connect it to supplied code, revisit it clearly and identify what is still unclear. **Inputs:** authorised transcript/Markdown/text, selected code files, session metadata, optional screenshots supplied later and explicit external references. **Outputs:** immutable source spans, cited steps/diagrams, tutor answers and portable refresher. **Screens:** S08–S09. **Handoff:** reviewed concepts and assessments enter S10/S11; no automatic career mutation. **Dependency:** OP ingestion safety/permissions, retrieval and configured tutor provider.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| LI-01 / P1 | Group supplied transcript, notes and selected code under course/session with source hashes, line anchors, date, language, speaker/time labels if present and code version if known. | Missing timestamps/commit remain unknown; reimporting changed code creates a new source version and flags dependent mappings. |
| LI-02 / P1 | Initial intake accepts text/Markdown and explicitly selected text code files. Never execute, install dependencies, follow symlinks or render active content. Archive/OCR intake is later and separately gated. | Uploaded scripts are analysed as text only; path traversal, unsupported types, binaries, secrets and oversize fixtures are rejected/quarantined with reason. |
| LI-03 / P1 | Show an ingestion summary of files accepted/rejected, detected topics, missing referenced artifacts and permissions before generation. | User can deselect a file and see that it is excluded from retrieval and egress; a partial parse is not labelled complete. |
| LI-04 / P1 | Build a walkthrough with objective, prerequisites, sequence of teacher steps, referenced files/functions, explanation, diagrams, examples, takeaways, corrections and unresolved questions. | Each material source-dependent step has transcript/code references or is explicitly labelled an educational addition/inference. |
| LI-05 / P1 | Use provenance labels Stated, Observed in source, Inferred and Unresolved. Verify quoted source text mechanically; evaluate interpretation separately. | A valid quote paired with an unsupported conclusion still fails the semantic-support fixture. |
| LI-06 / P1 | Resolve “here/this part” using neighbouring transcript, symbols, file/version and candidate spans. Show multiple candidates when ambiguous and request a missing snippet/screenshot where useful. | If no supplied source identifies a screen action, output stays unresolved; the product does not invent an observed click or teacher intention. |
| LI-07 / P1 | Distinguish static source behaviour from observed execution. Version mismatch reduces confidence; statements about runtime output require supplied runtime evidence. | “The function can retry” from source is not reported as “the teacher observed three retries”; production-ready status is never inferred from a lesson. |
| LI-08 / P1 | Provide quick refresher, beginner, program/product and deep technical modes. Explain required syntax while retaining architecture/purpose/failure context. | Switching modes preserves source identity and uncertainty; simpler language does not remove caveats or create a stronger claim. |
| LI-09 / P1 | Generate source-linked Mermaid component/sequence/data-flow diagrams and annotated excerpts. Mark conceptual/uncertain edges; render safely with size limits. | Clicking a source-backed node/step opens the right version/span; an inferred flow is not presented as captured runtime. |
| LI-10 / P1 | Tutor answers use selected permitted sessions/code and explicitly enabled external references. Separate teacher account, code observation and current external guidance. | An external best-practice correction is labelled added guidance, not silently substituted for what the teacher said. |
| LI-11 / P1 | Support bookmarks, glossary, questions, user corrections and pinned summaries. Regeneration creates a new output version and preserves user notes. | Refreshing an explanation cannot overwrite a personal correction without review; invalidated notes retain source history. |
| LI-12 / P1 | Export a Markdown study pack with session/source references, concepts, diagrams, examples, caveats, open questions and revision prompts under publication permissions. | A private work example used in tutoring is absent from the study pack unless independently allowed; no hidden metadata leakage. |

### 11.1 Walkthrough page anatomy and actions

S09 has a step list and explanation pane, with a source/code drawer rather than permanent crowded panels. A step displays **what happened, why, relevant code, confidence/provenance and what remains unknown**. Actions include Explain more simply, Show technical detail, Show source, Ask a question and Mark unclear. The user can compare transcript and code at the cited span. The refresher includes the actual lesson objective and important caveats, not just a generic topic summary.

### 11.2 Ambiguous-reference example

**Hypothetical transcript:** “Here we add a retry.” Supplied code has two retry helpers, with no timestamped screen capture. Correct output names both candidates, cites the transcript neighbourhood/code versions and states that the teacher's exact reference is unresolved. The tutor may explain each implementation as static source analysis. It must not select one with certainty, invent a runtime log, or use the ambiguous statement as the answer key for a factual quiz.

## 12. Concept graph, gap analysis and learning plan requirements

**User goal:** know which concepts I have encountered, can explain or can apply, and choose the next useful learning action. **Inputs:** lesson concepts, user goals, assessments, approved skill mappings, versioned JD/role references. **Outputs:** per-concept evidence, misconceptions, prerequisite links and a revisable plan. **Screen:** S10. **Handoff:** selected plan items enter Learning/Practice; assessed events may trigger Bridge proposals. **Dependency:** LI provenance and PQ attempt validity.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| LG-01 / P1 | Model concepts/subskills, prerequisites, sessions, examples, assessments and misconceptions with reviewed aliases. Support list/detail and optional graph. | Similar labels are not auto-equivalent; correcting an alias invalidates affected concept aggregation and plans. |
| LG-02 / P1 | Display exposure, self-report, assessed evidence and work use independently, with source, recency, hints, difficulty and uncertainty. | Reading a lesson increments exposure only; work use can be recorded while conceptual assessment remains not assessed. |
| LG-03 / P1 | Use interpretable stages: unknown, introduced, can explain, can apply/reason, can transfer, with criterion/evidence details and history. No global expertise/IQ label. | A stage can be traced to valid attempts and rubric; sparse or disputed evidence yields insufficient evidence rather than an impressive percentage. |
| LG-04 / P1 | Initial stage rules are conservative: exposure can establish introduced; a valid unhinted explanation supports can explain; an application scenario supports can apply; transfer requires a distinct novel scenario and later retrieval. Flag provisional evidence. | Hinted immediate repeats and revealed answers cannot advance independent-evidence counts; exact thresholds are versioned and reviewed before launch, not treated as psychometric validation. |
| LG-05 / P1 | Build demand views from selected JDs, vetted curricula and dated official references with sample counts/window and role depth. | Three sampled JDs are described as three signals, not “the industry standard”; source refresh does not erase old framework versions. |
| LG-06 / P1 | Prioritise prerequisite gaps, role importance, assessed uncertainty, user time and preference; explain each recommendation and allow overrides. | User can reduce a plan to the available weekly time; a missing experience requirement remains distinct from a learnable concept gap. |
| LG-07 / P1 | Track misconceptions with supporting attempt IDs, corrective explanation and retest status, without labelling the person. | “Confuses delivery retry with business idempotency” points to an answer and correction; no claim about innate ability or fatigue. |
| LG-08 / P1 | Use simple transparent spaced retrieval initially. Show due/overdue with manageable catch-up; allow snooze, pause and manual study. | Restart after inactivity proposes a bounded queue and does not mark an untested concept forgotten as fact. |
| LG-09 / P2 | BKT/IRT/advanced retention models require repeated tagged items, calibration and comparison with the simple baseline before adoption. | An algorithm name or borrowed mathematical model cannot substitute for observed calibration quality; uncertain estimates remain labelled. |

### 12.1 Plan item contract

Every item contains goal, concept/skill IDs, reason, source/framework version, prerequisite, proposed activity, estimated time labelled as estimate, success evidence, due/review policy and user status. The user can change order/time, skip or reject. A plan refresh creates a new proposal with a visible diff, not hidden reassignment of completed work.

## 13. Skill Bridge requirements

**User goal:** connect career direction with learning without confusing understanding, projects and employment. **Inputs:** confirmed JD requirements, approved career facts, skill mappings and valid assessment events. **Outputs:** gap-specific plan/profile proposals and dependent-state invalidation. **Screen:** S12 with links to S02/S04/S10. **Handoff:** approved plan proposals create plan versions; proposed career claims still pass CE review. **Dependency:** shared canonical Skill IDs and durable event lineage.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| BR-01 / P1 | Share Skill IDs and reviewed aliases while preserving evidence type, date, scope and uncertainty. Do not share a mutable “expert” flag. | A work-used skill and assessed concept can coexist with different strength/recency; neither overwrites the other. |
| BR-02 / P1 | Map JD requirement → skill → work/assessment evidence → gap classification → proposed next action. | Missing context asks a work question; articulation suggests work practice; knowledge suggests study; experience/eligibility limits are shown honestly. |
| BR-03 / P1 | Learning-to-career changes are proposals containing source evidence, exact wording, destination section, caveats and policy version. | Completing a course creates at most a learning note; demonstrated knowledge or a real personal project requires user-reviewed wording and scope. |
| BR-04 / P1 | Never automatically change employment, title, dates, impact, production experience or submitted artifacts from assessment success. | A passed quiz cannot introduce “implemented in production”; all career claim mutations use CE approval and disclosure gates. |
| BR-05 / P1 | Use versioned durable events and idempotent consumers for updates and proposals. Store dependency lineage; relevant revocation/mapping changes flag stale outputs. | Replaying `assessment_recorded` creates no duplicate proposal; replaying a revoked fact cannot reapprove it. |
| BR-06 / P1 | Avoid circular evidence amplification and permission leakage across graphs, tutoring and exports. | A resume derived from Fact A cannot independently corroborate Fact A; private work examples do not enter a public learning pack. |
| BR-07 / P1 | Show proposal diff and accept/reject/defer/stale status; record actor/time. Acceptance cannot bypass source-evidence approval. | Accepting a plan proposal updates the plan; accepting a factual proposal stages/reviews the exact claim and cannot silently mark conflicting evidence resolved. |

### 13.1 Evidence-type permission matrix

| Evidence event | Allowed default effect | Forbidden automatic effect |
|---|---|---|
| Lesson read/completed | Exposure record, refresher and practice suggestion | Expertise, work experience or implementation claim |
| Concept explanation assessed | Concept-specific assessment and possible working-knowledge proposal | Employment/production ownership |
| Real personal project reviewed | Project-scoped proposal with true environment and contribution | Reclassification as employer production delivery |
| Work interview answer adds detail | Proposed work fact and disclosure question | Approved outcome merely because answer was confident |
| Fact revoked | Stale flags and reevaluation tasks | Silent deletion/rewrite of historical submitted files |

## 14. Practice and adaptive feedback requirements

**User goal:** explain real work and reason about systems/code for a target role, with useful feedback. **Inputs:** selected job/role, permitted work/lesson sources, goals, available time and valid prior attempts. **Outputs:** versioned questions/rubrics, attempts, cited feedback, concept evidence and next actions. **Screen:** S11. **Handoff:** attempts update LG projections; new work details go to BR/CE as proposals. **Dependency:** source permission, valid question keys and fallible-grading safeguards.

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| PQ-01 / P1 | Provide work interview, concept check, production-code walkthrough and JD-targeted mixed modes. Show source/goal and expected task before starting. | A work interview uses the selected approved work, not invented accomplishments or unrelated generic stories. |
| PQ-02 / P1 | TPM/product defaults to explanation, request tracing, failure, security, deployment, metrics and trade-offs without required code writing. FDE coding is separate/optional until scope confirmed. | The user can complete a production-reasoning session without coding; this is not labelled proof of hands-on engineering readiness. |
| PQ-03 / P1 | Each item stores source/skill versions, role, difficulty, rubric, expected reasoning, acceptable alternatives, hints, reveal state and validity. | Another reviewer can reconstruct why an answer received feedback; model changes do not silently change old grades. |
| PQ-04 / P1 | Source-check generated items/answer keys. Inferred/unresolved lesson content cannot be quizzed as established fact; hypothetical reasoning is explicitly labelled. | An unseen screen action cannot become the “correct” answer; ambiguous or unsupported items are excluded from mastery. |
| PQ-05 / P1 | Grade correctness, causal reasoning, trade-offs, application and factual support, not verbosity, typing speed or English polish. Accommodate selected language/format. | Concise/non-polished but substantively correct answers are not penalised as low intelligence; no IQ/personality output in prompts/reports/exports. |
| PQ-06 / P1 | Allow clarification, “I don't know”, hints, reveal, pause and grading challenge. Feedback cites sources and identifies the next useful action. | An interrupted attempt resumes without being graded as a failure; a disputed grade is excluded pending review and history remains visible. |
| PQ-07 / P1 | Track hints/reveals/repeats and distinguish practice from independent assessment. Adapt within a versioned transparent policy. | Revealing then repeating the answer cannot advance independent mastery; subsequent retest uses a genuinely distinct item where feasible. |
| PQ-08 / P1 | Schedule delayed retrieval around availability, errors, prerequisites and user overrides. Summarise evidence, uncertainty and a manageable queue after a session. | No endless backlog or fabricated precision; model/budget failure preserves the answer and allows retry without duplicate attempt effects. |
| PQ-09 / P1 | New work details captured during practice create source-linked CE proposals with attribution/disclosure review. | Confident delivery is never independent proof that a business outcome occurred; proposed details stay out of released resumes until approved. |

### 14.1 Example production-reasoning session

**Hypothetical prompt:** “The supplied consumer retries a failed request. What happens if the response is lost after the downstream write succeeds? Explain where idempotency belongs, what you would monitor and how you would roll out a change.” Expected feedback examines duplicate side effects, idempotency scope, observability, retry bounds and rollout safeguards against the cited code/architecture. Multiple sound designs are acceptable. The rubric does not require typing a full service for a Technical Program Manager session.

## 15. Shared data, permissions and operational requirements

### 15.1 Authoritative record contracts

Every owned record MUST have a stable ID, owner/access scope, version and timestamps. A reference to evidence MUST resolve to an exact version, not just the latest mutable object. This table describes product contracts, not a final SQL schema.

| Record | Minimum meaningful content | Consumers |
|---|---|---|
| SourceArtifact / SourceSpan | Original hash, type, file/URL, version, line/time anchors, language, authorised excerpt and processing/publication permissions | CE, JD, LI, PQ, audit |
| Employment / Work / FactClaim / Metric | Official identity, context, contribution/mechanism, typed metric context, source basis, approval/conflict state, public wording | JD matching, RS, work practice |
| Skill / Alias / RoleFramework | Canonical ID, reviewed aliases/prerequisites, role depth, source/version/date | Both graphs, OD/JD, plans |
| SearchIntent / JobSource / Opportunity / JobSnapshot / Requirement | Constraints, capabilities/access state, raw lineage, freshness basis, immutable text and atomic requirements | OD, fit, RS, application |
| EvidenceMatch / Evaluation | Requirement/evidence versions, category, limitations, rubric/model/prompt version and validity | S04, ranking, questions |
| ResumeDocument / Revision / Decision | Stable sections/items, complete actual texts, selected values, evidence, decisions, snapshot refs and approval | Compare, render, history |
| ExportArtifact / Application | Artifact/revision/template/render hashes, validation, target job, user-confirmed stage/history | Download, tracker, interview |
| LearningSession / LessonStep / ConceptEvidence | Source versions, provenance-labelled steps, concepts, notes, exposure/assessment and uncertainty | Tutor, refresher, plan, practice |
| Question / Attempt / MasteryProjection | Source/rubric versions, expected reasoning, response/feedback, hints/reveal/dispute and derived stage | Practice, due queue, bridge |
| BridgeProposal / Event / Audit / Task / ProviderUsage | Origin/dependencies, exact proposed change, policy/actor, idempotency, task lease/retry/cancel and budget/usage | Approvals, invalidation, recovery |

Two graph projections share Skill IDs but not approval or mastery flags. SQLite is the transactional source for structured records/tasks/events. Persistent files hold originals and exports. NetworkX and full-text indexes can be rebuilt. Embeddings, if later justified, inherit permissions/deletion and never replace source evidence.

### 15.2 Permission and provenance rules

Approval, evidence basis, processing permission and publication permission are independent. A private fact can be user-approved yet forbidden for export. A public JD can be externally processable but cannot establish candidate experience.

| Dimension | Values / behaviour |
|---|---|
| Claim approval | Proposed, needs clarification, user-approved, disputed, rejected, superseded, revoked |
| Evidence basis | User assertion, source-attached, independently corroborated only when actually applicable |
| Processing | Local-only by default; explicitly allowed external provider/data scope if authorised |
| Publication | Not allowed by default; permitted exact/sanitised wording or explicit prohibited classification |
| Learning provenance | Stated, Observed in source, Inferred, Unresolved; educational additions labelled separately |

Permission classification MUST precede external extraction. Sending a local-only document to an external model to decide whether it is private would already violate the rule. Derived content inherits the strictest relevant restrictions unless an explicit sanitised public variant is reviewed. That variant may be released only in its allowed context; private source text must not leak through PDF comments, attachments, logs or study-pack metadata. Revocation is checked when a queued task actually runs, not only when queued.

### 15.3 Operations and trust requirements

| ID / priority | Required behaviour | Acceptance criterion |
|---|---|---|
| OP-01 / P0 | Reproducible locked multi-stage React/Python image build; fail if production frontend is missing. Default host publish is `127.0.0.1:8000:8000`; no worker/DB/renderer host port. | Clean build from tracked source needs no ignored host assets; fresh deployment serves current UI and only loopback is published. |
| OP-02 / P0 | Explicit owner bootstrap, public signup disabled, authenticated sessions, owner checks on records/files/tasks, mutation CSRF/origin protection and secure configuration. | Another user/session cannot read files, queue tasks or approve records by guessing IDs; bootstrap cannot be won by an unintended first visitor. |
| OP-03 / P0 | Persist database/uploads/exports across replacement; encryption keys are provisioned separately, protected and recoverable through the approved backup procedure. | Fresh-instance restore recovers actual data and required keys; logs/backups do not expose plaintext keys by default. |
| OP-04 / P0 | Use atomic revisions, versioned migrations, short SQLite write transactions, WAL/busy handling, local disk and explicit web/worker ownership. | Crash/concurrency fixtures lose no committed approvals; request-local model/owner context is explicitly resolved by the worker. |
| OP-05 / P0 | Persist queued/running/awaiting-input/succeeded/failed/cancelled/partial tasks with lease, bounded retry, checkpoints and actionable stage/error.  | Restart recovers leased work without duplicate approvals/artifacts; leaving a tab does not lose task status. |
| OP-06 / P0 | No outbound model tasks until explicit provider/data consent and budget. No hidden server-key fallback or host CLI credentials. Validate structured model output. | Missing/invalid model config fails closed; local-only content is absent from captured egress fixture; malformed output creates no partial approved records. |
| OP-07 / P0 | Check/reserve budgets before paid calls, expose usage/caps/cost uncertainty, use rate/concurrency limits and cancellation. Estimates are labelled and task caps apply. | At exhausted cap no next paid call starts; already-running uncertain-cost usage is reported honestly; cancel never reports a call as unbilled without evidence. |
| OP-08 / P0 | Treat JD/transcript/code as untrusted data; isolate render/fetch/parser capabilities, sanitise active content and prevent prompt/tool escalation. | Injection content cannot call shell, change permission, approve facts, exfiltrate secrets or execute uploads. |
| OP-09 / P0 then extend | No raw resumes/transcripts/answers in normal logs. Support audit history, explicit redacted debug, retention, portable export and confirmed deletion with derived-index invalidation and backup caveats. | Trace IDs explain a task without content leakage; deletion reports retained backup scope rather than claiming immediate erasure from immutable backups. |
| OP-10 / P0 then extend | Backup/restore and migration/rollback are tested before use with valuable data. Legacy missing approval is unreviewed; absent AI text is needs resolution. | Legacy `ai-N` without persisted text is never silently replaced/approved; ambiguous account ownership is quarantined, not guessed. |
| OP-11 / P0 then extend | Local runtime is non-root, minimal writable mounts, no Docker socket/host-home access, limits/timeouts and health/readiness. | Container cannot access host credentials or arbitrary local files; a failed renderer/worker shows degraded readiness. |
| OP-12 / P0 then extend | Keyboard/focus/contrast/text labels, readable layouts, source navigation, mobile tabs and recoverable user errors are tested for each shipped module. | Primary end-to-end path works without mouse; save/approval/assessment state is not communicated by colour alone. |
| OP-13 / P1 | Durable domain events commit with the originating state and consumers are idempotent. Access/permission is rechecked before each derived output. | Consumer replay cannot duplicate proposals or revive revoked facts; event payload contains IDs/versions rather than unrestricted source bodies. |
| OP-14 / P2 | Any MCP interface authenticates, binds locally, exposes narrow typed read/draft/plan tools and calls the same permission/approval services. | No generic shell, direct fact-approval bypass or auto-apply tool; enabling it requires a concrete consumer and separate approval. |

### 15.4 Proposed quantitative operating envelope

These are **planning assumptions, not measured current capability**. Proposed baseline: one active owner, 8 logical CPU cores, 16 GB RAM, SSD and no GPU, with explicit remote inference for permitted content. Fixture scale: 500 work records, 5,000 claims, 20,000 opportunities, 100 learning sessions, including one 60,000-word transcript plus selected code. Phase 0 must confirm actual hardware, corpus and budget before committing to these values.

| Measure | Proposed gate and measurement boundary |
|---|---|
| Warm non-model read API | p95 ≤ 500 ms on fixed local fixture/load; exclude external/model time |
| Durable background-task acknowledgement | ≤ 1 second; task persisted before acknowledgement |
| Normal two-page editing preview | p95 ≤ 500 ms excluding authoritative PDF generation |
| Warm two-page PDF generation | p95 ≤ 10 seconds; record cold startup separately |
| Cached non-model evidence retrieval | p95 ≤ 1 second |
| Model/crawl/large-session latency | Benchmark by task and source; stage/timeouts required, no invented universal SLA |
| Durability | Zero committed approval/revision loss in agreed crash/restart fixtures |
| Backup | Proposed daily while running; show last successful backup and missed periods |
| Restore | Proposed ≤ 30 minutes on baseline fixture with keys available; actual drill required |
| Resource cost | Establish CPU/memory/disk and provider usage baseline before setting committed caps |

Initial proposed upload envelope: `.md`/`.txt` and allowlisted text code files, at most **10 MiB per file, 100 files and 50 MiB per session**; archives, binaries and active documents are off. These limits are unverified planning defaults: phase 0 must validate resource fit, and implementation must enforce reviewed bounds while streaming and detect content/type mismatches. They are not claims about current app enforcement. Large valid inputs may be chunked with stable source anchors and resumable task stages. Password-protected/scanned PDFs are not supported in initial intake.

SQLite is not placed on a network share; browser, API and worker do not hold a transaction open across model or crawl calls. No cloud-availability SLA is implied: a sleeping computer cannot discover roles or send reminders.

## 16. Failure handling, recovery and security review

| Failure / risk | User-visible behaviour | Recovery / required gate |
|---|---|---|
| Provider timeout, invalid output or unavailable model | Task failed/partial at real stage, old data preserved | Bounded retry with same input version; schema validation before commit |
| Budget unknown/exhausted | Pending approval/limit message with usage uncertainty | No unbounded fallback to another account/provider; explicit reconfiguration |
| URL blocked, source offline or stale job | Blocked/coverage gap/last successful timestamp | Paste/manual import or later permitted retry; not “no jobs” or closed |
| Save interruption or two-tab conflict | Unsaved/conflict banner with last committed version | Retry/compare/merge; no silent last-writer overwrite |
| Facts revoked or wrong source version | Affected output stale, exact dependency shown | Reevaluate/reapprove new use; historical application unchanged |
| Ambiguous teacher reference / missing code | Candidates and unresolved badge | Request permitted snippet/version; do not hallucinate screen state |
| Unsupported language/file | Explicit unsupported/partial classification | Manual text import or a separately tested parser; no fabricated understanding |
| Renderer crash/page overflow | No released artifact; page/validation issue shown | Cut/reflow or fix renderer; no clipping/undersized text workaround |
| Corrupt legacy choice or ownership | Quarantined/needs resolution with preserved original | User resolves text/account; no invented alternatives or guessed owner |
| Worker crash/lease expiry | Task recoverable with stage and attempt history | Idempotent lease recovery; check versions/permissions/budget again |
| Backup/key missing or storage full | Degraded readiness and actionable warning | Stop unsafe writes/releases, restore tested backup and keys |
| Prompt injection, SSRF or hostile upload | Rejected/quarantined input or safe data-only handling | No tool/permission escalation; security negative fixtures must pass |
| Disputed quiz grade | Attempt marked disputed; mastery effect suspended | Source/rubric review or replacement item, preserving history |
| Cancellation after call starts | Cancel-requested with already-started usage noted | Stop future stages/calls; do not claim rollback of provider billing |

### 16.1 Local privacy and corporate-device boundary

Running a personal repository/container on a managed device does not authorise processing employer confidential data, using external models or publishing code. Relevant policy/data approvals remain an implementation gate. Git Credential Manager guidance did not establish that permission. No GitHub login, push, internal connector or live account action is part of this document revision.

The inherited app's configured Anthropic integration can transmit resume/work/JD content off the machine. The target must make that boundary explicit and disabled until configured. Local models are optional and unverified on this hardware; they are not promised as equivalent substitutes. The product must not mount host Claude CLI credentials/subscriptions by default.

### 16.2 Security acceptance scope

Security review covers record/task ownership, session/bootstrap, cookie/origin/CSRF settings, spending authorisation, egress permissions/revocation, logging/secrets/key handling, malicious URL redirects/DNS, active content, renderer isolation, path/symlink/archive abuse and prompt injection. Static concerns in the earlier repository review are not claimed demonstrated exploits. Release evidence must distinguish static review, automated negative cases and actual runtime tests.

## 17. Metrics, evaluation and traceability

### 17.1 Success and guardrail measures

Measure locally by default and only with consent. Definitions must name corpus/window and denominator; no personal baseline has yet been established.

| Measure | Definition / interpretation | Gate or use |
|---|---|---|
| Time to approved package | Active user time from confirmed JD to released package, excluding paused waiting separately | Compare to a measured baseline; no invented percentage improvement |
| Save/reload fidelity | Exact saved values restored across agreed choice/custom/conflict fixtures | 100% on release fixtures |
| Released claim traceability | Released material claims linked to valid approved permitted evidence versions / all released material claims | 100% on release fixtures; not proof of external truth |
| Severe fabrication/disclosure | Unsupported material ownership/metric/employment or forbidden disclosure in held-out fixture outputs | Zero on agreed release fixtures, explicitly fixture-scoped |
| PDF release fidelity | Preview/download artifact identity, content parity and visual no-clipping/page-cap checks | All agreed template/language fixtures pass |
| Discovery usefulness | Relevant unique results among first 20 for fixed queries/companies/window, plus stale/duplicate/unknown rates | Establish baseline and source coverage before claiming improvement |
| Lesson grounding | Correct source/version/span plus semantic support; unresolved-reference abstention measured separately | Human-labelled baseline and reviewed thresholds before learning release |
| Assessment quality | Criterion-level agreement with human rubric, valid-item rate, dispute rate and delayed retrieval performance | Baseline before advanced mastery claims; audit disagreement |
| Reliability/cost | Durable task success, retry/cancel outcomes, usage per useful package/session, restore drill | Meet agreed operating envelope or explicitly revise before release |

Do not optimise for accepted edit count, time spent, flattery or inflated fit/mastery scores. Interview outcomes can be tracked, but a small personal sample does not establish causal product impact.

### 17.2 Evaluation protocol

1. Version deterministic fixtures for persistence, approval, owner/permission isolation, migration, dedup, task replay and document content/layout.
2. Curate authorised examples with incomplete/conflicting facts, deceptive metric conversions, different contribution levels, ambiguous references, code/version mismatch, prompt injection and non-polished/multilingual answers.
3. Keep development examples separate from consented held-out review. Record model/prompt/rubric/provider versions and costs. Fixtures are not currently created or run merely because the plan lists them.
4. Check quote existence and interpretation separately. A real citation to the wrong source span or unsupported conclusion is a failure.
5. Separate unit/API/frontend/container/PDF/connector/model evaluations. Browser tests exercise actual application helpers and flows; mocks do not establish model quality.
6. Report pass/fail/skip with reason and artifacts. Safety fixture success cannot guarantee universal truthfulness, security or learning validity.

### 17.3 Legacy acceptance mapping and release coverage

The stable A01–A24 scenarios are expanded in [DELIVERY-PLAN.md](DELIVERY-PLAN.md); this table maps those retained scenarios to the rewritten functional families. The companion proposes A25–A38 as supplementary cases, not a replacement. Its per-requirement table identifies uncovered IDs as documentation gaps until mapped to a concrete acceptance test or explicit review evidence. No uncovered requirement may be silently declared verified at release. Cross-cutting A18–A21 and A23 cases apply to a domain only when that domain is enabled; references to P1 modules here do not move them into phase 1. The phase-1 subset still covers the P0 data and operations paths.

| Acceptance ID / concern | Requirement references | Screens / phase introduced |
|---|---|---|
| A01 Clean build/first run | OP-01, OP-02, OP-11 | S01/S13, phase 1 |
| A02 Replace/restore | OP-03, OP-10 | S13, phase 1 |
| A03 JD paste/public URL | JD-01–JD-04 | S04, phase 1 |
| A04 Role lenses | CE-05, JD-05–JD-08 | S02/S04/S05, phase 1 |
| A05 Save/reload all choices | RS-01, RS-03–RS-05, OP-10 | S05, phase 1 |
| A06 Concurrency/interruption/undo | RS-05, OP-04 | S05/S06, phase 1 |
| A07 Adversarial factual edits | CE-04–CE-08, JD-09, RS-02, RS-06 | S02/S05, phase 1 |
| A08 Approval/export | CE-02, CE-07, RS-06, RS-10–RS-12 | S06, phase 1 |
| A09 PDF parity | RS-08–RS-11 | S06, phase 1 |
| A10 Application state | AP-01–AP-03 | S07, phase 1 |
| A11 Source duplicates/failure | OD-01, OD-04–OD-06 | S03, phase 2 |
| A12 Ranking/constraints | OD-02, OD-07–OD-08 | S03/S04, phase 2 |
| A13 Ambiguous teacher reference | LI-05–LI-07 | S08/S09, phase 3 |
| A14 Cited lesson/diagram | LI-04–LI-10 | S09, phase 3 |
| A15 Mastery honesty | LG-02–LG-04, PQ-04–PQ-07 | S10/S11, phase 3 |
| A16 Graph bridge | BR-01–BR-07, CE-10 | S12/S02, phase 4 |
| A17 Work/code quiz | PQ-01–PQ-09 | S11, phase 3 basic / phase 4 full |
| A18 Security/privacy | CE-07, JD-02/JD-09, LI-02, OP-02/OP-06/OP-08/OP-11 | Every shipped screen, phase 1 onward |
| A19 Failure/cancel/budget | OP-04–OP-07, OD-09 | S01/S13 and task screens, phase 1 onward |
| A20 Revocation/version change | CE-08, JD-04, RS-12, BR-05, OP-13 | Affected screens, phase 1 onward; bridge extension phase 4 |
| A21 Upload abuse/source parsing | LI-01–LI-03, OP-08 | S02 initial text phase 1; S08 phase 3 |
| A22 Legacy migration/rollback | RS-01/RS-04, OP-03/OP-10 | S02/S05/S13, phase 1 |
| A23 Performance/resource baseline | OP-01, OP-04–OP-07, section 15.4 | Every introduced module |
| A24 No IQ/ability inference | LG-02–LG-04/LG-07, PQ-05 | S09/S10/S11 and exports, phase 3 onward |

## 18. Delivery sequence and release decision

No delivery dates, staffing or effort estimates are committed. Phase 0 produces a measured plan and decision inputs. Each later phase is a usable slice and must satisfy inherited security/persistence gates.

| Phase | Deliverable | Exit evidence / cut line |
|---|---|---|
| 0. Confirm and measure | Policy/data scope, owner/product decisions, hardware/Docker inventory, current build/test baseline, benchmark and evaluation plan | Permission for actual system/code work; agreed sources/provider/budget; no login/push implied |
| 1. Trustworthy Resume Studio | CE + JD + RS P0, AP basic, OP foundation; initial program/product lenses | A01–A10, A18–A20, A22–A23 plus applicable text-intake A21, model-disabled denial A26.3 by default (A25–A27/A30 per enabled external-model module), export portability A33, P0 portion of A38 and accessibility A37; authorised JD-to-released-PDF walkthrough and restore drill |
| 2. Useful discovery | Configured Greenhouse/Lever/Ashby read adapters, intent, dedup/freshness/ranking, shortlist | A11–A12 plus inherited security/cost/performance and measured employer coverage, A28–A29; no auto-apply |
| 3. Grounded learning | Transcript/selected code, cited walkthrough/diagrams/refresher, concept evidence and basic concept practice | A13–A15, basic concept-practice A17, A18–A19, A21, A23–A24 and source-revocation checks; language/accommodation/code/gap-view A31/A34–A36, concept-item appeal A32.1 and human review of clear and ambiguous examples |
| 4. Integrated bridge and adaptive practice | BR, work/JD/code practice, delayed retrieval, review-gated profile/plan proposals | A16–A20, A23–A24 and inherited gates; no learning-to-experience leakage; full A17 and appeal A32/replay tests |
| 5. Hardening/optional expansion | Further sources/templates, measured optimisation; MCP/advanced assessment only if justified | Regression for all enabled A01–A38; explicit approved skip list and separate approval for new external/system exposure |

**Phase-1 release decision:** all required gates for the shipped configuration must be executed and documented. A paused/disabled model feature may remove only its model-specific test cases, not factual approval, permissions, persistence or URL-fetch safety. A severe defect or critical accessibility failure cannot be waived while the affected feature is enabled.

**First implementation slice recommendation:** one owner's reviewed career facts + a pasted JD + separate Technical Program Manager and Technical Product Manager lenses + a fully persisted review + an approved two-page PDF. It is a development slice, not phase-1 completion: safe URL intake, application linkage, restore/security/accessibility and migration gates are still required before calling phase 1 complete.

Basic learning assessment begins in phase 3 so the learning workspace is useful. Full cross-domain adaptive sessions and bridge proposals follow in phase 4. Complex mastery algorithms, large crawlers and MCP do not block the first product release.

### 18.1 Migration, rollout and rollback

- Inventory and back up database, graph/review JSON, files and keys before any migration; never print secrets.
- Apply versioned migrations with explicit ownership mapping. Ambiguous ownership and unavailable alternative text are quarantined. Preserve originals/hash and mark missing approval legacy-unreviewed.
- Import graph/review records to stable IDs only when unambiguous. Rebuild projections and compare counts, content, ownership and sample artifacts.
- Use feature flags for new modules/providers/sources. Enable for the owner with authorised fixtures before valuable content. Missing frontend assets fail startup rather than silently serving legacy UI.
- Restore/rollback is tested on a copy first. Schema rollback is not assumed safe; the plan must identify when restoration from a protected pre-upgrade backup is required.
- Preserve old submitted exports and app history. Documentation approval does not retire an existing workflow until the relevant acceptance checks pass.

### 18.2 Ownership and change control

Product owner approves scope/definitions and acceptable evidence; engineering owns implementation/migrations; quality owns test evidence; security/privacy reviewer owns risk review; the user owns factual confirmation and data/external-action permission. These are proposed responsibilities, all unassigned. The detailed RACI and workstream dependency plan live in [DELIVERY-PLAN.md](DELIVERY-PLAN.md).

A requirement change records ID/version, reason, affected screens/data/interfaces, migration/security/evaluation impact, phase and approver. A failed truth/disclosure/persistence gate blocks release; it is not silently reclassified as polish. A target may be revised only with explicit reason/evidence and approval, never retrospectively presented as having passed the earlier standard.

## 19. Decisions, assumptions and dependencies

These are decisions to close **before the relevant implementation**, not requests that block reading this proposal. Proposed defaults are not user approvals.

| ID | Decision / assumption | Proposed default | Required by / impact if unresolved |
|---|---|---|---|
| D01 | FDE meaning and hands-on goal | Forward Deployed Engineer, provisional; no engineering readiness claim | Dedicated FDE rubric; keep lens unsupported/provisional until confirmed |
| D02 | Managed-device/Aki use, data permissions and publication | No corporate confidential data, no login/push | Phase 0; no system/account/external-data activity |
| D03 | Docker/WSL availability and hardware | Verify read-only first, no installation without confirmation | Phase 0; operating envelope cannot be committed |
| D04 | Model provider/egress/budget | Disabled until explicit provider, data scope and cap selected | Any external model task; manual local operations remain usable |
| D05 | Master resume, template, page size/cap | One conservative A4/two-page template, proposed | Phase 1 acceptance; no earlier resume artifact auto-imported |
| D06 | Target geography, seniority, salary and authorisation | Unknown fields stay unknown; user-defined hard filters | Phase 2 meaningful discovery; no assumed global remote eligibility |
| D07 | Initial employer/ATS board list and terms review | User-supplied companies, native public read APIs | Phase 2 coverage; no claim of whole-market search |
| D08 | Authorised career and learning fixtures | Explicitly selected/sanitised work and transcript+matching code | Each phase's real examples/evaluation; no assumed course/employer rights |
| D09 | Scheduling and notifications | In-app, bounded catch-up, runs only while awake | Discovery/practice; email/Slack requires separate design/approval |
| D10 | Key protection, backup destination/retention | Protected separate key, encrypted authorised backup, tested restore | Before valuable data/migrations; exact OS/runtime mechanism in design review |
| D11 | Lesson/assessment quality thresholds and languages | Human-labelled baseline, explicit supported-language scope | Phase 3/4; no uncalibrated mastery/readiness claims |
| D12 | Optional crawler/MCP/local model | Off; require a measured need, terms/security review and approval | P2; no dependency installation implied |

### 19.1 Key risks and mitigation owners

| Risk | Consequence | Proposed mitigation / owner role |
|---|---|---|
| Foundation defect persists | Saved/printed resume differs from approved decision | P0 save/reload and exact artifact gates; engineering/quality |
| Evidence or semantic check misses inflation | Misleading candidate claim | Typed facts, user approval, adversarial fixtures and visible uncertainty; product/quality |
| Private content leaves local runtime | Disclosure/policy breach | Default-deny processing/publication and execution-time checks; security/engineering |
| Discovery coverage is oversold | User misses roles or acts on stale jobs | Source health, company coverage, freshness/closure basis; product |
| Lesson reconstruction is overconfident | User learns an invented explanation | Provenance, citations and abstention fixtures; learning quality owner |
| Sparse quizzes imply mastery | False readiness and poor plan | Evidence dimensions, provisional stages, delayed distinct items and appeals; product/quality |
| Too many tools expand operations | Local system becomes fragile/expensive | Modular app, native adapters, optional integrations after benchmarks; technical lead |
| Hardware/rights/provider remain unknown | Invalid estimate or blocked build | Phase-0 spikes and explicit decision log; program owner |

## 20. References, alternatives and document completion

### 20.1 Research-backed technology choices

Public documentation/README/LICENSE review informs these choices; no candidate project was installed, cloned, benchmarked or validated at runtime by this planning work. Licence notes are not legal advice. The two research memos retain source-specific evidence and limitations.

- **Use native public ATS reads first.** Greenhouse Job Board API [[1]](https://developers.greenhouse.io/job-board.html), Lever Postings API [[2]](https://github.com/lever/postings-api/blob/master/README.md) and Ashby public postings [[3]](https://developers.ashbyhq.com/docs/public-job-posting-api) document employer-board reads. They are not unrestricted global search or a user-authorised auto-apply mechanism.
- **Keep crawling optional.** Crawl4AI's Apache-2.0/Docker documentation makes it a candidate permitted-page fallback [[4]](https://github.com/unclecode/crawl4ai). Firecrawl is an alternative with AGPL-3.0 main repo and separate self-host/cloud limits to review [[5]](https://github.com/firecrawl/firecrawl). JobSpy is MIT and a potential opt-in library; access terms/blocking/current reliability remain unverified [[6]](https://github.com/speedyapply/JobSpy).
- **Borrow learning patterns, not whole products.** Open Notebook offers cited-source note patterns [[7]](https://github.com/lfnovo/open-notebook); OATutor offers question/skill/hint patterns with separate content licensing [[8]](https://github.com/CAHLR/OATutor); OpenTutor documents local quizzes/spaced repetition and experimental graph work [[9]](https://github.com/zijinz456/OpenTutor). Their documented default authentication/experimental limits must not be copied uncritically.
- **Do not add a tracing platform by default.** Langfuse is a later evaluation option, with mixed licensing across enterprise directories and prompt-data exposure to review [[10]](https://github.com/langfuse/langfuse). Minimal local metadata/audit is sufficient initially.
- **Retain the inspected application baseline** rather than a wholesale rewrite [[11]](https://github.com/aru911-gethu/ResumeReview/tree/77869592dd01686e966a888621b35ca8ae57fe0c). Structured resume export patterns from Reactive Resume remain research inspiration, not a selected dependency; canonical URL/technical fit need recheck in the research memo.

No option is called best-in-class without a same-corpus comparison of relevance, grounding, access/licence, freshness, cost and operations. An open-source licence does not grant access to a job board or rights over course/employer data.

### 20.2 Definition of ready for implementation planning

The specification can enter implementation planning when the owner has reviewed the P0 cut line, relevant decisions D01–D12 are assigned, authorised fixtures/benchmarks are identified, technical/quality/security roles are named and the phase-0 work is separately permitted. Ready for planning is not ready for release. Only executed evidence for the relevant release gates establishes release readiness.

**Document state:** detailed proposal with preserved prior draft and linked design/delivery companions. All functionality, thresholds, fixture counts and milestones remain proposed unless specifically identified as inspected existing behaviour. No build, deployment, live-model/connector evaluation, account access, authentication, push or application implementation was performed by producing this specification.
