# forge_resume

> Tailor a resume to a job description, honestly.

> **Status: Stage 0 (skeleton).** A FastAPI app with a `/health` route, Docker-ready. The real
> features (JD fit, skills graph, tailoring, refine, finalize) are built stage by stage — see PLAN.md.

## What it does (the goal)

Paste a job description → see your true fit line by line → a skills graph shows what you're best at and
the gaps → tailor the resume unit by unit, never inventing facts → refine it by chat → finalize to a
PDF in your exact format. Built on the proofcv Python spine, with the best ideas from Dossier and
ai-job-search. Runs as a Docker app you can point your own domain at.

## Requirements

Python 3.12 and [uv](https://docs.astral.sh/uv/). Docker (optional, for the container/deploy).

## Quick start

```bash
uv sync                      # create the venv, install deps
uv run forge serve --reload  # web app at http://127.0.0.1:8000/health
uv run pytest                # run the tests
```

Or in Docker:

```bash
docker compose up --build    # http://127.0.0.1:8000/health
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

## Roadmap

See [PLAN.md](PLAN.md). License: TBD (personal use for now).
