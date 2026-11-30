"""The one place that talks to the Anthropic API (everything else mocks this).

A thin wrapper: give it a system prompt, a user message and a pydantic model, and get back a
validated model instance. The anthropic SDK is imported lazily, so importing this module
never touches the network.

Per-request routing: a ContextVar set via set_context() selects the backend ('api' uses the
Anthropic SDK with the context key or the settings key; 'subscription' shells out to the local
`claude` CLI).
"""

from __future__ import annotations

import contextvars
import json
import re
import shutil
import subprocess
from typing import TypeVar

from pydantic import BaseModel

from forge_resume.config import settings

T = TypeVar("T", bound=BaseModel)

MAX_TOKENS = 4096

# Matches a whole reply wrapped in a ```json (or bare ```) fence, on one line or many.
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)

# (backend, api_key, model) for the current request, or None to use the settings defaults.
_ctx: contextvars.ContextVar[tuple[str, str | None, str | None] | None] = contextvars.ContextVar(
    "forge_llm_ctx", default=None
)


def set_context(backend: str, api_key: str | None, model: str | None = None) -> None:
    _ctx.set((backend, api_key, model))


def clear_context() -> None:
    _ctx.set(None)


def _effective_api_key() -> str:
    ctx = _ctx.get()
    if ctx and ctx[1]:
        return ctx[1]
    return settings.anthropic_api_key or ""


def _effective_model() -> str:
    ctx = _ctx.get()
    if ctx and ctx[2]:
        return ctx[2]
    return settings.llm_model


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=_effective_api_key())


def _egress_permitted() -> bool:
    # No configuration-only bypass: require separate data permissions/budget design.
    return False


def call_json(system: str, user: str, schema_model: type[T]) -> T:
    if not _egress_permitted():
        raise RuntimeError("blocked_egress_not_configured")
    full_system = (
        system
        + "\n\nReply with only JSON (no prose, no code fences) matching this JSON schema:\n"
        + json.dumps(schema_model.model_json_schema())
    )

    ctx = _ctx.get()
    if ctx and ctx[0] == "subscription":
        full_prompt = full_system + "\n\n" + user
        proc = subprocess.run(
            [shutil.which("claude") or "claude", "-p", full_prompt, "--model", _effective_model()],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError("claude CLI call failed")
        text = proc.stdout
    else:
        if not _effective_api_key():
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        resp = _client().messages.create(
            model=_effective_model(),
            max_tokens=MAX_TOKENS,
            system=full_system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(block.text for block in resp.content if hasattr(block, "text"))

    text = text.strip()
    match = _FENCE.match(text)
    if match:
        text = match.group(1)
    return schema_model.model_validate_json(text)
