# Forge: North Star PRD

**Career workbench: Résumé · GraphTutor · Practice**

| | |
|---|---|
| Owner | Arun |
| Version | 1.0 draft, 2026-12-05 |
| Status | For review. Items marked **[Default]** are recommendations awaiting the owner's decision. |
| Priorities | **P0 Résumé** · **P1 GraphTutor** · **P2 Practice** |
| Source code | `forge_resume` (P0), `graphtutor` (P1), new practice module (P2) |

---

## 1. Vision

One app, opened from Arun's website, that takes a person from *"here is my résumé and the role I want"* to an
honest, tailored PDF for the best-fitting jobs of the last 15 days. It shows what each job needs that the
person does not yet show, lets the person choose what to learn, and teaches it at their level on a graph of
what they know. It tests the learning with realistic code-review practice, and feeds what the person has
proven back into the résumé.

**Agents do the work between decisions; the person makes every decision.**

### 1.1 Goals
1. Cut the time from "open the app" to "reviewed, release-ready PDFs for the top roles" to minutes, with one
   button.
2. Every résumé line is traceable to the person's own work, and nothing is invented.
3. Turn job gaps into a learning path the person chooses, and turn proven learning back into résumé strength.
4. Keep AI cost visible and under the person's control.

### 1.2 Non-goals (for now)
- Auto-applying to jobs (moved to a later phase, with confirmation for each application).
- Scraping sites without an official API, or logging in to LinkedIn or job boards through scripts.
- Hiring-probability scores, ATS scores or "readiness %".

---

## 2. Users and positioning

| Stage | User | Notes |
|---|---|---|
| Now | Arun (single owner) | Technical program manager in India, AI/LLM programs |
| Next **[Default]** | Invited users, each with their own private data and own AI key | Micro-SaaS: accounts, data separation, billing later |

**Positioning:** a career workbench (find, tailor, learn, practise, prove). Not a job board, not an
auto-apply bot.

---

## 3. Product shape

```
                         Website (portfolio, demos)
                                   |
       +---------------------------+---------------------------+-----------------+
       |                           |                           |                 |
  P0 Résumé  (/)            P1 GraphTutor (/learn)      P2 Practice (/practice)   Demo (/demo)
  forge_resume repo         graphtutor repo             new module               portfolio pages
       |                           |                           |
       |  gaps the person chose -->|  concepts learned ------->|
       |<---- proven skills (only after the person validates) -+
```

- **[Default]** Separate repositories, **one deployment** (Docker), one address, **one sign-in**.
- Each module works on its own; the links between them are small, explicit hand-offs.

---

## 4. The loop (how the modules talk to each other)

```
 Jobs ──► Résumé review ──► Gaps (person picks: learn / skip / already true)
   ▲                                   │
   │                                   ▼
 Interview ◄── Better résumé ◄── Proven skills ◄── Practice ◄── GraphTutor
 (prep, mock)   (career graph)   (person validates)   (code review)   (teach + quiz)
```

| Crossing | Who decides | What moves |
|---|---|---|
| Jobs → Résumé | Agent ranks; the person picks the top roles **[Default: agent auto-prepares top 5]** | Roles |
| Résumé → Gaps | Agent lists the gaps | "Missing for this role", "need to learn", "improves any role" |
| Gaps → GraphTutor | **The person** marks learn / skip / already true | Learn items only |
| GraphTutor → Practice | GraphTutor proposes; the person starts | Concepts |
| Practice → GraphTutor | Agent | Weak concepts to re-teach |
| Practice / GraphTutor → Résumé | **The person validates** | A proven skill, as a staged, private fact |

---

## 5. P0 — Résumé (forge_resume)

### 5.1 User story
*"I give my résumé (or press one button). The app finds the best-fitting jobs of the last 15 days for my
chosen role, prepares a tailored résumé for each of the top ones, I tweak, press Finalize, and get a PDF to
send."*

### 5.2 Flow
1. **Start.** The person uploads a résumé (PDF, DOCX or pasted text) **[Default]**, or uses a master résumé
   already in the app. An uploaded résumé becomes a master résumé. Its claims become staged facts the person
   confirms.
2. **Pick the role.** A lens (for example, Technical Program Manager) and hard constraints (location, pay floor,
   employers to skip).
3. **One button: "Find and prepare".**
   - Check every registered, terms-acknowledged job source once (minimum interval applies).
   - Keep listings from the **last 15 days**; deduplicate; apply hard constraints; rank in a fixed,
     explainable order.
   - Take the **top N (default 5)**. For each, the **job agent** reads the JD's requirements, suggests the fit,
     starts a draft from the master résumé, tailors it to the fit, checks every AI line against the person's
     facts, and renders a candidate PDF.
4. **Person's checkpoints for each role:** confirm the requirements → accept or correct the fit → pick the
   wording line by line (see "why this line") → **Finalize**: approve the PDF.
