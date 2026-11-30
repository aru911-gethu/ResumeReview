# Career and Learning Workspace: Technical Design Companion

**Version:** v0.2, PROPOSED  
**Date:** 30 November 2026 (IST)  
**Companion to:** [PRD.md](PRD.md). The lead owns the PRD. This document holds the detailed architecture. The PRD keeps the stage-by-stage tool and handoff map. Baseline for v0.1 requirements: `archive/PRD-v0.1.md`, as referenced by the lead.  
**Status:** This is a design proposal for review. Nothing in it is implemented, tested, benchmarked or production-ready. Every HTTP path, table, event and JSON body marked *Illustrative* is a proposal and does not exist in the current application.  
**Boundary:** Writing this document changed no application code, repository, dependency, Docker configuration or system setting. Nothing was installed and nothing was written to a network service. The only inputs were the local read-only source snapshot at `repo-reviews/ResumeReview-2026-11-30/source/` (upstream revision `77869592dd01686e966a888621b35ca8ae57fe0c`), the existing review notes, the two research notes and public documentation they cite. No employer-internal data is used, and all examples are hypothetical.

### Evidence labels used throughout

| Label | Meaning |
|---|---|
| **Observed** | I read it in the local source snapshot. It is static reading only and was not executed. |
| **Reported** | It is stated in `REVIEW.md`, `security-review.md` or a research note. I did not re-verify it for this document. |
| **Proposed** | It is a design intent and is not built. |
| **UNKNOWN** | Nobody has verified it. It must be measured or checked before anyone relies on it. |

### Requirement ID mapping

The PRD v0.2 uses functional IDs. This document reuses them and also keeps the v0.1 trace IDs.

| PRD v0.2 ID | Domain | Legacy v0.1 trace | Primary screens |
|---|---|---|---|
| CE | Career Evidence | R-01, R-02, B-03 (career side) | S02, S12 |
| JD | JD intake and fit | R-03, R-04 | S04 |
| RS | Resume Studio | R-05, R-06, R-07 | S05, S06 |
| AP | Applications | R-08 | S07 |
| OD | Opportunity Discovery | J-01 to J-05 | S03 |
| LI | Learning intake and lessons | L-01 to L-04 | S08, S09 |
| LG | Learning graph and mastery | L-05, L-06 | S10 |
| BR | Skill Bridge | B-01 to B-04 | S12 |
| PQ | Practice and quiz | Q-01 to Q-03 | S11 |
| OP | Operations, security, models | v0.1 §11, §12, §14 | S01, S13 |

Acceptance scenarios A01 to A24 keep their v0.1 meaning (PRD v0.2 §17.3). They are referenced below.

---

## 1. Design summary

1. **One modular monolith, three runtime roles.** A single Python codebase (`forge_resume`) runs as two containers, `web` (FastAPI plus the built React UI) and `worker` (durable tasks, outbox dispatch, adapters, model calls). A third container, `renderer`, runs pinned headless Chromium. An optional `crawler` container exists only for permitted dynamic pages and is off by default.
2. **SQLite is the single source of truth.** It runs in WAL mode on a Docker named volume and holds every structured record: approvals, revisions, graph nodes and edges, tasks, outbox events, budgets and audit records. Original files and rendered artifacts are content-addressed files on the same volume. NetworkX graphs are read-only projections rebuilt from SQLite. Nothing persists independently in JSON files.
3. **Typed domain services instead of an agent bus.** Each domain (CE, JD, RS, AP, OD, LI, LG, BR, PQ, OP) owns its tables and is the only module that writes to them. Other modules call its Python interface, or read its HTTP API from the UI. Domains coordinate through versioned outbox events with known schemas and named consumers. A model is a function that returns a validated proposal. It never holds write tools.
4. **Approval stays with the user.** Only a user-authenticated HTTP request carrying the current version can approve a fact, a revision or a bridge proposal. Workers create proposals and never approve anything.
5. **Egress is off by default and checked at send time.** In the target design, server-initiated outbound calls (model API, ATS APIs, optional crawler) go only through the worker's egress gate. That gate re-checks the user's egress setting, grant and budget when each call is sent, not when the task was queued. Two qualifications apply. First, today's frontend loads Google Fonts in the browser (Observed); the target removes that request and blocks third-party origins with CSP (§11.5). Second, Docker networking does not enforce all of this by itself: renderer isolation and web's lack of egress must be shown by test (§14), and any part that is enforced only in application code is a documented residual risk (O-07, O-08).
6. **Nothing here needs MCP, a graph database, Redis, a vector store or a message broker.** An MCP surface stays deferred (P2). It would be added only after these interfaces are stable and a concrete consumer exists, and it would wrap them with the same gates.

---

## 2. Current-state baseline (Observed unless labelled)

| Area | What the source shows | Design consequence |
|---|---|---|
| App entry | `main.py` defines every route in one module. Static UI comes from `web_dist` if it exists, otherwise from the legacy `web/` directory (`main.py` L412-L417). | Split routes into per-domain routers. Production fails closed when `web_dist` is missing. |
| Frontend build | Vite writes to `src/forge_resume/web_dist` (`frontend/vite.config.ts`). That path is git-ignored. The Dockerfile copies only `src` and has no Node stage. | A clean image serves the legacy UI. A multi-stage Node build is required (A01). |
| Persistence | `data/forge.db` holds `users`, `sessions`, `profiles`, `jobs`, `user_settings` and `company_research`, with one `sqlite3.connect` per call and no WAL pragma. The work graph is `data/work_graph_{user_id}.json`, written with `write_text` (`workgraph.py` L51-L56; the docstring still names `work_graph.json`). Reviews are `data/reviews/{user_id}/{id}.json`, also written with `write_text` (`reviews.py` L116-L126). | There are three unrelated stores with no transactions across them. Migration (§13) handles both filename variants. |
| Work graph | `me → work (rel=role) → fact → source`. Roles: `led`, `built`, `co-led`, `supported`. Fact kinds: `outcome`, `stakeholder`, `skill`, `metric`, `decision`. A `private` boolean defaults to true only for stakeholder facts. There is no approval state, version or metric context. | Legacy facts migrate as `legacy_unreviewed` (§13). |
| LLM context | `llm.py` keeps `(backend, api_key, model)` in a `ContextVar` that `current_user` sets per request (`main.py` around L77-L92). It falls back to the server `ANTHROPIC_API_KEY` (`llm.py` L46-L50). The `subscription` backend shells out to the host `claude` CLI. | Background work cannot rely on this. A worker must build its execution context explicitly (§11.2). Remove the server-key fallback for non-owner use and drop the CLI default. |
| Auth | PBKDF2-SHA256 at 600k rounds. Opaque sessions with a 14-day TTL in httpOnly, SameSite=Lax cookies. Signup is open and the first registrant becomes admin (`auth.py` L110-L111). The grep found no CSRF or Origin checks. | Replace with explicit owner bootstrap, CSRF and Origin/Host checks (§11.3, §11.4). |
| Secrets | A Fernet key sits in `data/fernet.key` next to the ciphertext (`usersettings.py` L55-L63). | Keep the key separate and include it in backup and restore (§13.4). |
| Side-effecting GET | `GET /api/companies/{name}/research` can trigger a paid model call and writes a cache that all users share, keyed only by company name (`main.py` L327, `research.py`). | Writes and paid calls move to POST and become tasks. Caches become owner-scoped. |
| Fact guard | It checks token presence across pooled profile text and strips `%` when normalising numbers (Reported, REVIEW.md F2). The review suggestion path never calls it. | It becomes a warning layer only. Release gating uses claim references (§10). |
| Export | DOCX is built from job units. The Reviews page prints from the browser. There is no PDF renderer. | Add the renderer service and a content-parity check (§10). |
| Compose | Publishes `8000:8000` on all interfaces with no volume. | Bind `127.0.0.1` only and add a named volume (§4). |
| Fonts | `frontend/index.html` and legacy `web/index.html` load Google Fonts, so the browser makes a request off the machine. | Bundle fonts locally. The renderer must never fetch fonts. |
| Tests | 26 test files and 187 test functions by AST count (Reported). A full pytest run did not complete in the earlier review. | Pass/fail state is UNKNOWN (§14). |

---

## 3. Tool and ownership matrix

"Owner module" means the only code path allowed to write that domain's tables. Other modules read through its interface or react to its events. "Runs in" names the container.

### 3.1 Existing components (Observed) and what happens to them

| Component | Existing file or tool | Disposition | New owner module | Runs in |
|---|---|---|---|---|
| FastAPI app and routes | `main.py` | Split into routers per domain. Existing paths stay as deprecated adapters until UI parity. | `api.*` routers calling domain services | web |
| React UI | `frontend/` (Vite, React; shadcn-style components) | Retain. Build in Docker. Add screens S01 to S13. | `frontend` | Assets served by web |
| Legacy vanilla UI | `src/forge_resume/web/` | Retire after parity. Never served in production. | — | — |
| Auth | `auth.py` | Retain the hashing. Add bootstrap, hashed session tokens, throttling, CSRF, and fix timing. | `op.identity` | web |
| User settings and keys | `usersettings.py`, Fernet | Retain Fernet. Move the key and model-permission grants. | `op.secrets`, `op.model_policy` | web (write), worker (read at execution) |
| LLM wrapper | `llm.py`, Anthropic SDK | Narrow `ModelAdapter` that takes an explicit context. No ContextVar and no CLI default. | `op.model_gateway` | worker only |
| Profile | `profile.py` (one JSON blob per user) | Becomes an import source and is decomposed into CE records. | `ce` | — |
| Work graph | `workgraph.py`, NetworkX node-link JSON | NetworkX stays for projections only. JSON storage is retired. | `ce` (records), `graph.projection` (read) | web, worker |
| Work extraction and questions | `workextract.py`, `workquestions.py` | Extraction runs as a task and creates *staged* facts. Question logic moves to CE. | `ce` | worker / web |
| JD intake | `ingest.py` (`posting_guard`, requirement split) | Retain the sanitiser as a defence layer. Add snapshot, hash and URL fetch. | `jd` | worker |
| Scoring and fit | `scoring.py` | Replaced by evidence-match records. Any overall score becomes optional and versioned. | `jd.match` | worker |
| Tailor and refine | `tailor.py`, `refine.py` | Produce proposals inside RS. They never auto-apply edits. | `rs` | worker |
| Reviews | `reviews.py` (JSON files) | Migrate into the RS document model. | `rs` | — |
| Fact guard | `guard.py` | Retained as one deterministic warning check among several. | `rs.claimcheck` | worker |
| DOCX export | `finalize.py` | Secondary export from the same structured document. Not claimed to match the PDF layout. | `rs.export` | worker |
| Echo, research, interview, upskill, graph | `echo.py`, `research.py`, `interview.py`, `upskill.py`, `graph.py` | Echo becomes a JD keyword warning. Research becomes an owner-scoped, labelled model task. Interview moves to PQ. Upskill and graph move to LG and BR. | `jd`, `od`, `pq`, `lg`, `br` | worker |
| Container | `Dockerfile` (Python 3.12-slim, uv 0.12.12, non-root) | Multi-stage build with Node and Python stages. Same image serves web and worker. | `op.deploy` | — |
| Compose | `compose.yaml` | Rewritten as in §4. | `op.deploy` | — |

### 3.2 Proposed new components

