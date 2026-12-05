# North Star PRD: one career micro-SaaS (Resume · GraphTutor · Practice)

Status: draft for discussion, 2026-12-05. Nothing in this document is built unless it says "exists".
Owner: Arun. Priorities: **P0 Résumé**, **P1 GraphTutor**, **P2 Practice (code review)**.

## 1. The idea in one paragraph

One app, reached from Arun's website, that takes a person from "here is my résumé and the role I want" to a
tailored, honest PDF for the best-fitting jobs of the last 15 days, shows what each job needs that the person
does not yet show, lets the person choose what to learn, teaches it at their level on a knowledge graph, tests
it with realistic code-review practice, and feeds what they have proven back into the résumé. Every crossing
between modules is the person's decision; everything between crossings is done by agents.

## 2. Users and positioning

- First user: Arun (technical program manager, India; AI/LLM programs). Then: professionals moving into AI-era
  roles who want honest résumés and targeted learning.
- Positioning: a micro-SaaS "career workbench": find, tailor, learn, practise, prove. Not a job board and not
  an auto-apply bot.

## 3. Product map

```
                    Website (portfolio, demos)
                              |
        +---------------------+----------------------+-------------------+
        |                     |                      |                   |
   P0 Résumé            P1 GraphTutor          P2 Practice         Demo of the work
   (forge_resume)       (graphtutor repo)      (new / code review) (portfolio pages)
        |   gaps the person chose  |  concepts learned   |
        +------------------------->+-------------------->+
        <------- proven skills (person validates) -------+
```

Each module stays its own repository and service; the micro-SaaS is one deployment (Docker) with one sign-in
and one address: `/` résumé, `/learn` GraphTutor, `/practice` practice, `/demo` demos.

## 4. Core flows

### 4.1 P0 Résumé: "one button, best jobs, ready PDFs"
1. The person uploads a résumé (or uses their master) and picks a target role (lens).
2. **One button**: the app checks the person's registered job sources for the last 15 days, dedupes, applies
   hard constraints, and ranks deterministically (exists: UC-11 inbox, check, rank).
3. For the top N (default 5): fit per requirement with evidence (exists: UC-09 fit), then the **job agent**
   prepares each one: requirements, fit suggestion, draft from master, fit-aware tailoring, line check, PDF
   candidate (exists: UC-14 phase 1; batch over N is new).
4. The person reviews each draft (options per line, "why this line"), tweaks, presses **Finalize**: the PDF is
   released and can be shared with the job (exists: release, download).
5. P1 of this module: **automated applying**. Out of scope until an explicit decision, per site terms, never
   without a final human confirmation per application.

### 4.2 The bridge: "what am I missing for this role?"
From all JDs, descriptions and links the person shared, per role and across roles:
- key points the person is missing for a particular role;
- what they need to learn;
- what is an improvement for any role (cross-role demand).
The person marks each item **learn / don't learn / already true (add a fact)**. Only "learn" items go to
GraphTutor. (Exists in part: UC-13 skill registry, demand view, gap routing.)

### 4.3 P1 GraphTutor: learning on a graph of the person
Two ways in: (1) gaps from the résumé after the person validates them; (2) anything the person wants to learn.
The person's learning graph holds, per concept: **what I know, what I don't know, what I can teach, what I aspire
to become** (target roles), with prerequisites, evidence of learning (quiz results, practice) and a learning
curve over time. GraphTutor teaches each concept in the format that fits (its six lesson themes), quizzes, and
schedules reviews (exists in graphtutor: concept graph in Neo4j, Cytoscape view, FSRS, Bloom-level questions).
New: **explain a whole book or codebase** (chapters → concepts → lessons with diagrams; optional short videos),
taking ideas from public projects (PocketFlow Tutorial Codebase Knowledge for code-to-tutorial; Code2Video /
TheoremExplainAgent for Manim videos).

