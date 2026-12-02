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
import inspect
import json
import math
import re
import shutil
import subprocess
from typing import TypeVar

from pydantic import BaseModel

from forge_resume.config import settings

T = TypeVar("T", bound=BaseModel)

MAX_TOKENS = 4096   # UC-10 R1: only the fallback reply size; a route can set another per usage

# Matches a whole reply wrapped in a ```json (or bare ```) fence, on one line or many.
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)

# (backend, api_key, model, owner) for the current request, or None to use the settings defaults.
_ctx: contextvars.ContextVar[tuple[str, str | None, str | None, int | None] | None] = contextvars.ContextVar(
    "forge_llm_ctx", default=None
)


class EgressBlocked(RuntimeError):
    """A model call refused before anything left the machine (UC-05). str(error) is the code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ReplyTruncated(RuntimeError):
    """The model stopped at the reply limit (UC-10 R1). str(error) is the purpose."""


# The request's owner, kept apart from the backend tuple so set_owner() works alongside set_context().
_owner_var: contextvars.ContextVar[int | None] = contextvars.ContextVar("forge_llm_owner", default=None)


def set_context(backend: str, api_key: str | None, model: str | None = None, owner: int | None = None) -> None:
    _ctx.set((backend, api_key, model, owner))
    _owner_var.set(owner)


def set_owner(owner: int | None) -> None:
    """Bind the request's owner (UC-05 grants and budgets are per owner)."""
    _owner_var.set(owner)


def clear_context() -> None:
    _ctx.set(None)
    _owner_var.set(None)


def _owner() -> int | None:
    return _owner_var.get()


def _effective_api_key() -> str:
    ctx = _ctx.get()
    if ctx and ctx[1]:
        return ctx[1]
    if _owner() is not None:
        return ""  # an owner uses only their own key: no server-key fallback (TECHNICAL-DESIGN §11.2)
    return settings.anthropic_api_key or ""


def _effective_model() -> str:
    ctx = _ctx.get()
    if ctx and ctx[2]:
        return ctx[2]
    return settings.llm_model


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=_effective_api_key())


def _grant() -> dict | None:
    owner = _owner()
    if owner is None:
        return None
    from forge_resume import workspace_ai  # lazy: avoids an import cycle at module load

    return workspace_ai.get_grant(owner)


def _egress_permitted() -> bool:
    """The master switch: True only when the request's owner has an enabled grant (patchable in tests)."""
    grant = _grant()
    return bool(grant and grant["data"].get("enabled"))


def _route(purpose: str | None) -> dict:
    """The model and reply size for this call (UC-10 R1), resolved once and used for estimate, record and request."""
    owner = _owner()
    if owner is None or not purpose:
        return {"area": None, "model": _effective_model(), "max_tokens": MAX_TOKENS, "resolved_from": {}}
    from forge_resume import workspace_ai
    return workspace_ai.resolve_route(owner, purpose, fallback_model=_effective_model(),
                                      fallback_max_tokens=MAX_TOKENS)


def _reserve(purpose: str | None, system: str, user: str, route: dict | None = None) -> str | None:
    """Send-time checks for an owner context (UC-05 steps 3-5). Returns the model_call record id."""
    owner = _owner()
    if owner is None:
        return None  # only reachable when tests patch _egress_permitted; nothing to reserve against
    from forge_resume import workspace_ai, workspace_store as store

    grant = workspace_ai.get_grant(owner)["data"]
    required = workspace_ai.PURPOSES.get(purpose) if purpose else None
    if required is None or purpose not in grant.get("purposes", []) or not required <= set(grant.get("data_classes", [])):
        raise EgressBlocked("blocked_data_class_not_permitted")
    ctx = _ctx.get()
    backend = ctx[0] if ctx else "api"
    if (backend == "subscription" and shutil.which("claude") is None) or (backend != "subscription" and not _effective_api_key()):
        raise EgressBlocked("blocked_egress_not_configured")
    route = route or _route(purpose)
    estimate = math.ceil((len(system) + len(user)) / 4) + route["max_tokens"]
    # UC-09 S1.5: read usage, check the cap and reserve in one transaction (BEGIN IMMEDIATE makes a second
    # reservation wait). It ends before anything is sent; never widen it across the model call.
    with store.transaction():
        used = workspace_ai.usage_today(owner)
        if used["requests"] + 1 > grant["daily_request_cap"] or used["tokens"] + estimate > grant["daily_token_cap"]:
            raise EgressBlocked("blocked_budget")            # rolls back; nothing is written
        record = store.create(owner, workspace_ai.MODEL_CALL, {
            "purpose": purpose, "data_classes": sorted(required), "backend": backend, "model": route["model"],
            "area": route["area"], "max_tokens": route["max_tokens"], "status": "dispatched", "reserved_tokens": estimate, "tokens_in": None, "tokens_out": None,
            "usage_estimated": None, "day": workspace_ai.today(), "at": store.now()})
    return record["id"]