| Capability | Proposed tool | New dependency? | Owner module | Runs in | Status |
|---|---|---|---|---|---|
| Durable store | SQLite (stdlib `sqlite3`), WAL, versioned migrations | No. A migration runner is in-house or a small library (open item O-03). | `op.store` | web and worker on a shared named volume | Proposed |
| Full-text retrieval | SQLite FTS5 | No, provided the image's SQLite build includes FTS5 (**UNKNOWN**) | `retrieval` | web, worker | Proposed |
| File store | Content-addressed files `files/sha256/ab/cd…` | No | `op.files` | web, worker | Proposed |
| Graph projection | NetworkX `MultiDiGraph` built from `graph_edges` | Already a dependency | `graph.projection` | web, worker | Proposed |
| Task queue | SQLite `tasks` table with atomic leases | No | `op.tasks` | worker | Proposed |
| Event delivery | Transactional outbox plus per-consumer inbox | No | `op.events` | worker | Proposed |
| PDF render | Pinned headless Chromium behind a small internal HTTP service | Yes: a Chromium image and a driver (Playwright for Python, or a reviewed alternative; O-05) | `rs.export` (caller), `renderer` (service) | renderer | Proposed |
| PDF validation | Text extraction and page and font checks | Yes: one PDF library (e.g. `pypdf`), licence to review | `rs.export` | worker | Proposed |
| ATS adapters | Native Greenhouse, Lever and Ashby read clients | Probably `httpx`, already a dev dependency, promoted to runtime | `od.adapters` | worker | Proposed |
| Safe fetcher | In-house resolver and pinning client (§9.3) | `httpx` | `op.egress` | worker | Proposed |
| Optional crawler | Crawl4AI, self-hosted, opt-in (per research). Firecrawl stays a reviewed alternative only. | Yes, optional container | `od.adapters.crawler` | crawler | Optional, off |
| Optional board scraping | JobSpy, opt-in, LinkedIn excluded | Yes, optional | `od.adapters.jobspy` | worker | Optional, off |
| Diagrams | Mermaid rendered client-side | Yes, a frontend package | `li` | browser | Proposed |
| Trace and eval log | Local `model_calls` and `eval_runs` tables with OpenTelemetry-compatible field names | No (Langfuse deferred per research) | `op.model_gateway` | worker | Proposed |
| MCP | None in v1 | — | — | — | Deferred |
| Graph or vector DB | None in v1 | — | — | — | Not planned |

---

## 4. Local runtime topology

### 4.1 Containers and networks

```mermaid
flowchart LR
    B[Browser on host] -- "127.0.0.1:8000 only" --> WEB
    subgraph frontdoor [network: frontdoor]
      WEB[web: FastAPI + React assets]
    end
    subgraph core [network: core, internal]
      WEB
      WRK[worker: tasks, outbox, adapters, model gateway]
      RND[renderer: pinned Chromium, no egress]
      CRW[crawler: optional, off by default]
    end
    subgraph egress [network: egress]
      WRK
      CRW
    end
    VOL[(named volume forge-data: SQLite WAL + files)]
    WEB --- VOL
    WRK --- VOL
    WRK -- "allowlisted HTTPS, default off" --> NET[(Model API, ATS APIs, permitted pages)]
```

### 4.2 Illustrative Compose sketch (Proposed, untested)

```yaml
# Illustrative only. Not validated with Docker. Image versions/digests are pinned in a lock file during phase 0.
services:
  web:
    build: { context: ., target: app }
    command: ["forge", "serve", "--host", "0.0.0.0", "--port", "8000"]
    ports: ["127.0.0.1:8000:8000"]
    networks: [frontdoor, core]
    volumes: ["forge-data:/data"]
    secrets: [forge-master-key]
    environment: { FORGE_ROLE: web, FORGE_DATA_DIR: /data, FORGE_REQUIRE_WEB_DIST: "true" }
    read_only: true
    tmpfs: ["/tmp"]
    security_opt: ["no-new-privileges:true"]
  worker:
    build: { context: ., target: app }
    command: ["forge", "worker"]
    networks: [core, egress]
    volumes: ["forge-data:/data"]
    secrets: [forge-master-key]
    environment: { FORGE_ROLE: worker, FORGE_DATA_DIR: /data }
    read_only: true
    tmpfs: ["/tmp"]
    security_opt: ["no-new-privileges:true"]
  renderer:
    build: { context: ./renderer }
    networks: [core]            # internal only: no route to the internet, no data volume
    read_only: true
    tmpfs: ["/tmp"]
    mem_limit: 1g
    pids_limit: 256
    security_opt: ["no-new-privileges:true"]
  # crawler: declared under a Compose profile "crawler"; started only when the user enables it
networks:
  frontdoor: {}
  core: { internal: true }
  egress: {}
volumes:
  forge-data: {}
secrets:
  forge-master-key: { file: ${FORGE_SECRET_FILE} }   # absolute path OUTSIDE the checkout and the data volume (§11.3, O-14)
```

### 4.3 Topology decisions and their caveats

- **Host binding.** Only `127.0.0.1:8000` is published. Uvicorn may bind `0.0.0.0` inside the container. No other port is published (A01).
- **`web` still has a network path out.** It needs the `frontdoor` bridge network for port publishing, and that network gives it a route to the internet. Port publishing on an `internal` network is expected not to work, but that is **UNKNOWN until tested** on the user's Docker Desktop. The control proposed for this is in code: `web` has no outbound HTTP client and does not import the model gateway, and an import-linter test checks that. This is a **documented residual risk, not a guarantee**. A dependency or bug could still open a connection. An egress proxy or host firewall would reduce the risk (O-07, O-08).
- **The worker's egress is not restricted by Docker.** A bridge network permits any destination, so the allowlist is enforced only in application code (§9.3). This is a documented residual risk until a network-level control is chosen and tested (O-07). The egress paths are **off by default**. Each enabled destination class (the model provider, a specific ATS, a specific career domain) is a recorded user setting. The worker checks it again when the call is sent (§11.2).
- **SQLite sharing.** Both containers mount the same **named volume**, which lives on the Linux filesystem inside the Docker VM. Do not use a Windows host bind mount: WAL needs working shared-memory locking, and that may be unreliable across the host file share (**UNKNOWN**; phase 0 tests it with a fixture where two processes write concurrently). A network filesystem is never used. If the fixture fails, run web and worker as two processes in one container (O-01).
- **One image, two roles.** Web and worker run the same code, so their domain interfaces cannot drift apart. `FORGE_ROLE` decides which loops start.
- **Health.** `/health` stays as the liveness check. A new `/ready` check covers the database, migrations and `web_dist`. The worker writes a heartbeat row every 15 seconds. S13 shows a heartbeat older than 60 seconds as stale. These intervals are Proposed values.
- **Optional tooling not shown.** A local model runtime, MCP and the crawler are each separate opt-in profiles. None is a required service.

---

## 5. Storage model

### 5.1 SQLite settings (Proposed)

The baseline pragmas are `journal_mode=WAL`, `foreign_keys=ON` and `busy_timeout=5000`. `synchronous` is `NORMAL` in general and `FULL` for the approval and migration paths (O-02).

- **Connections and transactions.** Each unit of work opens its own connection. Write transactions use `BEGIN IMMEDIATE` and stay short.
- **No slow work inside a write.** Model calls, fetches and renders never run while a write transaction is open.
- **Checkpoints.** A periodic `wal_checkpoint(TRUNCATE)` runs while the system is idle.
- **Version dependency.** The SQLite build in the `python:3.12-slim` image must be at least 3.35 for `RETURNING` and must include FTS5. Neither is confirmed (**UNKNOWN**, O-04). Without `RETURNING`, the lease uses `UPDATE … WHERE` followed by `SELECT` in the same transaction.

### 5.2 Common record envelope

Every user-owned table has these columns:

| Column | Type | Rule |
|---|---|---|
| `id` | TEXT | Prefixed ULID, e.g. `fact_01JDZ8…`. Never reused. |
| `owner_id` | TEXT | `usr_…`. A repository layer adds the owner filter to every query. Negative tests cover it (A18). |
| `version` | INTEGER | Starts at 1 and increments on every committed change. Used for the `ETag`. |
| `created_at`, `updated_at` | TEXT | RFC 3339 UTC |
| `processing` | TEXT | One of `local_only`, `external_allowed`, `prohibited` |
| `publication` | TEXT | One of `private`, `public_wording_approved`, `prohibited` |
| `classification_state` | TEXT | One of `unclassified`, `classified` |

The PRD's four disclosure labels map onto two independent axes:

| PRD label | `processing` | `publication` |
|---|---|---|
| local-only | `local_only` | (independent) |
| external-processing allowed | `external_allowed` | (independent) |
| external-publication allowed | (independent) | `public_wording_approved` |
| prohibited | `prohibited` | `prohibited` |

New content starts as `local_only`, `private` and `unclassified`.

Some records are immutable: approved revisions, JD snapshots, released artifacts and attempts. They are never updated. A change creates a new row linked through `supersedes_id`.

### 5.3 Principal tables

This is the v0.1 target data model carried forward. The final DDL is an implementation task.

| Domain | Tables |
|---|---|
| OP | `users`, `sessions` (token hash), `bootstrap_state`, `egress_settings`, `model_grants`, `budgets`, `budget_ledger`, `model_calls`, `audit_log`, `idempotency_keys`, `schema_migrations` |
| Files | `source_artifacts` (sha256, media type, bytes, label, origin), `source_spans` (artifact id + version, line/char/timestamp anchors) |
| CE | `employments`, `works`, `fact_claims`, `fact_claim_versions`, `metrics` (value, unit, baseline, denominator, window, population, annual/cumulative basis, attribution), `fact_sources` (claim ↔ span), `learning_notes` (bridge-originated, non-factual), `extraction_batches`, `work_questions` |
| Shared vocabulary | `skills`, `skill_aliases` (review state), `role_frameworks` (versioned rubric JSON) |
| JD / OD | `job_sources`, `search_intents`, `opportunities`, `opportunity_lineage`, `job_snapshots` (immutable), `requirements`, `evidence_matches` |
| RS / AP | `resume_documents`, `resume_revisions`, `revision_blocks`, `block_alternatives`, `block_decisions`, `claim_refs`, `claim_check_results`, `export_artifacts`, `applications`, `application_events` |
| LI / LG | `learning_sessions`, `lesson_versions`, `lesson_steps`, `step_citations`, `reference_resolutions`, `concepts`, `self_reports`, `exposures`, `mastery_projection` |
| PQ | `questions`, `attempts`, `grades`, `appeals`, `misconceptions`, `review_schedule` |
| BR | `bridge_proposals`, `proposal_evidence` |
| Graph edges | `graph_edges` (typed edge, source and target IDs and versions, `graph` is one of career, learning, bridge, writer module, provenance, valid flag) |
| Runtime | `tasks`, `task_attempts`, `outbox_events`, `event_consumptions`, `worker_heartbeats` |

**Two graphs, one transactional source.** The career evidence graph and the learning graph are distinct edge sets in `graph_edges`, and their nodes live in their domain tables. Both use the shared `skills` IDs. Because they are in one SQLite database, one transaction can update a domain record, its edges and its outbox event together.

### 5.4 Files

Everything lives under `/data`:

- `forge.db`
- `files/sha256/<2>/<2>/<hash>` for originals and artifacts
- `quarantine/` for rejected uploads, kept only if the user asks
- `backups/`

**Write order.** A file is written to a temporary path, `fsync`ed, then renamed into place. Its database row is committed only after the rename succeeds.

**Orphans.** A sweep removes unreferenced files older than 24 hours.

**Path safety.** Paths come only from the hash, never from user input.

### 5.5 NetworkX projection