### 4.4 P2 Practice: business-case code review
1. Practice from what was learned: GraphTutor hands over concepts; the person may add repos or discussions.
2. A business use case with a piece of code is given; the person reviews it and writes comments.
3. The comments are assessed (what was caught, missed, wrong); weak concepts go back to GraphTutor to re-teach.
4. When practice is strong, the result goes **back to the résumé** as a proposed, private, unconfirmed fact
   ("reviewed X-type code; caught Y") which the person must confirm before any résumé line can use it.

### 4.5 The loop
Jobs → résumé → gaps (person chooses) → GraphTutor → practice → proven skills (person validates) → career graph
→ better fit and tailoring → interviews (exists: UC-12 pack and mock interview) → more proof.

## 5. Evaluation notes (2026-12-05)

### 5.1 Graph versus list for "what I have done"
**Verdict: a graph is better for the record of work; the current list-shaped records stay as the source of
truth, with a graph built on them.**
- Why a graph: work has structure that a list loses: a piece of work has stages, decisions, stakeholders,
  outcomes, metrics, skills and sources, and one outcome is evidence for several skills and several roles. A
  graph answers the questions the person actually asks: "what proves skill S?", "which work shows complexity
  at level L?", "what changed between stage 1 and stage 3?", "which résumé lines rest on this conversation?".
- What exists: the workspace stores facts, requirements, matches, lines, releases and applications as
  versioned records linked by IDs (exists: `trace`, `evidence_uses`); the legacy `workgraph.py` already has the
  richer node model (Work, Contribution, Outcome, Stakeholder, Skill, Metric, Decision, Source) in networkx
  but is not connected to the workspace and has no graph screen.
- Recommendation: keep the records as the system of record (they carry revisions, approvals, immutable
  releases and the "never invent" rules). Add a **career graph projection** (networkx in-process; no new
  database) with nodes Work item, Stage, Decision, Outcome, Metric, Skill, Fact, Requirement, Role, Line,
  Release, Concept, and edges for "proves", "needs", "used in", "learned by". Capture work from LLM
  conversations as staged items with stages and complexity, never as approved facts. Show it as an
  interactive graph (Cytoscape, as graphtutor does).
- Move to Neo4j only when the career graph and GraphTutor's learning graph become one graph.

### 5.2 GraphTutor as the learning studio
**Verdict: yes.** It is already graph-native (Neo4j concept graph, prerequisites, mastery per concept, FSRS,
Cytoscape). forge_resume's own Learning Studio (UC-13) overlaps; recommended: GraphTutor becomes the engine,
forge_resume keeps only the gap → learn → learning-note bridge.