def _settle(call_id: str | None, status: str, usage=None) -> None:
    if call_id is None:
        return
    from forge_resume import workspace_ai, workspace_store as store

    tokens_in = getattr(usage, "input_tokens", None) if usage is not None else None
    tokens_out = getattr(usage, "output_tokens", None) if usage is not None else None
    known = isinstance(tokens_in, int) and isinstance(tokens_out, int)

    def transform(data: dict) -> dict:
        return {**data, "status": status, "tokens_in": tokens_in if known else None,
                "tokens_out": tokens_out if known else None, "usage_estimated": not known}

    owner = _owner()
    record = store.get(owner, workspace_ai.MODEL_CALL, call_id)
    store.mutate(owner, workspace_ai.MODEL_CALL, call_id, record["revision"], transform)


_purpose: contextvars.ContextVar[str | None] = contextvars.ContextVar("forge_llm_purpose", default=None)
_last_call: contextvars.ContextVar[str | None] = contextvars.ContextVar("forge_llm_last_call", default=None)


def last_call_id() -> str | None:
    """model_call record id of the latest ask() in this context; None when blocked or when a test double ran."""
    return _last_call.get()


def ask(system: str, user: str, schema_model: type[T], *, purpose: str) -> T:
    """What call sites use: call_json with a purpose (UC-05).

    The purpose goes as a keyword when the active call_json accepts one (the real function does), and through
    a context variable otherwise, so simple three-argument test doubles of call_json keep working.
    """
    _last_call.set(None)
    target = call_json  # module attribute: tests may replace it
    try:
        params = inspect.signature(target).parameters
    except (TypeError, ValueError):
        params = {}
    if "purpose" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return target(system, user, schema_model, purpose=purpose)
    token = _purpose.set(purpose)
    try:
        return target(system, user, schema_model)
    finally:
        _purpose.reset(token)


def call_json(system: str, user: str, schema_model: type[T], *, purpose: str | None = None) -> T:
    purpose = purpose or _purpose.get()
    from forge_resume import workspace_store

    if workspace_store._active.get() is not None:
        # UC-09 S1.5: a model call must never hold the database lock (the reservation would join the caller's
        # transaction and keep it open across the network call).
        raise RuntimeError("model call attempted inside an open store transaction")
    if not _egress_permitted():
        grant = _grant()
        revoked = bool(grant and not grant["data"].get("enabled") and grant["data"].get("revoked_at"))
        raise EgressBlocked("blocked_egress_revoked" if revoked else "blocked_egress_not_configured")
    route = _route(purpose)
    call_id = _reserve(purpose, system, user, route)
    _last_call.set(call_id)
    full_system = (
        system
        + "\n\nReply with only JSON (no prose, no code fences) matching this JSON schema:\n"
        + json.dumps(schema_model.model_json_schema())
    )

    ctx = _ctx.get()
    usage = None
    try:
        if ctx and ctx[0] == "subscription":
            full_prompt = full_system + "\n\n" + user
            # The prompt goes through stdin: on Windows `claude` is a .cmd shim and cmd.exe cuts an
            # argument at its first newline, so the model would only see the first line.
            proc = subprocess.run(
                # The CLI has no reply-limit flag; the reservation still used route["max_tokens"] (UC-10 R1).
                [shutil.which("claude") or "claude", "-p", "--model", route["model"]],
                input=full_prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
            if proc.returncode != 0:
                raise RuntimeError("claude CLI call failed")
            text = proc.stdout
        else:
            if not _effective_api_key():
                raise RuntimeError("ANTHROPIC_API_KEY is not set")
            resp = _client().messages.create(
                model=route["model"],
                max_tokens=route["max_tokens"],
                system=full_system,
                messages=[{"role": "user", "content": user}],
            )
            usage = getattr(resp, "usage", None)
            text = "".join(block.text for block in resp.content if hasattr(block, "text"))
            if getattr(resp, "stop_reason", None) == "max_tokens":
                _settle(call_id, "succeeded", usage)       # the tokens were spent
                raise ReplyTruncated(purpose or "")
    except ReplyTruncated:
        raise
    except BaseException:
        _settle(call_id, "uncertain")  # the reservation keeps counting: spend is never under-counted
        raise
    _settle(call_id, "succeeded", usage)

    text = text.strip()
    match = _FENCE.match(text)
    if match:
        text = match.group(1)
    elif not text.startswith("{") and "{" in text and "}" in text:
        text = text[text.index("{"): text.rindex("}") + 1]  # a reply that wraps its JSON in a sentence
    return schema_model.model_validate_json(text)