- **Build.** `graph.projection.build(owner_id, graph)` loads the matching edges and node rows into a NetworkX `MultiDiGraph`. `graph` is `career`, `learning` or `bridge`. Each node carries `id`, `type`, `version`, `processing` and `state`.
- **Cache.** The cache key is `(owner_id, graph, last_applied_event_seq)`. Projections are held in memory and rebuilt lazily after a restart. They are never authoritative.
- **Read-only use.** Graph algorithms run on projections: prerequisite depth, neighbourhood retrieval and the independence checks in §8.4. When a result should change stored data, the change goes through the owning domain service.
- **Visual limits.** A visualisation returns a bounded neighbourhood: depth ≤ 2 and ≤ 300 nodes by default (Proposed). It never returns the whole graph.

---

## 6. Internal domain interfaces

### 6.1 Why typed interfaces rather than an "AI-agent bus"

A generic bus would let agents post free-form messages and let any agent act on them. That breaks the product's core guarantees:

- Approvals would have no single owner.
- Model output could trigger writes.
- When a fact changed, nothing could tell which consumers depended on it.

This design uses three narrower mechanisms instead:

1. **Synchronous service calls**, for example `CareerEvidence.approve_claim(ctx, claim_id, expected_version)`. They have typed inputs and outputs, check owner and version, and run in one transaction.
2. **Durable tasks** for slow or paid work. A task names an operation and the versions of the records it uses. It produces a typed result, which is stored as proposals or derived records.
3. **Outbox events** for reactions after a commit: invalidation, projection refresh and proposal creation. Each event type has a versioned schema, one producing domain and a known list of consumers.

**Where models fit.** A model call is a function inside a task: `ModelGateway.generate(ctx, bundle, schema) -> ValidatedProposal`. The model never chooses which tool runs next.

**Later assistants.** If a future assistant needs access, MCP tools would wrap these same service calls with the same gates.

### 6.2 Python service interfaces (Proposed signatures)

```python
class ExecContext(Protocol):          # built explicitly per request or per task; never read from a ContextVar
    owner_id: str
    actor: Literal["user", "worker"]
    request_id: str
    policy_version: str

class CareerEvidence:                 # CE: sole writer of employments/works/fact_claims/metrics and career edges
    def stage_extraction(ctx, artifact_id: str, artifact_version: int, items: list[StagedFact]) -> str: ...
    def approve_claim(ctx, claim_id: str, expected_version: int, wording: ApprovedWording) -> FactClaim: ...
    def revoke_claim(ctx, claim_id: str, expected_version: int, reason: str) -> FactClaim: ...
    def permitted_evidence(ctx, purpose: Purpose, skill_ids: list[str]) -> list[EvidenceItem]: ...
    def add_learning_note(ctx, proposal: BridgeProposal, wording: str) -> LearningNote: ...     # user actor; not a factual claim
    def stage_from_bridge(ctx, proposal: BridgeProposal, wording: str) -> FactClaim: ...         # creates state='proposed'; needs approve_claim

class JobIntake:                      # JD
    def create_snapshot(ctx, origin: PasteOrigin | UrlOrigin) -> SnapshotOrTask: ...
    def confirm_requirements(ctx, snapshot_id: str, expected_version: int, edits: list[RequirementEdit]) -> JobSnapshot: ...

class ResumeStudio:                   # RS
    def save_draft(ctx, revision_id: str, expected_version: int, patch: DraftPatch) -> Revision: ...
    def request_candidate_render(ctx, revision_id: str, expected_version: int, template_id: str) -> str: ...  # task id
    def approve_revision(ctx, revision_id: str, expected_version: int, candidate_artifact_id: str) -> Revision: ...

class Bridge:                         # BR: reads LG and CE; writes only bridge_proposals
    def propose_from_assessment(ctx, event: AssessmentRecorded) -> list[str]: ...
    def accept(ctx, proposal_id: str, expected_version: int, final_wording: str) -> AcceptResult: ...  # calls CE

class ModelGateway:                   # OP: the only module allowed to send content off the machine
    def build_bundle(ctx, purpose: Purpose, refs: list[RecordRef]) -> Bundle: ...
    def generate(ctx, bundle: Bundle, schema: type[T]) -> ValidatedProposal[T]: ...
```

**Rules:**

- Every `approve_*`, `accept` and `revoke_*` method rejects `actor="worker"`. The check is in code and is tested.
- `permitted_evidence` and `build_bundle` are the only paths by which career content can reach a model.

### 6.3 HTTP conventions

The paths in this section and §6.4 are **Illustrative, not existing**. The PRD lead may rename them.

- **Base path.** The API sits under a versioned prefix shown as `/api/v1`. Today's `/api/*` routes stay as deprecated adapters during migration.
- **Envelope.** IDs are prefixed ULIDs.
  - Responses that return a **user-owned domain record** (claims, works, snapshots, revisions, artifacts, lessons, proposals, tasks) include `id`, `owner_id` and `version`, plus `processing`, `publication` and `state` where they apply.
  - Session, login, health, readiness and error responses do not carry these fields.
- **Concurrency.**
  - `GET` returns `ETag: "v7"`.
  - Every `PATCH` and every state-change `POST` requires `If-Match`.
  - A missing `If-Match` returns `428`. A stale one returns `412`, together with the current version and a change summary, and the UI offers to merge or reload (A06).
- **Idempotency.**
  - A `POST` that creates state requires an `Idempotency-Key` UUID.
  - The server keeps `(owner_id, key, route, request_sha256) → response` for 24 hours.
  - A repeat with the same body gets the stored response. A repeat with a different body gets `422 idempotency_key_reuse`.
- **CSRF.** Every mutation must carry `X-Forge-CSRF` matching the session token, and its `Origin` must be on the allowlist (§11.4).
- **Slow work.** Model calls, fetches, renders and imports return `202` with a task resource. A `GET` never makes a paid call and never writes.
- **Errors.** Errors use `application/problem+json`. They never include stack traces or restricted content.

### 6.4 Endpoint catalogue (Illustrative, not existing)

| Domain | Method and path | Purpose | Screen |
|---|---|---|---|
| OP | `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/session` | Session and CSRF token | — |
| OP | `GET/PUT /api/v1/settings/egress`, `GET/PUT /api/v1/settings/model-grants/{grant_id}` | Default-off egress, provider, data classes, budget | S13 |
| OP | `GET /api/v1/tasks/{task_id}`, `POST /api/v1/tasks/{task_id}/cancel` | Task status and cancellation | S01, S13 |
| Files | `POST /api/v1/sources`, `GET /api/v1/sources/{id}`, `GET /api/v1/sources/{id}/spans/{span_id}` | Intake and citation lookup | S02, S08 |
| CE | `GET /api/v1/works`, `GET /api/v1/works/{id}`, `GET /api/v1/claims?state=proposed` | Browse and review | S02 |
| CE | `POST /api/v1/claims/{id}/approve`, `…/reject`, `…/revoke`, `PATCH /api/v1/claims/{id}` | Approval transitions | S02 |
| CE | `PATCH /api/v1/claims/{id}/disclosure` | Change `processing` or `publication` | S02 |
| JD | `POST /api/v1/job-snapshots`, `POST /api/v1/job-snapshots/{id}/confirm` | Snapshot and requirements | S04 |
| JD/RS | `GET /api/v1/role-lenses`, `GET /api/v1/role-lenses/{id}` | Lens status, selectability and provisional fields | S04, S05 |
| JD | `POST /api/v1/job-snapshots/{id}/matches` (202), `GET …/matches` | Evidence matrix | S04 |
| RS | `POST /api/v1/resumes`, `GET` / `PATCH /api/v1/resumes/{doc}/revisions/{rev}` | Draft save and load | S05 |
| RS | `POST /api/v1/resumes/{doc}/revisions/{rev}/proposals` (202) | Generate alternatives | S05 |
| RS | `POST /api/v1/resumes/{doc}/revisions/{rev}/candidate-renders` (202) | Candidate PDF of the exact draft version | S06 |
| RS | `POST /api/v1/resumes/{doc}/revisions/{rev}/approve` | Approve this exact revision and its candidate | S06 |
| RS | `GET /api/v1/exports/{artifact_id}`, `GET /api/v1/exports/{artifact_id}/file` | Manifest. The file is served only for `released` artifacts; candidates have a preview-only stream. | S06 |
| AP | `POST /api/v1/applications`, `POST /api/v1/applications/{id}/events` | Package and status history | S07 |
| OD | `GET/POST /api/v1/job-sources`, `POST /api/v1/search-intents/{id}/runs` (202), `GET /api/v1/opportunities` | Discovery | S03 |
| OD | `POST /api/v1/opportunities/{id}/unmerge` | Deduplication correction | S03 |
| LI | `POST /api/v1/learning-sessions`, `POST /api/v1/learning-sessions/{id}/lessons` (202), `GET /api/v1/lessons/{id}` | Walkthrough | S08, S09 |
| LI | `POST /api/v1/reference-resolutions/{id}/resolve` | User resolves an ambiguous reference | S09 |
| LG | `GET /api/v1/concepts/{id}`, `POST /api/v1/self-reports` | Concepts and plan | S10 |
| PQ | `POST /api/v1/practice-sets` (202), `POST /api/v1/questions/{id}/attempts`, `POST /api/v1/attempts/{id}/appeal` | Practice | S11 |
| BR | `GET /api/v1/bridge-proposals`, `POST /api/v1/bridge-proposals/{id}/accept`, `…/reject` | Bridge approvals | S12 |
| OP | `POST /api/v1/backups` (202), `GET /api/v1/backups` | Backup | S13 |

Restore is deliberately not in the HTTP API. It runs from the CLI only (§13.4).

### 6.5 JSON examples (Illustrative; all content is hypothetical)

**A user-approved fact claim (CE).** This example shows the ID, version, owner, disclosure and provenance fields.

```json
{
  "id": "fact_01JDZ8M4QK7V3T5X2N9P6R1A0B",
  "owner_id": "usr_01JDZ7Y0B3Q2",
  "version": 4,
  "work_id": "work_01JDZ81F7S2C",
  "kind": "metric",
  "state": "user_approved",
  "evidence_basis": "source_attached",
  "statement": "Reduced median listing-review time in a hypothetical marketplace pilot",
  "metric": {
    "value": 30, "unit": "percent", "direction": "decrease",
    "baseline": "median review time, pre-pilot", "denominator": "listings reviewed in pilot",
    "window": {"start": "2024-01", "end": "2024-06"}, "basis": "period",
    "population": "pilot region only", "attribution": "team result; user led requirements and rollout plan"
  },
  "contribution_verb": "led",
  "sources": [{"span_id": "span_01JDZ84KX0", "artifact_id": "src_01JDZ83Q", "artifact_version": 1, "quote_sha256": "9f2c…"}],
  "processing": "local_only",
  "publication": "public_wording_approved",
  "approved_public_wording": "Led requirements and rollout for a pilot that cut median review time 30% (team result, 6 months).",
  "approved_by": "usr_01JDZ7Y0B3Q2",
  "approved_at": "2026-11-30T09:12:44Z",
  "supersedes_id": "fact_01JDZ8KZ…"
}
```

Approval and permission to send are separate. This claim is `processing=local_only`, so it can never go to an external model. Its approved public wording may still appear in a released PDF, because `publication` allows it.

**Approving a claim: request and failure modes.**

```http
POST /api/v1/claims/fact_01JDZ8M4QK7V3T5X2N9P6R1A0B/approve      (Illustrative)
If-Match: "v3"
Idempotency-Key: 6f1c5a8e-3b2d-4b8f-9e0a-2c1d7f4e9b10
X-Forge-CSRF: 3q9…
Origin: http://127.0.0.1:8000
Content-Type: application/json

{"approved_public_wording": "Led requirements and rollout …", "publication": "public_wording_approved"}
```