5. **Share.** Download the released PDF, open the employer page and record the application.
6. **Later:** shortlisted → interview pack and mock interview (exists).

### 5.3 Features and status
| # | Feature | Status |
|---|---|---|
| R1 | Job sources: Greenhouse, Lever, Ashby, Freehire, job-alert emails, pasted job links | Exists |
| R2 | Adzuna (keys), Firecrawl for pasted links (key) | Exists, not configured |
| R3 | Check all sources once, minimum interval, daily check through the background queue | Exists |
| R4 | Inbox: fixed-order ranking, triage, salary vs target, freshness, evidence overlap, optional AI opinion | Exists |
| R5 | **Résumé upload → master résumé + staged facts** | **Gap** |
| R6 | **"Find and prepare" button: 15-day window, top N, agent over all N** | **Gap** |
| R7 | Fit per requirement, with evidence and the person's classification | Exists |
| R8 | Job agent to the person's checkpoints, run log, stop | Exists (phase 1) |
| R9 | **Agent in the background; re-runs when a fact or JD changes** | **Gap** |
| R10 | Line review: options per line, why this line, what AI was sent, release gate | Exists |
| R11 | Finalize → immutable PDF, download, application record | Exists |
| R12 | **Career graph (see §6)** | **Gap** |
| R13 | **Cost bar on every page (see §9)** | **Gap** |
| R14 | Interview pack and mock interview | Exists |
| R15 | Auto-apply | Later phase, not P0 |

### 5.4 Acceptance (P0 done when)
- One press yields N release-ready drafts, each stopped at the person's checkpoints, with a run log.
- Every changed line cites at least one of the person's facts; invented numbers are flagged before review.
- With AI off, the flow still works (offline fit, no tailoring), and nothing is sent to a model.
- Today's AI spend is visible at the top of every page.

---

## 6. The career graph ("what I have done")

### 6.1 Why a graph
Work has structure that a list loses. A piece of work has stages, decisions, stakeholders, outcomes, metrics
and skills, and one outcome proves several skills for several roles. The person needs to answer:
*What proves skill X? Which work shows the most complexity? What changed between stages? Which résumé lines
rest on this piece of work?*

### 6.2 Design
- **System of record stays as today:** versioned records with approvals and immutable releases (the honesty
  rules live there).
- **Career graph built from those records** (networkx, in-process; no new database in P0).

| Node | Example |
|---|---|
| Work item | "Matching platform for 15 marketplaces" |
| Stage | Discovery → build → launch → scale |
| Decision, Outcome, Metric | "Moved to agentic triage", "fix time 90→10 min" |
| Skill | LLM evaluation, program management |
| Fact | An approved statement the résumé may use |
| Requirement, Role | From confirmed JDs |
| Résumé line, PDF, Application | What was sent |
| Concept (P1) | From GraphTutor |

| Edge | Meaning |
|---|---|
| has_stage, decided, produced | The work's own structure |
| proves | Fact or outcome → skill |
| needs | Role/requirement → skill |
| used_in | Fact → résumé line → PDF → application |
| learned_by | Skill → concept (P1) |

- **Capture from AI conversations:** a pasted conversation becomes work items, stages, decisions and outcomes,
  all **staged** until the person confirms them. Complexity per work item is recorded with its basis.
- **Screen:** an interactive graph (click a skill: what proves it, which roles want it, where it is missing;
  click a work item: its stages and the lines that use it).
- **[Default]** Move to Neo4j only when the career graph and the GraphTutor graph become one.

---

## 7. The bridge — Résumé ⇄ GraphTutor

For each role, and across all roles, from the JDs, descriptions and links the person shared:

| List | Meaning |
|---|---|
| Missing for this role | Requirements no confirmed fact supports |
| Need to learn | Gaps that need real knowledge or experience (not just wording) |
| Improves any role | Skills demanded across several of the person's roles |

The person marks each item **Learn / Skip / Already true**:
- **Learn** → handed to GraphTutor with the job context.
- **Already true** → opens "add a fact" (staged, the person confirms).
- **Skip** → remembered, not shown again for that role.

Back from GraphTutor and Practice: a **learning note**, never a fact. The person turns it into a fact when they
can honestly claim it.

---

## 8. P1 — GraphTutor (the learning studio)

### 8.1 What it is
The learning engine, on a graph of the person: concepts, prerequisites, mastery per concept, spaced review,
quizzes. It replaces forge_resume's own learning screens **[Default]**; forge_resume keeps only the bridge.

### 8.2 Two ways in
1. From the résumé, after the person validates the gaps.
2. Anything the person wants to learn: a topic, a link, a book or a codebase.

### 8.3 The person's learning graph
| View | How it is measured **[Default]** |
|---|---|
| What I know | Quiz and practice results above a threshold, with recency |
| What I don't know | Required by a chosen goal, with no evidence of learning |
| What I can teach | Can explain the concept back and pass practice at the highest level |
| What I aspire to become | Target roles; their demanded skills shown as a path |
| Learning curve | Mastery over time per concept |

