# Forge: North Star PRD

**Career workbench: Résumé · GraphTutor · Practice**

| | |
|---|---|
| Owner | Arun |
| Version | 1.1 draft, 2026-12-05 (P0 refined: role base résumés, A1/A2/A3 inputs, fit score and auto-prepare, career-graph revisions, three-screen UI) |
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
1. Every day, without a click, have tailored drafts waiting for every job that fits one of the person's roles
   well (fit score above 7).
2. Every résumé line is traceable to the person's own work, and nothing is invented.
3. Turn job gaps into a learning path the person chooses, and turn proven learning back into résumé strength.
4. Keep AI cost visible and under the person's control.

### 1.2 Non-goals (for now)
- Auto-applying to jobs (moved to a later phase, with confirmation for each application).
- Scraping sites without an official API, or logging in to LinkedIn or job boards through scripts.
- Hiring-probability scores, ATS scores or "readiness %". (The 0–10 fit score in §5.4 is a fit estimate used to choose
  what to prepare, labelled as such; it is not a hiring prediction.)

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

## 5. P0 — Résumé (forge_resume) — the first thing to make live

### 5.1 User story
*"I keep one up-to-date base résumé for each role I target. Every day the app finds new jobs, plus the job
links I share and the job alerts in my email, removes duplicates and scores each one against my best-matching
base résumé. For every job scoring above 7, it prepares a tailored résumé straight away, with every change
tagged for my review. I review, adjust and press Finalize, and the PDF downloads."*

### 5.2 Inputs: one base résumé per role
- The person uploads a **first-hand, up-to-date base résumé for each target role**. The app keeps it as that
  role's master. It is replaced only when the person uploads a new one, and older versions are kept.
- Roles now: **Technical Program Manager**, **Technical Product Manager**, **Forward Deployed Engineer**.
  *(FDE is display-only today, decision D01; it becomes a selectable role.)*