| Response | When |
|---|---|
| `200`, with `version: 4` | The approval succeeds. |
| `412` | Another tab changed the claim first. |
| `409 invalid_transition` | The claim is `revoked`. |
| `403` | The CSRF token or Origin check fails, or the caller is not the owner. |

The `fact_claim.approved` outbox row (§7.3) is written in the same transaction as the approval.

**JD snapshot and requirement set (JD).** These are two separate records, each with its own version:

- **Fetched snapshot.** The immutable record of what was retrieved or pasted.
- **Requirement set.** A versioned record of what the user confirmed.

A new fetch creates a new snapshot. Confirming requirements creates a new requirement-set version. Neither one overwrites the other. Matching and tailoring can start only from a `confirmed` requirement set, which matches PRD JD-01 and the deduplication/freshness rules.

```json
{
  "id": "jds_01JE0A2C9N", "owner_id": "usr_01JDZ7Y0B3Q2", "version": 1, "immutable": true, "kind": "fetched_snapshot",
  "origin": {"type": "url", "submitted_url": "https://boards.greenhouse.io/examplecorp/jobs/1234",
             "canonical_url": "https://boards.greenhouse.io/examplecorp/jobs/1234", "adapter": "greenhouse_v1",
             "retrieved_at": "2026-11-30T08:01:10Z", "http_status": 200, "redirects": 0},
  "content_sha256": "c41b…",
  "extraction_quality": "full_description",
  "posting_date": {"value": null, "basis": "not_stated"},
  "processing": "external_allowed", "publication": "private", "untrusted": true
}
```

```json
{
  "id": "jrq_01JE0A4M1P", "owner_id": "usr_01JDZ7Y0B3Q2", "version": 2, "state": "confirmed",
  "snapshot": {"id": "jds_01JE0A2C9N", "version": 1, "content_sha256": "c41b…"},
  "requirements": [
    {"id": "req_01", "kind": "must", "text": "Experience coordinating cross-team technical launches",
     "quote_span": {"char_range": [1180, 1236]}, "user_edited": false},
    {"id": "req_02", "kind": "nice", "text": "Familiarity with event-driven architectures",
     "quote_span": {"char_range": [1302, 1347]}, "user_edited": true}
  ],
  "unknowns": ["compensation", "work_authorisation"],
  "confirmed_by": "usr_01JDZ7Y0B3Q2", "confirmed_at": "2026-11-30T08:05:40Z", "supersedes_version": 1
}
```

- The company and URL are fictitious.
- A pasted JD has `origin.type: "paste"` and no URL.
- A page that requires login gets `extraction_quality: "blocked"` and falls back to pasting. It never produces a confirmed requirement set (A03).
- `job_snapshot.confirmed` in §7.3 means that a requirement-set version was confirmed.

**Draft resume revision (RS).** Each block stores its complete selected text.

```json
{
  "id": "rev_01JE0B7T", "document_id": "doc_01JE0B5P", "owner_id": "usr_01JDZ7Y0B3Q2",
  "version": 12, "state": "draft", "parent_revision_id": "rev_01JE0AZZ",
  "role_lens": {"id": "lens_tpm", "rubric_version": "tpm-2026.11.1"},
  "job_snapshot": {"id": "jds_01JE0A2C9N", "version": 1},
  "profile_basis": {"claim_set_sha256": "e7a0…", "claim_count": 41},
  "template": {"id": "tpl_conservative_a4", "version": "1.0.0", "page_cap": 2},
  "blocks": [{
    "id": "blk_01JE0B8E", "section": "experience", "work_id": "work_01JDZ81F7S2C", "order": 3,
    "original_text": "Led pilot for listing review improvements.",
    "selected": {"origin": "alternative", "alternative_id": "alt_01JE0B9C",
                 "text": "Led requirements and rollout for a pilot that cut median review time 30% (team result, 6 months)."},
    "alternatives": [{"id": "alt_01JE0B9C", "text": "Led requirements and rollout …", "task_id": "tsk_01JE0B90",
                      "model_call_id": "mc_01JE0B91", "prompt_version": "rs-tailor-0.3"}],
    "custom_text": null,
    "decision": {"state": "accepted", "decided_at": "2026-11-30T09:30:02Z"},
    "claim_refs": [{"claim_id": "fact_01JDZ8M4QK7V3T5X2N9P6R1A0B", "claim_version": 4}],
    "check": {"state": "passed", "run_id": "ccr_01JE0BA1", "warnings": []}
  }],
  "draft_content_sha256": "5b8e…"
}
```

**Role lens (JD/RS).** A role lens is a versioned rubric. Its status tells the UI how far to trust it and whether it can be selected.

```json
{
  "id": "lens_fde", "version": 3, "rubric_version": "fde-2026.11.0",
  "label": "Forward Deployed Engineer",
  "status": "provisional",
  "selectable": false,
  "selectable_gate": {"requires": "PRD D01 user approval of this lens and rubric version", "approved": false},
  "provisional_fields": ["coding_readiness", "implementation_depth"],
  "unsupported_dimensions": [{"id": "coding_readiness", "display": "Not assessed; this lens cannot certify hands-on coding"}],
  "role_framework_sources": [{"type": "user_selected_jds", "count": 4, "window": "2026-10..2026-11"}],
  "approved_by_user": false
}
```

- `status` is one of `supported`, `provisional` or `disabled`.
- A `provisional` lens is **not selectable** (`selectable: false`). `selectable` can become `true` only after the user explicitly approves this lens and rubric version under PRD D01 (DP A04.2). That approval is a user request with `If-Match`, and it is recorded with approver, time and rubric version.
- Even after that approval, assessments and resumes built under the lens show the warning text for its `provisional_fields`, and an unsupported dimension is never presented as met. A new rubric version resets `selectable` to `false` until the user approves again.
- Lens rows are system or user configuration, not user-owned evidence, so `processing` and `publication` do not apply.
- The lens list endpoint is `GET /api/v1/role-lenses` (Illustrative).
- Any lens change emits `skill_mapping.changed` for the affected skills.

**Bridge proposal (BR).**

```json
{
  "id": "brp_01JE0D11", "owner_id": "usr_01JDZ7Y0B3Q2", "version": 1, "state": "open",
  "direction": "learning_to_career",
  "proposed_action": {"type": "add_learning_note", "section": "learning",
                      "wording": "Studied idempotent consumers and the outbox pattern (self-study; assessed in practice)"},
  "evidence": [{"type": "mastery", "concept_id": "cpt_outbox", "stage": "can_apply",
                "attempt_ids": ["att_01JE0C7", "att_01JE0C9"], "independent_attempts": 2, "hinted": 0, "uncertainty": "moderate"}],
  "forbidden_effects": ["employment", "impact_metrics", "production_claims", "submitted_artifacts"],
  "policy_version": "bridge-0.2", "origin_event_id": "evt_01JE0D0Z",
  "processing": "local_only", "publication": "private"
}
```

**Task resource (OP).**

```json
{
  "id": "tsk_01JE0B90", "owner_id": "usr_01JDZ7Y0B3Q2", "version": 5,
  "operation": "rs.generate_alternatives", "op_version": 1, "state": "succeeded", "stage": "validated",
  "inputs": [{"type": "resume_revision", "id": "rev_01JE0B7T", "version": 11},
             {"type": "job_snapshot", "id": "jds_01JE0A2C9N", "version": 1}],
  "attempt": 1, "max_attempts": 3,
  "budget": {"reserved_input_tokens": 6000, "reserved_output_tokens": 1500, "used_input_tokens": 4120, "used_output_tokens": 610,
             "currency_cost": {"value": null, "status": "unknown_no_price_configured"}},
  "result_refs": [{"type": "block_alternative", "id": "alt_01JE0B9C"}],
  "stale": false, "error": null
}
```

---

## 7. Durable tasks and transactional outbox

### 7.1 Task table and lifecycle

**States:**

```text
queued → running → succeeded | failed | partial | awaiting_input | cancelled
running → queued        (retry with backoff)
```

**Columns:** `id`, `owner_id`, `operation`, `op_version`, `input_refs` (IDs and versions only), `params` (non-restricted scalars only), `dedupe_key`, `state`, `stage`, `priority`, `run_after`, `lease_owner`, `lease_expires_at`, `attempt`, `max_attempts`, `cancel_requested`, `budget_reservation_id`, `result_refs`, `error_code`, `error_detail_redacted`, `created_at`, `updated_at`.

**Lease acquisition.** One short `BEGIN IMMEDIATE` transaction claims the next due task:

```sql
UPDATE tasks
   SET state='running', lease_owner=:worker, lease_expires_at=:now_plus_120s, attempt=attempt+1, version=version+1
 WHERE id = (SELECT id FROM tasks
              WHERE state='queued' AND run_after<=:now AND cancel_requested=0
              ORDER BY priority, created_at LIMIT 1)
RETURNING id, owner_id, operation, op_version, input_refs, params;
```

- **Heartbeats.** The worker extends its lease every 30 seconds.
- **Expired leases.** A sweeper requeues the task, or fails it when no attempts remain.
- **Concurrency limits** apply per operation family. Proposed defaults: model 2, fetch 4, render 1, import 1.
- **Checkpoints.** A task records each completed stage (e.g. `fetched`, `extracted`, `validated`) together with the IDs of derived records. A retry resumes from the last checkpoint.
- **Cancellation** sets `cancel_requested=1`.
  - The worker checks this flag before every paid call or fetch.
  - An HTTP request already in flight completes, and its usage is recorded.
  - Proposals already created are kept and labelled `cancelled_partial`.
- **`awaiting_input`** means the task needs the user, for example to resolve an ambiguous reference or a blocked URL. The task stores a question ID, and the user's answer requeues it.

### 7.2 Task idempotency and duplicates

- **No duplicate enqueue.**
  - `dedupe_key = sha256(owner_id, operation, op_version, sorted input_refs, params)`.
  - A unique partial index on `dedupe_key WHERE state IN ('queued','running','awaiting_input')` blocks a second active copy.
  - Re-requesting returns the existing task.
- **Additive, content-keyed results.** Derived rows (alternatives, lesson versions, candidate artifacts) carry `(task_id, content_sha256)` with a unique constraint. A retry that produces the same output finds the existing row instead of adding a copy.
- **Tasks never approve, release, submit or send.** Approval and release are user requests, so recovering a lease cannot duplicate an approval or an external action (A19). External messages such as email and Slack are out of scope.
- **Paid calls under retry.**
  1. A model call is written to `model_calls` as `dispatched` *before* it is sent.
  2. If the lease expires while a call is still `dispatched` with no response, the call's ledger entry gets `status: "uncertain"`.
  3. Its reserved tokens count as spent, so spend is never under-counted.
  4. **There is no blind paid retry.** The task moves to `awaiting_input` with the reason `paid_call_outcome_unknown`. S01 and S13 show the reserved usage. Only the user can choose to retry, which needs new budget headroom, or cancel.
  5. An automatic retry would be allowed only if the provider documented an idempotency guarantee for the exact API used. No such guarantee is assumed (O-18).
  6. Free, deterministic stages (local parsing, validation) may retry automatically.

### 7.3 Outbox events: envelope, delivery and failure

A domain write and its event commit in **the same SQLite transaction**. The worker's dispatcher reads committed events in `seq` order and hands them to consumers registered in code. This is an in-process registry, not a broker.

