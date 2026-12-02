"""All configuration in one place, read from the environment (never hard-coded paths).

Every other module imports `settings` from here. Paths derive from ROOT_DIR so the app
works the same on your laptop and inside Docker (where ROOT_DIR resolves to /app).
"""

from __future__ import annotations

from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# The project root: two parents up from this file (src/forge_resume/config.py -> project).
ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FORGE_", env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8000
    contact_email: str = "aru91190@gmail.com"

    # Session cookie: set FORGE_COOKIE_SECURE=true once the app is served over HTTPS
    # (e.g. behind the Cloudflare Tunnel) so the cookie is never sent over plain HTTP.
    cookie_secure: bool = False

    # A browser mutation must originate from the same explicitly allowed host.
    allowed_origins: str = "http://127.0.0.1:8000,http://localhost:8000"
    renderer_url: str = ""
    # UC-07: Adzuna job-search API keys (free registration). Set FORGE_ADZUNA_APP_ID / FORGE_ADZUNA_APP_KEY.
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    # Optional scraper services (owner's own accounts): Firecrawl reads pasted job links that need a browser;
    # Apify runs Naukri/LinkedIn job-search actors. Set FORGE_FIRECRAWL_KEY / FORGE_APIFY_TOKEN in .env.
    firecrawl_key: str = ""
    apify_token: str = ""
    # UC-11 S2.1 (owner decision O5): a source is fetched again by "check" only after this many hours.
    discovery_min_check_interval_hours: float = 6.0
    # Production must never silently fall back to the legacy browser UI.
    require_workspace_ui: bool = False
    # UC-09 S1.1, proposed decision D-13 (owner decision O1): block release while a cited fact is unconfirmed.
    require_confirmed_facts_for_release: bool = False
    # UC-09 S1.3 (owner decision O2): let unconfirmed facts support a fit match, labelled as unconfirmed.
    allow_unconfirmed_facts_in_fit: bool = False

    # The key is read from the env/.env, never hard-coded.
    anthropic_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("ANTHROPIC_API_KEY", "FORGE_ANTHROPIC_API_KEY"),
    )
    llm_model: str = "claude-sonnet-5-5"

    # A stored key never grants external-processing permission. The inherited
    # gateway stays closed until per-data-class consent and budgets are built.

    # Runtime data lives outside the code and is git-ignored (Stage 1 puts the DB here).
    data_dir: Path = ROOT_DIR / "data"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
