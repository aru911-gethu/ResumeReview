# forge_resume

> Tailor a resume to a job description, honestly.

> **Status: multi-user (v0.2).** The single-user engine (JD ingest + posting-guard, honest fit scoring,
> fact-guard, tailoring, chat refine, skills graph, web UI, finalize to .docx, work-graph, and the extras)
> plus a full auth layer: per-user login, private profiles/jobs/work-graphs, bring-your-own-key (encrypted
> at rest), and an admin-only Claude-subscription backend via the local `claude` CLI. 177 tests. Deploy on
> your laptop behind a Cloudflare Tunnel (see DEPLOY.md). See PLAN.md.

## What it does (the goal)

Paste a job description → see your true fit line by line → a skills graph shows what you're best at and
the gaps → tailor the resume unit by unit, never inventing facts → refine it by chat → finalize to a
PDF in your exact format. Built on the proofcv Python spine, with the best ideas from Dossier and
ai-job-search. Runs as a Docker app you can point your own domain at.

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
If `web_dist/index.html` is absent when the server starts, it serves the legacy UI from
`src/forge_resume/web/` instead. The Dockerfile does not run the frontend build.

### Docker

```bash
docker compose up --build    # http://127.0.0.1:8000/
```

## Commands

| Command | What it does |
|---|---|
| `forge serve [--host --port --reload]` | Run the web app |
| (more arrive as stages land: ingest a JD, score, tailor…) | see PLAN.md |

## Configuration

All settings come from `.env` (copy `.env.example`). Env vars use the `FORGE_` prefix:

| Var | Default | Meaning |
|---|---|---|
| `FORGE_HOST` | `127.0.0.1` | bind address |
| `FORGE_PORT` | `8000` | port |
| `FORGE_CONTACT_EMAIL` | `aru91190@gmail.com` | contact email on the resume |
| `ANTHROPIC_API_KEY` | — | the model (from Stage 2) |

## Layout

```
src/forge_resume/   main.py (app), cli.py (forge), config.py (settings)
tests/              offline pytest
Dockerfile, compose.yaml
README.md  PLAN.md  AGENTS.md
```

## Deploy

See [DEPLOY.md](DEPLOY.md): run locally, in Docker, or on your domain via a Cloudflare Tunnel
(laptop) or a VPS + Caddy (always-on).

## Roadmap

See [PLAN.md](PLAN.md). License: TBD (personal use for now).