```sql
outbox_events(seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE, owner_id TEXT NOT NULL,
              type TEXT NOT NULL, schema_version INTEGER NOT NULL,
              subject_type TEXT, subject_id TEXT, subject_version INTEGER,
              payload TEXT /* JSON: ids, versions, codes only */,
              caused_by_request_id TEXT, caused_by_task_id TEXT, created_at TEXT)
event_consumptions(consumer TEXT, event_id TEXT, status TEXT /* applied|skipped_stale|failed|parked */,
                   attempts INTEGER, last_error_code TEXT, processed_at TEXT,
                   PRIMARY KEY (consumer, event_id))
```

**Envelope example (Illustrative):**

```json
{
  "event_id": "evt_01JE0E4R", "seq": 18233, "type": "fact_claim.revoked", "schema_version": 1,
  "owner_id": "usr_01JDZ7Y0B3Q2",
  "subject": {"type": "fact_claim", "id": "fact_01JDZ8M4QK7V3T5X2N9P6R1A0B", "version": 5},
  "payload": {"previous_state": "user_approved", "reason_code": "user_correction"},
  "caused_by_request_id": "req_01JE0E4Q", "caused_by_task_id": null,
  "created_at": "2026-11-30T11:02:00Z"
}
```

**Initial event catalogue (Proposed):**

| Event | Producer | Consumers and their effect |
|---|---|---|
| `fact_claim.approved`, `.revoked`, `.superseded` | CE | `jd.match` marks matches stale. `rs.invalidation` flags drafts and candidates and blocks new releases. `ap.watch` warns on packages without changing artifacts. `graph.projection` refreshes. `br` re-evaluates open proposals. |
| `claim.disclosure_changed` | CE | `rs.invalidation`. `retrieval` filters its index. `op.model_gateway` purges its cache. |
| `job_snapshot.confirmed` | JD | `jd.match` enqueues matching. `od` links the snapshot to its opportunity. |
| `skill_mapping.changed` | Vocabulary | `jd.match`, `lg`, `br` and `graph.projection` mark affected items stale. |
| `resume_revision.approved` | RS | `ap` enables packaging. `graph.projection` refreshes. |
| `export_artifact.released` | RS | `ap` makes the artifact attachable. |
| `assessment.recorded` | PQ | `lg` updates the mastery projection. `br` may create a proposal. |
| `lesson.versioned` | LI | `pq` marks questions generated from older versions `source_changed`. |
| `opportunity.closure_inferred` | OD | `ap` warns on shortlisted items. |

**Delivery contract:**

1. **At-least-once delivery, applied exactly once per consumer.** The consumer inserts `(consumer, event_id)` into `event_consumptions` in the same transaction as its own writes. A duplicate key means the event was already applied, so the consumer skips it. A crash after the domain commit but before dispatch is safe: the event is still in the outbox and is delivered on restart.
2. **Staleness check.** The consumer compares `subject_version` with the record's current version. If the record has moved on, the consumer applies only effects that are still valid (for example, a staleness flag) and records `skipped_stale` for the rest. It never re-derives anything from superseded data.
3. **Ordering.** Events are ordered per consumer and per subject, not globally across consumers. A consumer handles one owner's events in `seq` order.
4. **Failure.**
   - A failed event is retried with exponential backoff.
   - After 5 attempts it is `parked` and shown in S13 with its error code.
   - A parked event blocks only that consumer, and only for that subject. Other consumers continue.
   - Replay is an explicit owner action.
5. **Schema evolution.** Each consumer declares the `schema_version` values it accepts. An unknown version parks the event; it is never guessed at.
6. **Write limits.** Consumers may create proposals, staleness flags and tasks. They never change approval state that belongs to another domain.
7. **Security.**
   - Payloads carry IDs, versions and codes only. Claim text, transcript content, answers and secrets never appear in an event.
   - `owner_id` is mandatory, and every consumer re-reads the subject through the owner-scoped repository.
   - Events cannot be created over HTTP.
   - Outbox rows follow the retention policy: applied events are pruned after 30 days (Proposed). Audit records are kept separately.

### 7.4 Staleness model

- Every derived record stores two fields:
  - `input_fingerprint = sha256(sorted (type, id, version))`
  - `stale` / `stale_reason`
- Derived records here mean matches, claim checks, candidate renders, lessons, questions and mastery projections.
- Readers recompute the fingerprint against current versions. Staleness never overwrites the derived content. The UI shows, for example, "Based on fact v4; current v5 (revoked)."
- Approval and release recompute the fingerprint and refuse to proceed on any mismatch (§10).
- Historical released artifacts stay immutable and only gain a warning (A20).

### 7.5 Concurrency between web and worker

- **Who writes what.** `web` owns approval and user-edit writes. `worker` owns derived writes. Both use short `BEGIN IMMEDIATE` transactions under `busy_timeout`.
- **Results against an older version.** Suppose a worker produces alternatives against revision version 11 while the user has already saved version 12. The alternatives are stored and labelled `based_on_older_revision`, and the worker never changes the user's selection.
- **`SQLITE_BUSY` handling.**
  - On a `web` request, retry with jitter up to 3 times, then return `503 retry_later`.
  - The `worker` keeps retrying with backoff while it continues to heartbeat.

---

## 8. Graph bridge semantics

### 8.1 Independent evidence dimensions per skill or concept

| Dimension | Source records | Writer | What it may claim | What it can never do |
|---|---|---|---|---|
| **Work evidence** | User-approved `fact_claims`, linked to skill IDs through reviewed mappings | CE (user approval) | "Used in work", with scope, role, period and attribution | Be raised by quiz results, or inferred from a team or role name alone |
| **Self-report** | `self_reports`: dated user statements and confidence ratings | LG (user input) | A prior for personalisation, and the gap between stated confidence and assessed result | Count as mastery or as a work claim |
| **Mastery** | `attempts` and `grades`, summarised in `mastery_projection` | LG (from PQ events) | A stage (`unknown`, `introduced`, `can_explain`, `can_apply`, `can_transfer`) with evidence count, recency, hints and uncertainty | Create or change employment, impact, production or ownership claims |
| *Exposure* (supporting) | `exposures`: a lesson the user viewed or generated | LI | "Studied" | Count as mastery |

The UI never merges these dimensions into a single "expert" flag. When one dimension is strong and another is unknown, it shows both, for example: "work use recorded; current conceptual assessment not yet completed."

### 8.2 Typed edges

The two graphs share skill and concept IDs but keep separate edge sets. All edges live in the same SQLite database.

| Edge | From → To | Graph | Writer | Meaning |
|---|---|---|---|---|
| `evidences` | fact_claim → skill | career | CE, through a reviewed mapping | Work evidence for the skill |
| `requires` | requirement → skill | career (demand view) | JD | Demand signal |
| `teaches` | lesson_step → concept | learning | LI | Source of exposure |
| `demonstrates` | attempt → concept | learning | PQ | Mastery observation |
| `prerequisite_of`, `confuses_with` | concept → concept | learning | LI or LG, user-reviewable | Plan ordering and misconceptions |
| `same_as`, `related_to` | concept ↔ skill | bridge | Vocabulary, after user review | Shared IDs. Similar wording never implies equivalence by itself. |
| `derived_from` | derived record → its inputs | all | All writers | Lineage for the independence checks in §8.4 |
| `proposes` | bridge_proposal → target | bridge | BR | A pending change only |

### 8.3 Flow rules

**Career → learning (BR, B-02).**

The bridge follows each requirement to its skill, then to that skill's work evidence and mastery, and classifies the gap:

| Gap type | What the bridge does |
|---|---|
| `missing_context` | Creates a CE work question |
| `conceptual` | Suggests an LI lesson |
| `articulation` | Creates a PQ story-practice item |
| `experience_gap` | Adds an honest note that study cannot replace the missing experience |

Each of these is a suggestion or proposal. None changes evidence directly.

**Learning → career (BR, B-03).**

1. An `assessment.recorded` event may create a `bridge_proposal`. Its action must come from a fixed enum:
   - `add_learning_note`
   - `add_project`, allowed only when the evidence includes a reviewed personal-project artifact
   - `add_working_knowledge_note`, allowed only under a user-approved policy version (O-11)
2. **User approval boundary.** A proposal is only a proposal. To accept it, the user reviews the evidence and wording in S12, optionally edits the wording, and sends an authenticated, CSRF-checked accept request with `If-Match`. The server rejects any request with `actor="worker"`. A user request is **necessary but not sufficient**: what happens next depends on the proposal's action type.

   | Action type | Result of user acceptance in S12 | Further review |
   |---|---|---|
   | `add_learning_note` | A **learning-only note** of kind `learning`, labelled "Studied …", "Self-study: …" or "Assessed in practice: …". The note starts `publication=private`. | None. A learning note is not a factual career claim and never counts as work evidence. |
   | `add_project`, `add_working_knowledge_note` (only under a user-approved policy), or any wording that would state a fact about the user's work or projects | BR calls `CareerEvidence.stage_from_bridge`, which creates a **`proposed`** CE claim linked to the evidence (`bridge_proposal_id`, `policy_version`). Acceptance in S12 never creates a `user_approved` factual claim directly. | **Separate CE review in S02.** It covers the exact claim text, source attachment, scope, disclosure and any conflicts, through the normal `approve_claim` path. Conflicting or contradicting evidence stays visibly unresolved. Acceptance never marks a conflict as resolved, in line with PRD BR-07. |

3. CE validators apply to every bridge-originated record:
   - Kinds are limited to `learning`, `project` and `working_knowledge`. A bridge-originated record can never be `employment`, `metric`, `outcome` or `production`.
   - Learning notes must use learning-only labels.
   - Ownership and impact verbs ("led", "built", "delivered", "owned") and metric tokens are rejected.
   - A `project` claim needs a reviewed personal-project artifact, and its scope is taken from that artifact.
4. Accepting never modifies existing employment, metric or production claims, and it never touches submitted artifacts.

**Privacy.**

- Work content marked `processing=local_only` never goes into a tutor or quiz prompt that is sent externally.
- Study exports exclude private work examples unless the user selects sanitised wording for them.

### 8.4 Preventing evidence amplification

Two items share a *root* if their `derived_from` closures meet at the same source span or artifact. Support counts only items with **independent roots**. In practice:

- A resume bullet derived from claim X does not corroborate X.
- A quiz item generated from lesson step S does not validate the teacher's statement in S.
- Hinted, revealed or repeated attempts are not independent mastery evidence.
- Disputed or appealed items count for nothing until they are resolved.

`evidence_basis = independently_corroborated` requires a root outside both the user's assertion and the claim's own derivation chain. It also requires user review.

---

## 9. Source provenance and source pipeline

### 9.1 Citations

Every material generated statement carries `citations[]`. That covers lesson steps, diagram nodes and edges, questions, feedback and match explanations.

```json
{"tag": "observed_in_source",
 "span": {"artifact_id": "src_code_01JE", "artifact_version": 1, "path": "svc/outbox.py", "content_sha256": "1d0e…",
          "repo_commit": null, "lines": [42, 67]},
 "quote": "def dispatch(batch):", "quote_check": "exact_match"}
```

**Tags.**

| Tag | Meaning |
|---|---|
| `stated` | The transcript says it. |
| `observed_in_source` | Static code shows it. |
| `inferred` | It was reasoned from the sources, not stated or shown. |
| `external_reference` | It comes from outside the sources and carries a URL and retrieval date. |
| `unresolved` | It cannot be tied to a source. |

**Quote check.** `quote_check` is mechanical. The quote must exist, after whitespace normalisation, inside the cited span.

- A quote that fails the check downgrades the statement to `inferred`, or the statement is dropped.
- Passing the check proves only that the quoted text exists in the source. It does not prove the interpretation.