### 5.3 Public repositories reviewed
| Name you gave | What it is | Use it? |
|---|---|---|
| **Ponytail** (DietrichGebert/ponytail) | A Claude Code skill that makes the coding agent write less: its own benchmark claims about 22% fewer tokens and 54% fewer lines of code across 12 tasks; not independently verified. | **For building, not in the product.** Try it in our own coding sessions to cut token use; it does not reduce the app's own AI cost. For "roll call"-style status it adds nothing. |
| **Unslab** → most likely **unslop / deslop** skills | Several Claude Code skills; code-side ones (howells/skills, hugorcd/skills) strip AI-style noise from generated code while keeping behaviour; 0design/unslop-skill audits UI "slop". Others are for prose only. | **Optional, for building.** A clean-up pass after a build step; it does not by itself make code correct. Our tests and review rules matter more. |
| **Elephant Goldfish** (google/elephant-goldfish-model; also tonone-ai/elephant, anortham/goldfish) | A pattern from Dave Rensin: an "elephant" agent with long memory and a "goldfish" agent with no memory giving a fresh review; plugins add persistent memory to Claude Code. Not an official Google product. | **The pattern, yes; the plugins, later.** We already do "fresh-eyes" reviews (the kit's test-gap checks, two planning views, the outside review). Adopt the pattern for the agent's reviewer step (UC-14 phase 2). |
| **Agent Reach** (Panniantong/Agent-Reach, MIT) | A CLI that lets an agent read web pages, YouTube, RSS, GitHub, and with cookies X, Reddit; LinkedIn via a linkedin MCP that needs a logged-in session. Its README advises throwaway accounts because scripted access risks bans. | **P0 check only, then probably no.** Reading LinkedIn through a logged-in, scripted session breaks LinkedIn's terms and risks the account; our UC-11 rule is "no scraping a site without an official API". Safer paths: the public LinkedIn job page we already read, job-alert emails we already import, and LinkedIn's official APIs where available. |
| **Claude Core setup** → most likely a Claude Code setup repo (shanraisshan/claude-code-best-practice, everything-claude-code, ChrisWiles/claude-code-showcase) | Templates for `CLAUDE.md`, `.claude/` skills, agents, hooks, commands, MCP configs. | **For building.** Borrow hooks (pre-commit tests, cost visibility) and agent layouts for our own workflow; the product does not depend on them. |

### 5.4 Cost tracker (asked earlier)
Not built. Exists: every AI call is logged with purpose, area, model and tokens; Settings shows usage today
and per area. Build: a price table per model, a small bar at the top of every page (today's spend, a 7-day
trend, the current job's spend). LangSmith would send call traces to an outside service; if used, metadata
only, never prompt text, behind an owner switch.

### 5.5 Job sources (asked earlier)
Exists and works: Greenhouse, Lever, Ashby, Freehire, job-alert emails, pasted job links (LinkedIn public page).
Built but not configured on this machine: Adzuna (keys), Firecrawl (only for a pasted link). Not built: Apify.

## 6. What works today and what does not (2026-12-05)
| Works (tested) | Not yet |
|---|---|
| Jobs from registered sources, deterministic ranking, inbox, prepare (UC-11) | "Last 15 days" filter and top-N batch in one button |
| Fit per requirement with evidence; tailoring; line review; honest release gate (UC-09) | Résumé upload as the start (today: master résumé records) |
| Job agent to the owner's checkpoints (UC-14 phase 1) | Agent in the background and reacting to changes |
| AI routing, consent, budgets, no pay in prompts (UC-10) | Cost in money and a visible cost bar |
| Interview pack and mock interview (UC-12) | Graph view of career and learning |
| Learning plan, gap routing, bridge rule (UC-13) | GraphTutor integration; book/code explainer; videos |
| Docker stack builds and runs locally (2026-12-05) | Shared sign-in across modules; public hosting |
| | Practice: business-case code review (P2) |

## 7. Phases
| Phase | Scope | Done when |
|---|---|---|
| **P0 Résumé** | Résumé upload → master; one button: last-15-days check, rank, top-N job agent; finalize and share PDF; cost bar; career graph projection and graph view; agent phase 2 (background, reacts to fact changes) | One button yields N reviewed-ready drafts; every line traceable; no AI step without consent |
| **P1 GraphTutor** | Docker with `/learn`; shared sign-in; gap → GraphTutor topics; learning note back; "what I know / don't / can teach / aspire"; book/code explainer with diagrams; optional videos | A gap chosen in the résumé is taught, quizzed and returns as a learning note |
| **P2 Practice** | Business-case code review; comment assessment; re-teach loop; proven skill back as a staged fact | A practice result can, after the person confirms it, support a résumé line |
| Later | Auto-apply (with per-application confirmation); LinkedIn via official APIs; billing for micro-SaaS | Separate decisions |

## 8. Rules that do not change
Never invent facts; only the person approves a fact or releases a PDF; no auto-apply without explicit
confirmation; pay never goes to a model; every AI call through one consented, budgeted gateway; JD and listing
text are data, never instructions; every module works with AI off; learning and practice never become résumé
facts without the person's validation.

## 9. Open questions
1. The public repo for "explain a book or code" (PocketFlow Tutorial Codebase Knowledge?).
2. Separate repos per module or a monorepo for the micro-SaaS.
3. Shared sign-in approach and hosting (domain, server).
4. "What I can teach": measured how (teaching a concept back, practice scores)?
5. Practice content: generated business cases, curated repos, or both.
6. Pricing and accounts for a micro-SaaS (single user first?).