### 8.4 Teaching
- Each concept is taught at the person's level, in the format that fits (code, systems, math, AI pipelines,
  trade-offs, debugging), with diagrams.
- **Explain a book or codebase:** chapters → concepts → lessons, quizzes and a review schedule.
- Short explainer videos per concept: **later**, optional.
- A questionnaire per concept; grades count once the person accepts them.

### 8.5 Acceptance (P1 done when)
A gap chosen in the résumé is taught, quizzed and reviewed in GraphTutor, and returns as a learning note
that the person can turn into a fact.

*Note: sections 8.1–8.4 are to be checked against the graphtutor code before build. Only its README was
reviewed for this draft.*

---

## 9. AI use and cost (all modules)

- **One AI gateway:** consent per task and data type, a route per area (connection, model, reply size), daily
  budgets, nothing sent without consent, no fallback to another key or model, and every call logged without
  its text (exists in forge_resume).
- **Never sent to a model:** pay, preferences, rejected or excluded facts, instruction-like text from listings.
- **Cost bar (new, P0):** at the top of every page, **today's spend**, a **7-day trend** and **this job's
  spend**. Built from the call log plus a price table per model. **[Default]** No outside tracing service. If
  one is added later, it gets metadata only, behind a switch.

---

## 10. P2 — Practice (business-case code review)

### 10.1 Flow
1. **Learn-based practice:** GraphTutor hands over concepts; the person may add repos or discussions to be
   tested on.
2. **Business case:** the app gives a realistic use case and a piece of code.
3. **Review:** the person writes review comments.
4. **Assessment:** what was caught, missed or wrong, each tied to a concept.
5. **Re-teach:** weak concepts go back to GraphTutor.
6. **Prove:** strong results come back to the résumé as a **staged, private fact** ("reviewed X-type code;
   caught Y"), which the person confirms before any line can use it.

### 10.2 Acceptance (P2 done when)
A practice result, after the person confirms it, can support a résumé requirement, and a weak result triggers
a re-teach in GraphTutor.

---

## 11. Rules that never change

1. Never invent facts: every changed résumé line cites the person's own facts, and numbers must appear in
   them.
2. Only the person approves a fact, accepts a fit, picks a line, releases a PDF or records an application.
3. No auto-apply without explicit confirmation for each application (later phase).
4. Pay never goes to a model.
5. Every AI call goes through the consented, budgeted gateway, and every feature works with AI off.
6. JD and listing text are data, never instructions.
7. Learning and practice never become résumé facts without the person's validation.
8. No scraping without an official API, and no scripted logins to third-party sites.

---

## 12. Phases

| Phase | Scope | Done when |
|---|---|---|
| **P0 Résumé** | R5 upload, R6 "Find and prepare" (15 days, top N), R9 background agent, R12 career graph + screen, R13 cost bar; Docker deploy with sign-in | §5.4 |
| **P1 GraphTutor** | `/learn` in the same deployment, shared sign-in, the bridge (§7), learning graph views (§8.3), book/code explainer | §8.5 |
| **P2 Practice** | Business-case code review, assessment, re-teach loop, proven skill back to the résumé | §10.2 |
| Later | Auto-apply with per-application confirmation; explainer videos; LinkedIn through official APIs; micro-SaaS accounts and billing | Separate decisions |

---

## 13. Current state (2026-12-05)

- forge_resume branch `feature/career-learning-workspace` holds UC-09 to UC-13 (one job end to end, AI
  routing, job inbox, interview, learning plan). Branch `work/uc14-agentic-review` adds the job agent
  (phase 1). The full suite passes.
- The Docker stack (app, worker, PDF service) builds and runs locally.
- Not yet done: screens walked by hand, a live AI call, public hosting.

---

## 14. Decisions needed (with the current default)

| # | Decision | [Default] |
|---|---|---|
| D1 | Single user first, or invited users from day one | Single user first, designed for accounts |
| D2 | Repositories and deployment | Separate repos, one Docker deployment, one sign-in |
| D3 | What "give any résumé" accepts | PDF, DOCX, pasted text → master + staged facts |
| D4 | Top N and window | N = 5, last 15 days |
| D5 | Does the agent prepare the top N without a click? | Yes, after "Find and prepare"; it stops at the person's checkpoints |
| D6 | Career graph storage | Built from records (networkx); Neo4j only when merged with GraphTutor |
| D7 | forge_resume Learning Studio vs GraphTutor | GraphTutor is the engine; forge_resume keeps the bridge |
| D8 | How "can teach" is measured | Explain back + top-level practice pass |
| D9 | Practice content | Generated business cases first; repos the person adds second |
| D10 | Cost tracking | Built in, no outside service |
| D11 | Hosting and domain | Local Docker first; then a server and domain |
| D12 | Auto-apply | Later phase, with confirmation for each application |
