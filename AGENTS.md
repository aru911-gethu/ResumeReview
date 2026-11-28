# AGENTS.md — read first

Context for any AI or person picking up forge_resume. Update the module index and PLAN checkboxes with
every structural or status change.

## What this is

A resume-tailoring tool built stage by stage as a learning project, on the proofcv Python spine. See
PLAN.md for the roadmap and carrycontext (`brief -p forge_resume`) for the decision ledger.

## Commands

```bash
uv sync                      # install
uv run forge serve --reload  # web app on :8000
uv run pytest                # tests (offline)
docker compose up --build    # container
```

## How we build

- **carrycontext** holds decisions: `cd ../carrycontext && uv run python -m carrycontext.cli brief -p forge_resume`.
  Record new decisions with `apply -p forge_resume "[add:decision] … | why: … | topic: …"`. Never
  re-suggest anything under Rejected.
- **rolecall** builds each feature stage (architect plans → approve → builder → checker runs tests).

## Conventions

- Config only via `config.py` (env, `FORGE_` prefix). No absolute paths; derive from `ROOT_DIR`.
- Deterministic logic (fact-guard, score totals, format checks) is code; judgment/writing is Claude.
- Tests are offline (mock the model/network). No secrets in git; `.env` is ignored.
- Never invent resume facts. Keep Arun's exact format; title "Program Manager"; email aru91190@gmail.com.

## Module index

| Path | Purpose | Key names |
|---|---|---|
| src/forge_resume/main.py | FastAPI app | `app`, `health()` |
| src/forge_resume/cli.py | `forge` command | `main()` |
| src/forge_resume/config.py | settings from env; includes `anthropic_api_key` (reads ANTHROPIC_API_KEY) and `llm_model` | `Settings`, `settings`, `ROOT_DIR` |
| src/forge_resume/profile.py | profile models + SQLite store at data_dir/forge.db | `Profile`, `Basics`, `Experience`, `Project`, `init_db()`, `save_profile()`, `load_profile()` |
| src/forge_resume/llm.py | thin Anthropic wrapper returning parsed pydantic models | `call_json()`, `_client()` |
| src/forge_resume/ingest.py | JD posting-guard + requirement extraction | `Requirement`, `posting_guard()`, `extract_requirements()` |
| tests/test_health.py | Stage 0 smoke test | `test_health_ok` |
| tests/test_profile.py | Stage 1 profile round-trip | `test_save_then_load_round_trips`, `test_load_returns_none_on_empty_db`, `test_save_twice_overwrites` |
| tests/test_llm.py | Stage 2 LLM wrapper (offline) | `test_call_json_parses_fenced_json`, `test_call_json_requires_api_key` |
| tests/test_ingest.py | Stage 2 JD ingest (offline) | `test_posting_guard_strips_comment_and_injection`, `test_posting_guard_clean_text_unchanged`, `test_extract_requirements_uses_cleaned_text` |

## Not built yet

FR-01 (profile) and FR-02 (ingest) are done. FR-03..FR-11 remain (scoring, guard, tailor, refine, graph, UI,
finalize, extras, deploy).

## Gotchas

- Windows Application Control may block installed `.exe` launchers (`carry`, `rolecall`): run via
  `uv run python -m <pkg>` / `python -m rolecall` instead.
- A folder rename makes `.venv` stale — run `uv sync --reinstall`.
