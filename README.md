# forge_resume

> Tailor a resume to a job description, honestly.

> **Status: multi-user (v0.2).** The single-user engine (JD ingest + posting-guard, honest fit scoring,
> fact-guard, tailoring, chat refine, skills graph, web UI, finalize to .docx, work-graph, and the extras)
> plus a full auth layer: per-user login, private profiles/jobs/work-graphs, bring-your-own-key (encrypted
> at rest), and an admin-only Claude-subscription backend via the local `claude` CLI. That is the legacy v0.2 scope; the integrated career/learning workspace is a local, unfinished build. External-model processing is disabled. A synthetic resume passed the native PDF workflow; the React production build and browser walkthrough are unverified. See [the local checkpoint](BUILD-CHECKPOINT-2026-11-30.md).

## What it does (the goal)

The legacy engine accepts a pasted JD, builds fit and skills views, and exports DOCX. The in-progress workspace adds manual, reviewed career evidence, opportunities, source-grounded learning and practice, plus a guarded PDF candidate/release flow. PDF rendering uses local Chromium, and approval releases the existing validated candidate without re-rendering.

## Requirements

Python 3.12 and [uv](https://docs.astral.sh/uv/). Node.js and npm are also required to build the React UI.
Docker is optional for the container/deploy.

## Quick start

```bash
uv sync                      # create the venv, install deps
uv run forge serve --reload  # web app at http://127.0.0.1:8000/
uv run pytest                # run the tests
```

### Build the React UI locally

From the repository root, install the frontend dependencies and build the UI:

```bash
cd frontend
npm ci
npm run build
cd ..
uv run forge serve --reload
```

Open http://127.0.0.1:8000/ for the app (`/health` is the health check).
The build writes to `src/forge_resume/web_dist/`, which is generated and gitignored.
Rebuild after frontend changes and restart the Python server to load the updated assets.
If `web_dist/index.html` is absent when the server starts, local developer mode serves the legacy UI from `src/forge_resume/web/`. For testing the React workspace, set `FORGE_REQUIRE_WORKSPACE_UI=true` before launch to make a missing bundle fail at startup.

### Render PDFs locally (no Docker)

Use an existing Python environment with Playwright and a compatible installed Chromium or Chrome. Use trusted, licensed `DejaVuSans.ttf` and `DejaVuSans-Bold.ttf` from the same font directory. From the repository root:

```bash
python renderer/server.py --local --port 18081 --font-dir "$FORGE_FONT_DIR"
```

Set `FORGE_FONT_DIR` to the font directory. To use an existing Chrome rather than the Playwright-managed Chromium, also pass `--chromium-exe` with the executable path. The renderer binds only to `127.0.0.1` and keeps the Chromium sandbox enabled. In the web app's terminal set `FORGE_RENDERER_URL=http://127.0.0.1:18081`, then start `forge serve`. Without a working renderer, new candidates stay blocked.

Open **Resume Studio → Preview and release**, render the current revision, inspect the candidate and then approve it. If the inline viewer is blank, save the explicitly unapproved copy and open it in your local PDF reader. The approved download contains the same bytes. To verify with fictional data only:

```bash
FORGE_TEST_NATIVE_RENDERER_URL=http://127.0.0.1:18081 uv run --no-sync pytest tests/test_workspace_native_pdf.py
```

### Docker

```bash
docker compose up --build    # http://127.0.0.1:8000/
```

## Commands

| Command | What it does |
|---|---|
| `forge serve [--host --port --reload]` | Run the web app |
| `forge discover-run --owner N [--date YYYY-MM-DD]` | Queue today's check of your registered job sources (once per day; a repeat returns the same task) |
| `python -m forge_resume.workspace_worker run` | Run the background worker that executes queued tasks, including the daily source check |
| (more arrive as stages land: ingest a JD, score, tailor…) | see PLAN.md |

## Configuration

All settings come from `.env` (copy `.env.example`). Env vars use the `FORGE_` prefix:

| Var | Default | Meaning |
|---|---|---|
| `FORGE_HOST` | `127.0.0.1` | bind address |
| `FORGE_PORT` | `8000` | port |
| `FORGE_CONTACT_EMAIL` | `aru91190@gmail.com` | contact email on the resume |
| `ANTHROPIC_API_KEY` | — | the model (from Stage 2) |
| `FORGE_DISCOVERY_MIN_CHECK_INTERVAL_HOURS` | `6` | a source is fetched again by a check only after this many hours |
| `FORGE_REQUIRE_CONFIRMED_FACTS_FOR_RELEASE` | `false` | block release while a cited fact is unconfirmed (owner decision O1) |
| `FORGE_ALLOW_UNCONFIRMED_FACTS_IN_FIT` | `false` | let unconfirmed facts support a fit match, labelled as unconfirmed (owner decision O2) |

**Daily job inbox check (you create the schedule).** Nothing is scheduled for you. To check your sources
every morning, create one scheduler entry yourself, for example Windows Task Scheduler running
`uv run --directory <path-to-forge_resume> forge discover-run --owner 1` once a day, and keep the worker
running (`uv run python -m forge_resume.workspace_worker run`). The check fetches only sources you enabled and
whose terms you acknowledged; it never applies to anything.

## Layout

```
src/forge_resume/   main.py (app), cli.py (forge), config.py (settings)
tests/              offline pytest
Dockerfile, compose.yaml
README.md  PLAN.md  AGENTS.md
```

## Deploy

Docker deployment is outside this local checkpoint. [DEPLOY.md](DEPLOY.md) describes the older legacy service; it does not establish a supported deployment for the integrated workspace.

## Roadmap

See [PLAN.md](PLAN.md). License: TBD (personal use for now).
