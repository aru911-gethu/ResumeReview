"""The FastAPI app. Stage 0 serves only /health; later stages add the real routes.

Run it with `forge` (the CLI) or `uvicorn forge_resume.main:app --reload`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()  # make sure data/ exists before we serve
    yield


app = FastAPI(title="forge_resume", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    """A liveness check. The Docker HEALTHCHECK and the tests hit this."""
    return {"status": "ok", "app": "forge_resume"}