**What may be quizzed as fact.** Only `stated` and `observed_in_source` statements may become quiz facts (PQ).

**Unknown code version.** `repo_commit: null` means the code version is unknown, and the lesson shows a lower mapping confidence.

### 9.2 Ambiguous references (LI, A13)

```json
{
  "id": "rr_01JE0F2A", "lesson_step_id": "ls_01JE0F1Z", "phrase": "look at this part here",
  "transcript_span": {"artifact_id": "src_tr_01JE", "line_range": [311, 314], "timestamp": "00:41:12"},
  "candidates": [
    {"path": "svc/outbox.py", "lines": [42, 67], "signals": ["symbol 'dispatch' mentioned at line 309"], "rank_score": 0.58},
    {"path": "svc/legacy_outbox.py", "lines": [10, 31], "signals": ["same symbol name"], "rank_score": 0.41}
  ],
  "chosen": null, "state": "unresolved_needs_user",
  "reason": "two files define dispatch(); no commit recorded",
  "ask": "Which file was on screen at 00:41? A snippet or screenshot would resolve this."
}
```

- `rank_score` is a heuristic rank, not a calibrated probability.
- A reference is auto-resolved only when exactly one candidate has a deterministic signal, such as an exact path or symbol named in the same span.
- In every other case the reference stays unresolved until the user answers.
- An unresolved reference never creates a quiz item or a career claim.

### 9.3 Opportunity source pipeline (OD)

Adapters implement a typed `SourceAdapter` interface: `capabilities()`, `list(intent)`, `get(job_ref)`, `terms_status`. They are tried in this order:

1. **Native ATS adapters.** These are the first enabled option. Each is off until the user enables discovery and adds employer boards.

   | ATS | Endpoint |
   |---|---|
   | Greenhouse | `GET boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true` |
   | Lever | `GET api.lever.co/v0/postings/{site}` |
   | Ashby | `GET api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true` |

   These endpoints come from the public docs as summarised in the research note. Rate limits and terms have not been reviewed (O-09). Each employer needs a board slug, so S03 shows coverage per employer.
2. **Single-page fetch.** This applies only to a career-page URL the user has added. The fetcher does not follow links.
3. **Optional crawler.** Crawl4AI runs in the `crawler` container, off by default. It is used only for sources marked as permitted after a terms review.
   - Up to 20 pages per source per run, at depth ≤ 2, within the same registrable domain (Proposed).
   - Stealth and undetected-browser modes are disabled in configuration, and startup verifies that they are off.
4. **Paste or manual import.** Always available.

JobSpy is a separate opt-in adapter. LinkedIn is excluded from it and the user sees a terms warning.

**Safe fetcher (`op.egress`).** JD URLs, the adapters and the crawler's front door all share it.

- **Default state.** Off until the user enables a destination class in S13. The worker re-checks that setting at send time.
- **Scheme and port.** `https` only. `http` is allowed only for allowlisted domains the user explicitly marks. Ports 443 and 80 only.
- **Destination checks.** The fetcher resolves DNS itself and rejects any destination that resolves to:
  - loopback, RFC 1918, link-local, CGNAT or multicast addresses;
  - IPv6 ULA or link-local addresses;
  - `0.0.0.0/8` or `169.254.169.254`;
  - a Docker service name.

  It then connects to the **pinned, validated IP** with the correct SNI and Host header, which defeats DNS rebinding. It follows redirects manually, at most 3, and re-validates every hop.
- **Limits.** At most 2 MB and 15 s per request. Only HTML, JSON or text content types. No cookies, stored credentials or auth headers. A fixed, honest User-Agent.
- **Robots.** Robots directives are honoured for crawling. Robots permission is not legal permission.
- **Politeness and caching.** Rate limits per domain, backoff on 429 and 5xx responses, and an ETag/Last-Modified cache.
- **Allowlist.** Model provider hosts and ATS API hosts are fixed. Career-page domains are added by user action. Everything else is refused, and the log records the domain only.
- **Freshness.** A failed run records `source_run.failed` and never closes jobs. A job closes only on an explicit signal or after N successful runs that no longer show it (default 3, Proposed). The system keeps `first_seen`, `last_seen`, `last_checked` and `closure_basis`.
- **Deduplication.** Records match first on employer plus requisition ID or canonical URL, then on conservative title and location similarity. Lineage is stored, and merges are reversible (A11).

---

## 10. Resume save/reload, candidate render, approval and release

### 10.1 Save and reload (RS, A05, A06)

- **Autosave.** An autosave is a `PATCH` with `If-Match` carrying a JSON Merge Patch. It may change only these block fields: `selected`, `custom_text`, `decision`, `order`, plus section metadata.
- **Reload.** The server stores the **complete selected text** of every block, and reload returns exactly that. The client never rebuilds text from a choice key.
- **Alternatives** are persisted rows, so `alt_…` always resolves to its stored text. Legacy choices that point to alternatives that were never stored become `needs_resolution` (§13).
- **Undo.** Every committed draft version is kept as `revision_history(version, patch, at)`. Undo applies the reverse patch and creates a new version.
- **Diff.** A diff against the master resume or a previous approved revision is computed block ID by block ID.
- **No auto-selection.** A newly generated alternative is never selected automatically. The original text stays selected until the user chooses another option.
- **Edits reset approval.** Editing an accepted block sets its decision back to `proposed`, clears its check, and marks any candidate render stale.

### 10.2 Candidate render before approval

1. The user asks for a candidate render of draft version *n*. The request carries `If-Match: "vn"`.
2. The worker computes `draft_content_sha256` from the canonical JSON. That form has sorted keys, UTF-8 encoding, normalised whitespace and no volatile fields.
3. The worker renders and validates the PDF (§10.4). It stores the result as an `export_artifact` with `state=candidate`, bound to `(revision_id, version n, content_sha256)`.
4. S06 shows this **actual PDF**, labelled "Candidate, not approved". A candidate artifact cannot be downloaded as a release, attached to an application, or served by the release file route.
5. Any later draft change makes the candidate stale.

### 10.3 Approval of the exact revision, then release

`approve` (Illustrative) requires `If-Match` and the `candidate_artifact_id`. It runs in one transaction:

1. **Gates.** Approval refuses unless all of the following hold:
   - The candidate is `validated` and not stale. It belongs to this owner and this revision ID and version. Its `content_sha256` equals the revision's current canonical hash. It has not already been released for another revision (no hash reuse).
   - Every block's decision is `accepted` or `kept_original`.
   - Every material claim reference points to a `user_approved` claim at its current version.
   - No `blocking` claim-check result is open. Blocking checks cover unsupported ownership, unit, period, denominator, date, cross-work mixing and confidential terms.
   - Every block's `publication` permits release.
   - All mandatory template fields are present.
2. **Freeze.** The revision becomes `approved`, with `content_sha256` recorded. A database trigger rejects any `UPDATE` to approved revisions and their blocks.
3. **Release.** The same artifact moves from `candidate` to `released` without re-rendering. The PDF the user previewed is therefore byte-identical to the download, and `pdf_sha256` does not change. Emit `resume_revision.approved` and `export_artifact.released`.
4. **Later edits.** Further edits create a draft child revision through `parent_revision_id`.

**Claim checks.** Checks come in two layers. A model-assisted semantic review can add `warning` results but can never clear a `blocking` one. There is no "AI verified" override, and the JD is never treated as candidate evidence.

| Layer | Checks | Can block? |
|---|---|---|
| Deterministic | Titles, dates and employers against `employments`. Metric tuples against `metrics`. Newly introduced numbers or tools. Existing `guard.py` token warnings. | Yes |
| Model-assisted semantic review | Adds `warning` results | No |

### 10.4 Renderer and validation

1. **HTML.** The worker builds HTML server-side from the canonical revision, using a versioned template.
   - All values are escaped, and the document contains no scripts.
   - Fonts are bundled locally, licence-checked and referenced by hash.
   - The CSP is `default-src 'none'; style-src 'self'; font-src 'self'; img-src data:`.
2. **Render call.** The worker calls the renderer's internal endpoint with `{html, assets, page, timeout_ms}`. The renderer:
   - runs Chromium with JavaScript disabled for the document;
   - intercepts requests and allows bundled assets only;
   - has no `file://` access, no downloads and no network route;
   - uses a fresh browser context per job;
   - enforces CPU, memory and PID limits.

   It returns the PDF bytes and a **layout report**: the page for each block, plus any element that overflows or is hidden.
3. **Validation.** The worker checks all of the following:
   - The page count is within the cap.
   - The normalised extracted text contains every block's selected text, in order, with nothing extra beyond template labels.
   - All fonts are embedded.
   - No text is below the minimum font size. The renderer never shrinks text to fit.
   - The layout report shows no overflow or clipping.
   - The PDF metadata contains no restricted content.

   If any check fails, the result is a report with suggested cuts, and the candidate is not approvable.
4. **Manifest example (Illustrative):**

```json
{
  "id": "art_01JE0G9K", "owner_id": "usr_01JDZ7Y0B3Q2", "version": 2, "state": "released", "immutable": true,
  "revision": {"id": "rev_01JE0B7T", "version": 12, "content_sha256": "5b8e…"},
  "template": {"id": "tpl_conservative_a4", "version": "1.0.0"},
  "renderer": {"image_digest": "recorded at build", "chromium_version": "recorded at runtime"},
  "fonts": [{"family": "bundled sans", "sha256": "…"}],
  "pdf_sha256": "a90f…", "bytes": 84213, "pages": 2,
  "validation": {"state": "passed", "text_parity": "exact_normalised", "overflow": [], "min_font_pt": 10},
  "rendered_at": "2026-11-30T09:41:03Z", "released_at": "2026-11-30T09:44:20Z",
  "processing": "local_only", "publication": "public_wording_approved"
}
```

Whether two separate renders of the same content produce identical bytes is **UNKNOWN**. The candidate-promotion design avoids depending on it. Application packages (AP) reference the artifact ID and `pdf_sha256` of a `released` artifact, and never a draft or candidate.

---

## 11. Security and privacy controls

### 11.1 Restricted-payload handling

- **Data classes.** Each record falls into one class, derived from its `processing` value and record type: `career_private`, `career_public_wording`, `jd_public`, `course_private`, `code_selected`, `answers` or `secrets`.
- **Single egress gate.**
  - `ModelGateway.build_bundle(ctx, purpose, refs)` loads records by reference.
  - It drops anything not permitted for that purpose, record `processing` and grant data class.
  - It records a manifest: `bundle_sha256`, item IDs and versions, data classes and byte count. The manifest never includes content.
  - The `send` step accepts only a `Bundle` object, never a raw string.
  - S13 offers an optional local egress preview.
- **Content never leaves domain tables and files.** Task rows, outbox payloads, logs, problem responses and metrics carry IDs and codes only.
- **Unclassified means local.** Unclassified content is treated as `local_only`. Classification is done by the user or by deterministic rules, never by an external model.
- **Inheritance.** Derived material inherits the strictest restriction of its inputs, unless the user approves sanitised public wording. The private-to-public mapping is kept locally.
- **Secrets in uploads.** Uploads are scanned for high-signal secret patterns. A match is rejected or quarantined (A21). Secrets are never echoed back.
- **Debug capture.** Off by default. When enabled it is local, redacted, expires after 7 days (Proposed) and can be deleted.

### 11.2 Permission validation in the worker, not a request ContextVar

**Why the current approach cannot carry over.** The current code (Observed) sets a ContextVar in `current_user`, and only for the duration of a request. A background task runs after that request has ended. It would find the variable empty, or holding another request's value.

