"""The one place that talks to the Anthropic API (everything else mocks this).

A thin wrapper: give it a system prompt, a user message and a pydantic model, and get back a
validated model instance. The anthropic SDK is imported lazily, so importing this module
never touches the network.
"""

from __future__ import annotations

import json
import re
from typing import TypeVar

from pydantic import BaseModel

from forge_resume.config import settings

T = TypeVar("T", bound=BaseModel)

MAX_TOKENS = 4096

# Matches a whole reply wrapped in a ```json (or bare ```) fence, on one line or many.
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=settings.anthropic_api_key)


def call_json(system: str, user: str, schema_model: type[T]) -> T:
    if not settings.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set")

    full_system = (
        system
        + "\n\nReply with only JSON (no prose, no code fences) matching this JSON schema:\n"
        + json.dumps(schema_model.model_json_schema())
    )
    resp = _client().messages.create(
        model=settings.llm_model,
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