- Upload accepts PDF, DOCX or pasted text. The app reads the layout into sections and lines (ideas from
  OpenResume's parser). The person checks the parse once.
- Each base résumé is paired with the role's **career graph** (§6). It holds the detail a résumé has no room
  for.

### 5.3 Three ways jobs come in
| Input | What it is | Trigger |
|---|---|---|
| **A1 Daily run** | New jobs from the registered sources (Greenhouse, Lever, Ashby, Freehire, Adzuna) | Automatic, once a day |
| **A2 Links I share** | A job link pasted into the app (LinkedIn public page, careers pages; Firecrawl when a page needs a browser) | The person pastes a link |
| **A3 Email notifications** | Job-alert emails (LinkedIn, Naukri, iimjobs) read from the person's mailbox | Automatic, with the daily run *(new: read-only mailbox access, decision D13)* |

### 5.4 Pipeline: from new job to tailored résumé
```
 A1 daily  ─┐
 A2 links  ─┼─► Deduplicate across A1, A2, A3 ─► Save the job ─► AI fit score 0–10 against each base résumé
 A3 email  ─┘   (same requisition, same link,                     (best role picked; reasons shown)
                 or the same title and company)                              │
                                                             score > 7 and "Auto-prepare" is on
                                                                             ▼
                                         Resume Studio runs by itself: requirements → fit → tailored draft
                                         from that role's base résumé + career graph → every change tagged
                                         and checked against your facts → candidate PDF
                                                                             ▼
                                         You review the tagged changes (existing Resume Studio review) → adjust
                                         → Finalize → PDF downloads automatically
```
1. **Deduplicate first.** A job seen through A1, A2 and A3 is saved once, with every way it arrived recorded.
2. **AI fit score (0–10)** against each base résumé. The job is assigned to the best-fitting role, with a
   short reason and the requirements that drove the score. *This is a fit estimate for choosing what to work
   on. It is not a hiring probability and not an ATS score, and it is labelled that way on screen.* With AI
   off, a keyword-overlap score is used and labelled as such.
3. **Auto-prepare** (checkbox, on by default): every job scoring **above 7** goes straight into Resume
   Studio. Nothing waits for a click. The run stops at the review step and never releases a PDF on its own.
4. **Review stays as it is today:** every changed line shows its tag (which requirement it serves, which
   facts it cites, the line check) and the options per line.
5. **Finalize:** approve the PDF; it is released unchanged and **downloads automatically**.

### 5.5 Revising a résumé from the career graph
When the person changes or improves a résumé, Resume Studio draws on that role's career graph. The graph
holds the detail from the person's other AI conversations: each piece of work and its nuances, the
stakeholders, pros and cons, decisions and outcomes. That is the material left out of the résumé for space.
The tailoring step offers new or stronger lines grounded in those graph details. Each line cites the graph
nodes it uses, and the person picks.

### 5.6 Features and status
| # | Feature | Status |
|---|---|---|
| R1 | Base résumé per role (upload, parse, keep versions); FDE selectable | **Gap** |
| R2 | A1 daily run from registered sources | Exists (daily check, background queue); needs scheduling on the host |
| R3 | A2 shared links | Exists (job link reader) |
| R4 | A3 job-alert emails read from the mailbox | **Gap** (pasted alert emails are already parsed; automatic mailbox read is new) |
| R5 | Deduplicate across A1, A2, A3 before saving | **Gap** (deduplication exists inside discovery; cross-input deduplication is new) |
| R6 | AI fit score 0–10 against each base résumé, best role picked | **Gap** |
| R7 | Auto-prepare above 7 (checkbox) through the job agent | **Gap** (the agent exists; the automatic trigger is new) |
| R8 | Tagged review in Resume Studio | Exists |
| R9 | Finalize with automatic PDF download | Partly (finalize exists; automatic download is new) |
| R10 | Career graph per role from AI conversations, used for revisions | **Gap** (see §6) |
| R11 | Cost bar on every page | **Gap** (see §9) |
| R12 | Interview pack and mock interview | Exists |
| R13 | Auto-apply | Later phase |

### 5.7 P0 done when
- Three base résumés are loaded, and the daily run, shared links and email alerts all land in one
  deduplicated list.
- Every saved job has a fit score with its reasons, and every job above 7 has a tagged draft waiting
  without a click.
- The person reviews, finalizes, and the PDF downloads. Every changed line cites the person's facts or
  career-graph nodes.
- With AI off, everything still works on keyword scores and no tailoring.

### 5.8 UI: simpler, fewer tabs
Today's screens spread one job over many pages and tabs. The P0 UI has **three main screens** and a settings
page:

| Screen | What is on it | Ideas from |
|---|---|---|
| **1. Jobs** | One list: score, role, source badges (A1/A2/A3), freshness, status (new / prepared / to review / final). The "Auto-prepare above 7" checkbox. A "Paste a job link" box. Filters: role, score, status. | JobSync (tracker with match score); OpenApply (each requirement with the line that proves it) |
| **2. Review** | Split screen: résumé lines with their suggestions and tags on the left, the live PDF page on the right. Per line: keep / choose / edit, and "why this line". One Finalize button that downloads the PDF. | Reactive Resume (editor next to a live preview) |
| **3. My profile** | One tab per role (TPM, TPdM, FDE): the base résumé, upload a new version, and the career graph (interactive). Add an AI conversation to extend the graph. | OpenResume (parse an uploaded résumé) |
| Settings | AI use and budget, job sources, email connection, the auto-prepare threshold | — |

- A **cost bar** across the top of every screen: today's spend, a 7-day trend, this job's spend.
- **One "what needs me" counter** at the top, instead of the Today page and per-page notices.
- Today's job page, inbox, discovery tabs and Resume Studio pages fold into these three screens. The advanced
  views (fit matrix, trace, history) stay reachable from a job's "Details" panel, not as tabs.
- Ideas are taken, not code: the projects named are MIT-licensed, and any code reused keeps its licence notice.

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
| **P0 Résumé** | Base résumé per role; A1/A2/A3 with cross-input deduplication; AI fit score; auto-prepare above 7; automatic PDF download; career graph per role from AI conversations; cost bar; the three-screen UI; Docker deploy with sign-in | §5.7 |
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
| D3 | Base résumé input | One per role (TPM, TPdM, FDE), PDF/DOCX/text, versions kept |
| D4 | Which jobs get prepared | Every job scoring above 7 (no fixed top N); window: jobs first seen in the last 15 days |
| D5 | Does preparation wait for a click? | No: auto-prepare (checkbox, on) runs above 7 and stops at review |
| D6 | Career graph storage | Built from records (networkx); Neo4j only when merged with GraphTutor |
| D7 | forge_resume Learning Studio vs GraphTutor | GraphTutor is the engine; forge_resume keeps the bridge |
| D8 | How "can teach" is measured | Explain back + top-level practice pass |
| D9 | Practice content | Generated business cases first; repos the person adds second |
| D10 | Cost tracking | Built in, no outside service |
| D11 | Hosting and domain | Local Docker first; then a server and domain |
| D12 | Auto-apply | Later phase, with confirmation for each application |
| D13 | Reading job-alert emails (A3) | Read-only mailbox access (Gmail API) limited to job-alert senders, owner-connected; or a forwarding address |
| D14 | AI fit score 0–10 and the auto-prepare threshold | Owner-requested; labelled a fit estimate, not a hiring probability; threshold 7; checkbox on |
| D15 | FDE role | Becomes selectable (reverses D01's display-only status) |
| D16 | UI | Three screens (Jobs, Review, My profile) and Settings; the current tabs fold into them |