**What the worker does for each task.**

1. Load `owner_id` from the task row and confirm that the user exists and is active.
2. Load the current **egress settings, model grant and budget** from the database. Check four things **at send time**:
   - the destination class is enabled;
   - the grant covers the bundle's data classes and the purpose;
   - the grant has not been revoked since the task was queued;
   - enough budget remains.
3. Re-read the inputs by ID and version, then re-check owner and `processing`. If any input has moved on, mark the task stale.
4. Build the `ExecContext` explicitly and pass it to the service and gateway calls. Decrypt the provider key only for the call and keep it in memory. Never write it into the task payload.
5. If any check fails, stop without making the call and record a specific code:

   | Code | Meaning |
   |---|---|
   | `blocked_egress_not_configured` | Egress or the provider is not enabled or not configured, including a missing key. |
   | `blocked_egress_revoked` | The egress setting or grant was revoked after the task was queued. |
   | `blocked_data_class_not_permitted` | The grant does not cover a data class in the bundle. |
   | `blocked_budget` | No budget remains. |

   These codes, `blocked_budget` (§12) and the ledger `status: "uncertain"` with task reason `paid_call_outcome_unknown` (§7.2, §12) follow the delivery plan's codes (A26.1, A27.1, A30.1, A30.3). If the two diverge, the delivery plan wins.

**No fallbacks.** There is no server-key fallback: an owner without a configured key or provider gets `blocked_egress_not_configured`. The host `claude` CLI backend is not available in Docker by default.

### 11.3 Auth, bootstrap and secrets

- **No public signup.** Until bootstrap completes, every API route except liveness and readiness returns `503 bootstrap_required`.
- **Bootstrap (Illustrative CLI).** `docker compose run --rm web forge bootstrap-owner` takes the password from the TTY, creates the owner and records `bootstrap_state=complete` in a single transaction. It refuses to run a second time. This removes the existing first-signup race (Reported).
- **Master key location.**
  - The master key used to encrypt provider keys lives **outside the repository checkout and outside the data volume**. Examples are a file in a user-chosen directory under the user profile with restricted ACLs, mounted as a Compose secret, or an OS secret store.
  - The §4.2 sketch reads the key from `${FORGE_SECRET_FILE}`, which must be an absolute path outside the checkout. A path inside the checkout is hazardous even when git-ignored, because it is too easy to commit, sync or archive by accident. This document does not claim that any particular path is safe. The final location is open item O-14.
  - The key is never in `/data`, so a copy of the data volume alone cannot decrypt stored provider keys.
- **Files on the data volume.**
  - The `web` and `worker` containers run as the same non-root UID and share the volume, so the database and files are readable by both by design. Files are created with mode `0600` and directories with `0700`.
  - No other container mounts the volume. The renderer and crawler receive only what they need over the internal network.
  - Host access to the volume is limited by the Docker VM. Its effective protection on the user's machine is **UNKNOWN**.
- **Sessions.**
  - The database stores only `sha256(token)`.
  - Each session has an idle timeout plus an absolute TTL. The current 14 days is the maximum (O-10).
  - The cookie is `HttpOnly`, `SameSite=Strict` and `Path=/`, and `Secure` whenever TLS is used.
- **Login hardening.** Login is throttled per account and per IP. The dummy hash checked for unknown users uses the full PBKDF2 round count, which fixes the reported timing gap.
- **Isolation.** Every repository query is scoped to the owner, and the isolation tests are extended to cover every new table.

### 11.4 CSRF, Origin and DNS rebinding

- Every mutation requires an `X-Forge-CSRF` header equal to the session's token. The SPA keeps the token in memory.
- Every mutation requires an allowlisted `Origin`. The defaults are `http://127.0.0.1:8000` and `http://localhost:8000`, and the list is configurable.
- A `Host` allowlist, via Starlette `TrustedHostMiddleware`, blocks DNS rebinding.
- `GET` requests have no side effects. This fixes the existing research `GET` route, which can incur cost.
- CORS is disabled.
- LAN or tunnel access is a separate future mode. It requires TLS, rate limits and a security review.

### 11.5 Browser and server egress

- **Server side.** In the target design, the worker is the only server-side component allowed to make outbound calls. Each call goes through the egress gate (§9.3) and the send-time checks (§11.2), and everything is off by default.
- **Browser side.** This is a separate path, and today it is not clean. The current frontend (Observed) loads Google Fonts from `index.html`, so opening the UI sends a request from the user's browser to a third party.
  - The target removes every third-party asset from the UI: fonts, scripts and analytics are bundled.
  - The served HTML gets a CSP of `default-src 'self'` with no external origins.
  - A browser test asserts that loading the UI makes zero requests to non-local origins.
- **Verification, not assumption.** Neither egress control is assumed to work because the configuration says so. Phase 0 must show by test (§14) that the renderer has no route out, that `web` makes no outbound connections in normal flows, and that the browser loads no third-party resources.

### 11.6 Uploads (LI, CE; A21)

- **Accepted files.** At first: `.md`, `.txt`, and explicitly selected source files from an extension allowlist. DOCX and PDF come later.
- **Size limits (Proposed).** These follow the delivery plan's limits: 10 MiB per file, 100 files per intake and 50 MiB in total. The delivery plan is authoritative if they diverge, and all three values are pending phase-0 measurement.
- **Content checks.** UTF-8 decoding is required. A binary check looks for NUL bytes and binary magic numbers. Filenames are normalised, and any client-supplied path is display-only.
- **Archives (later).** Reject absolute paths, `..` segments, symlinks and hardlinks. Enforce entry-count, compression-ratio and size limits. Exclude `.git`, `node_modules`, build output and dotfile secrets by default.
- **Code is text.** Uploaded code is never executed, imported, built or installed. It is parsed as text, with optional static symbol indexing.

### 11.7 Renderer and crawler isolation

**Renderer.**

- Runs only on the internal network.
- Read-only root filesystem, `tmpfs`, `no-new-privileges`, a non-root user and resource limits.
- No Docker socket, no host mounts and no data volume. It receives HTML and returns bytes.
- A fresh browser context for each job, and a hard timeout.

**Crawler.**

- A separate container with no data volume.
- Its outbound traffic goes only through the egress rules.
- S13 has a kill switch for it.
- It never sees user records. It gets a URL and returns content, which the worker stores as an untrusted `source_artifact`.

**Isolation must be shown by tests (§14), not assumed.**

### 11.8 Prompt-injection posture

- **Delimited data.** JD, page, transcript and code content is passed to the model as delimited data. `posting_guard` stays as a flagging layer.
- **No tools for the model.**
- **Validation.** Output must first validate against a Pydantic schema. Deterministic validators then check that every ID exists, that every record belongs to the owner, and that every quote passes the quote check.
- **Proposals only.** Outputs become proposals. Nothing a model emits can change a permission, an approval or a setting.

---

## 12. Models, budgets and cost

- **Model grants (`model_grants`).** Each grant records a `provider`, a `model_allowlist`, the `data_classes[]` it may receive, its `purposes[]`, an `enabled` flag, and `created_at` / `revoked_at`. Grants are off by default. A separate egress setting must be enabled for the provider host.
- **Budgets (`budgets`).** Caps are set per owner and per period: requests per day and input/output tokens per day. Each task also has its own caps; for example, a lesson-reconstruction task might allow at most 8 calls and 60k input tokens. All of these figures are Proposed and must be benchmarked in phase 0.
- **Reservation.** Before every call the gateway reserves `estimated_input_tokens + max_output_tokens` in `budget_ledger`.
  - If the reservation does not fit, the call is refused with `blocked_budget`, and the task becomes `partial` or `awaiting_input`.
  - After the call, the reservation is reconciled against the usage the provider reports.
  - If the provider reports no usage, the reservation stands as the spend and the ledger entry gets `status: "uncertain"`.
- **Currency cost.** Cost is shown only when the user has entered a dated price table for that model. Without one, every cost field is `{"value": null, "status": "unknown_no_price_configured"}`. The product never invents a price or quotes one from memory.
- **Caching.**
  - The cache key is `sha256(bundle_sha256, model, prompt_version, schema_version, rubric_version)`, scoped to one owner.
  - A disclosure-change or revocation event purges every entry that contains an affected item ID.
- **Ordering.** Deterministic filters and FTS retrieval run before any paid call. In OD, the model sees only a bounded shortlist after hard filters, for example the top 25.
- **Local models.** A local model is an optional future grant with `provider=local`. Whether it is feasible, and how good its output would be, is **UNKNOWN**.
- **Call log (`model_calls`).** The table stores `id`, `task_id`, `provider`, `model`, `prompt_version`, `bundle_sha256`, `data_classes`, `tokens_in` / `tokens_out`, `latency_ms`, `outcome` and `schema_valid`. It stores no prompt or response text unless debug capture is enabled.

---

## 13. Migration from legacy data and restore

### 13.1 Legacy inventory (Observed locations)

| Legacy item | Location | Notes |
|---|---|---|
| Users and sessions | `data/forge.db` tables `users` and `sessions` | Tokens are stored raw. All sessions are invalidated on migration. |
| Profiles | `forge.db` table `profiles` (`user_id`, JSON) | Older builds self-heal a missing column to `user_id=1`, so ownership needs confirmation. |
| Jobs and units | `forge.db` table `jobs` (raw JD, requirements, answers, fit, units JSON) | `user_id` defaults to 1 on older builds. |
| Settings and keys | `forge.db` table `user_settings`, plus `data/fernet.key` | API keys are stored encrypted. |
| Company research | `forge.db` table `company_research` | Shared across users and generated by a model. |
| Work graph | `data/work_graph_{user_id}.json`, possibly also `data/work_graph.json` | NetworkX node-link JSON. The second name is the variant mentioned in the docstring. |
| Reviews | `data/reviews/{user_id}/{id}.json` | Choices were saved without their AI alternatives (Reported F1). File provenance is unknown. |
| Exports | `data/resume-{user}-{job}.docx` | Preserved as historical artifacts. |

### 13.2 Procedure (Proposed; `forge migrate` and `forge restore` are Illustrative CLIs)

1. **Stop and back up.**
   - Stop the stack with `docker compose stop`.
   - Run `forge migrate inventory`. It writes a manifest of files, sizes, SHA-256 hashes, per-table row counts and SQLite `user_version`. It never prints secrets.
   - Copy the database consistently with the SQLite online backup API, and copy the other data files into a backup directory outside the checkout.
   - Export `fernet.key` **separately**, wrapped with a user passphrase, to a different location from the data backup. This follows the separate key custody in §13.4 and PRD OP-03 (O-14). The data backup never contains an unwrapped key.
2. **Migrate side by side.** Build a new v2 database and read the old copy read-only. The old database and files are never modified, so rollback is a re-point to the old copy.
3. **Map ownership explicitly.**
   - A mapping table, confirmed by the operator, maps each legacy `user_id` to a `usr_…` ID.
   - Some rows are ambiguous: rows whose `user_id=1` came from self-heal, and an unsuffixed `work_graph.json`. These go to `unassigned` quarantine until the user assigns them (A22: no ownership swap).
4. **Convert each record type.**
   - **Profiles** become a hashed `source_artifact` plus staged CE claims. The claims are set to `legacy_unreviewed`, `local_only` and `private`.
   - **The work graph** converts as follows:
     - `work` nodes become `works`, and legacy `rel` is kept as a *proposed* contribution verb.
     - `fact` nodes become `legacy_unreviewed` claims.
     - `private=true` becomes `local_only` plus `prohibited` until the user reviews it.
     - Source text becomes a `legacy_note` artifact.
   - **Jobs** become two records:
     - A fetched snapshot with origin `legacy_paste` and a hashed `raw_jd`.
     - A requirement set in state `legacy_unconfirmed`.

     Units become a draft revision.
   - **Reviews** become draft revisions. Lines that match unambiguously get stable block IDs.
     - An `ai-N` choice whose alternative was never stored becomes `needs_resolution`, with no invented text.
     - An unsaved custom value is handled the same way.
   - **Settings** are decrypted with the old key and re-encrypted under the new key, in memory only and without logging.
   - **Company research** is imported only as a per-owner `model_generated_unverified` note, and never as evidence.
5. **Verify.**
   - Per-owner row counts and content hashes match, and samples are spot-checked.
   - Every migrated claim is `legacy_unreviewed`; the number of `user_approved` claims is exactly zero.
   - Projections are rebuilt.
   - A report lists every item that needs review in S02 or S05.
6. **Switch.** Start v2 with `FORGE_REQUIRE_WEB_DIST=true`. The legacy UI is no longer served.

### 13.3 Rollback

- **Before any v2 approval.** Stop v2 and start the old image against the untouched backup.
- **After v2 approvals exist.** Rolling back loses those approvals. The migration report says this explicitly, and v2 data stays exportable as portable JSON.

### 13.4 Backup and restore, including keys (OP, A02)

**Backup.**

- Created on request, or on a schedule while the system is running (daily, Proposed).
- Output is a single archive containing:
  - a SQLite online-backup copy;
  - the referenced files;
  - a manifest with hashes and the schema version.
- **The master key is exported separately**, wrapped with a passphrase the user chooses. The key and the data archive are stored apart by default.
- A data backup without its key restores all records but cannot decrypt stored provider keys. Restore reports this, and the user re-enters the keys.

**Restore.**

- CLI only, and only into a fresh, empty volume.
- `forge restore` performs these steps in order:
  1. verifies the manifest hashes;
  2. unwraps the key if supplied;
  3. restores the database and files;
  4. runs migrations forward;
  5. rebuilds projections;
  6. invalidates all sessions.
- There is no HTTP restore route.

**Release test.** A restore onto a fresh instance must pass on the baseline fixture. The 30-minute target is Proposed and has not been measured.

---

## 14. Environment, verification and test status

### 14.1 Environment: UNKNOWN unless verified

| Item | Status |
|---|---|
| Docker Desktop installed and running, WSL2 backend, versions | **UNKNOWN**. Not checked. |
| Host CPU, RAM, disk and GPU | **UNKNOWN**. The PRD baseline is an assumption. |
| SQLite version, FTS5 and `RETURNING` support in the `python:3.12-slim` image | **UNKNOWN** |
| WAL on a named volume shared by two containers | **UNKNOWN**. Needs a phase-0 fixture. |
| Behaviour of an `internal` network with port publishing; whether the renderer and web have any route out | **UNKNOWN**. Must be tested. |
| Chromium image, font licences, PDF byte determinism | **UNKNOWN** |
| ATS reachability, rate limits and terms | **UNKNOWN**. The research read documentation only. |
| Whether provider usage fields come back in the SDK version in use | **UNKNOWN** |
| Feasibility of a local model | **UNKNOWN** |

### 14.2 Existing tests

The repository has 26 test files containing 187 test functions, counted from the AST (Reported). Whether they pass is **UNKNOWN**: the earlier review's pytest run did not complete. No frontend build, lint, browser test, Docker build or live-model test has been performed, and this document ran none of them.

### 14.3 Proposed verification plan

| Layer | Tests | Maps to |
|---|---|---|
| Unit | Disclosure inheritance. Claim-check rules: unit, period, denominator, annual versus cumulative, ownership verbs, cross-work mixing. Canonical hashing. Dedupe key. Event schema validation. | A07, A08, A15 |
| Repository and API | `If-Match` returns 412 or 428. Idempotency replay and mismatch. CSRF, Origin and Host rejection. Owner isolation on every new table. Approval with a worker actor is refused. | A05, A06, A18 |
| Task and outbox | Lease expiry. Duplicate enqueue. A crash between commit and dispatch still applies the event once per consumer. Replay. Stale input. Cancel before a paid call. Budget exhaustion. A ledger entry with `status: "uncertain"` (task reason `paid_call_outcome_unknown`) gets no blind retry. | A19, A20 |
| Egress (server) | SSRF matrix: private, loopback, link-local, metadata and IPv6 addresses; redirect to a private address; DNS rebinding; oversize; slow responses; scheme and port. Egress-disabled refusal. Grant revoked between enqueue and send. | A03, A18 |
| Network isolation | From inside each container, attempt outbound connections. Expected: the renderer fails; web makes none in normal flows; the worker reaches only enabled destinations through the gate. Recorded on the user's actual Docker setup. | A01, A18 |
| Browser egress | Load every screen and assert zero requests to non-local origins, which requires removing Google Fonts. | A18 |
| Upload | Oversize files, NUL and binary content, traversal, symlinks and hardlinks, secret patterns. Assert no code execution. | A21 |
| Renderer and release | Golden two-page A4. Overflow. Minimum font. Text parity. Embedded fonts. Metadata leak. Blocked network request. Timeout. Candidate cannot be downloaded or attached. The release has the same `pdf_sha256` as the candidate. Approval is refused in each of these cases: the candidate is stale (the draft changed after the render), the candidate is invalid (validation failed or is pending), the candidate's `content_sha256` does not match the current revision, the candidate belongs to another revision or owner, or the candidate was already released (no hash reuse across revisions). | A08, A09, A10 |
| Bridge | Learning cannot create or modify employment, metric or production claims. Hinted or repeated attempts are not independent. Amplification loops are detected. | A15, A16, A24 |
| Learning | Ambiguous references abstain. A failed quote check downgrades the claim. Version mismatch lowers confidence. | A13, A14 |
| OD | Adapter contract tests on recorded fixtures, with no live calls in CI. Dedupe and unmerge. An outage does not close jobs. | A11, A12 |
| Migration and restore | Legacy DB variants. Both work-graph filenames. Missing AI alternatives. Ownership quarantine. Restore with and without the key. Rollback. | A02, A22 |
| Architecture | Import-linter: `api.*` cannot import the model gateway or HTTP clients. Only the owning service writes each table. | §6.1 |
| Docker | Clean build includes `web_dist`. Only `127.0.0.1:8000` is published. Non-root user. Read-only rootfs. Readiness check. Secret not inside the checkout or the volume. | A01 |
| Performance | p95 latencies at fixture scale against the PRD's proposed gates, with hardware recorded. | A23 |
| Model evaluations | Kept separate from unit tests. Held-out consented fixtures, labelled per criterion. | PRD v0.2 §17.2 |

Each run reports which layers ran, passed, failed or were skipped, with the reason for every skip. A count of test functions is not a pass.

---

## 15. Key open design items

| ID | Item | Why it matters | Proposed resolution |
|---|---|---|---|
| O-01 | SQLite WAL shared by two containers on Docker Desktop | Correctness of locking | Phase-0 concurrent-writer fixture. Fallback: two processes in one container. |
| O-02 | `synchronous` set to `NORMAL` or `FULL` | Durability of the last commits after power loss | Measure. Use FULL at least for approvals. |
| O-03 | Migration tooling | Reliability of upgrade and rollback | Choose in phase 0, with rollback fixtures. |
| O-04 | SQLite version, FTS5 and `RETURNING` in the image | Lease SQL and search | Inspect and pin the base image digest. |
| O-05 | Renderer implementation: Playwright-driven Chromium or a reviewed Chromium-to-PDF service | Isolation, maintenance and licences | Spike both against the §10.4 checks. |
| O-06 | PDF text-extraction library and font licences | Parity validation and redistribution | Licence review. Use a conservative open font. |
| O-07 | Server egress enforcement beyond application code (egress proxy or firewall) | Docker bridge networks do not restrict destinations. Code-only checks are a documented residual risk. | Decide after the phase-0 isolation tests. |
| O-08 | Whether `web` can be denied egress entirely | The `frontdoor` network gives it a route out | Test. Otherwise rely on the import-linter plus an optional proxy, and record the residual risk. |
| O-09 | ATS and crawler rate limits and terms | Legitimacy and reliability | Review terms per source. Record the result in `terms_status`. |
| O-10 | Session TTL and idle timeout | Security versus convenience | Owner setting with a conservative default. |
| O-11 | Bridge "working knowledge" wording policy | Risk of overstatement | Default to learning notes only. Anything more needs a user-approved policy. |
| O-12 | Mastery thresholds and how uncertainty is displayed | Honest assessment | Transparent rules first. Calibrate later; no BKT initially. |
| O-13 | Budget defaults and the source of the price table | Cost must not be invented | Prices entered by the user. Otherwise cost shows as unknown. |
| O-14 | Master-key location outside the checkout and volume; wrapping of the backup key; recovery when the passphrase is lost | Key loss or exposure | Design review. Choose an OS secret store or an ACL-restricted file. |
| O-15 | Ambiguous legacy ownership and unknown review provenance | Wrong-user assignment | Mapping confirmed by the operator, plus quarantine. |
| O-16 | FDE coding-readiness dimension (PRD open item) | Changes the PQ rubric | User decision. |
| O-17 | Permissions for corporate devices, external processing and publishing (PRD open item) | Defines which data classes may ever leave the machine | Confirmation before enabling any grant. |
| O-18 | Provider idempotency for retried model calls | Blind retries could double-charge | Assume no idempotency unless the provider documents it. A ledger entry with `status: "uncertain"` requires a user decision. |

---

## 16. References

- **Local source snapshot (read-only).** `repo-reviews/ResumeReview-2026-11-30/source/`, from upstream [aru911-gethu/ResumeReview @ 7786959](https://github.com/aru911-gethu/ResumeReview/tree/77869592dd01686e966a888621b35ca8ae57fe0c).
  - Python files read: `main.py`, `llm.py`, `config.py`, `workgraph.py`, `reviews.py`, `ingest.py`, `research.py`, `profile.py`, `jobs.py`. `auth.py` and `usersettings.py` were read in part.
  - Build and frontend files read: `Dockerfile`, `compose.yaml`, `pyproject.toml`, `frontend/vite.config.ts`, `frontend/src/lib/api.ts`, `.gitignore`, `.dockerignore`.
  - Search only: a grep located the Google Fonts references in `frontend/index.html` and `web/index.html`.
- **Prior reviews.** `repo-reviews/ResumeReview-2026-11-30/REVIEW.md`, `security-review.md`.
- **Research notes.** [research/job-discovery.md](research/job-discovery.md), [research/learning-and-assessment.md](research/learning-and-assessment.md).
- **Public documentation cited in those notes.**
  - Job sources and crawlers: [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html), [Lever Postings API](https://github.com/lever/postings-api/blob/master/README.md), [Ashby Job Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api), [Crawl4AI](https://github.com/unclecode/crawl4ai), [Firecrawl](https://github.com/firecrawl/firecrawl), [JobSpy](https://github.com/speedyapply/JobSpy).
  - Learning and assessment: [Open Notebook](https://github.com/lfnovo/open-notebook), [CAHLR/OATutor](https://github.com/CAHLR/OATutor), [OpenTutor](https://github.com/zijinz456/OpenTutor).
  - Tooling and resume: [Langfuse](https://github.com/langfuse/langfuse), [Reactive Resume](https://github.com/AmruthPillai/Reactive-Resume).
- **Master requirements.** [PRD.md](PRD.md), owned by the lead and not modified here.

No third-party project was installed, run or benchmarked for this design. Licence notes are not legal advice.
