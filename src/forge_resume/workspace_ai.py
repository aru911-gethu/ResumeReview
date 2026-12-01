"""Owner-scoped model consent: data classes, purposes, the model grant and today's usage.

The grant is one 'model_grant' record per owner. It stores only switches, caps and timestamps,
never prompt, response or key text. Usage is counted from 'model_call' records written by llm.py.
"""
from __future__ import annotations

import shutil
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import usersettings
from . import workspace_store as store

GRANT = "model_grant"
MODEL_CALL = "model_call"
FACT_POLICY = "ai_fact_policy"   # one record per owner: {"excluded_fact_ids": [...], "updated_at", "actor"}
DATA_CLASSES = ("career_private", "career_public_wording", "jd_public", "course_private", "answers")
PURPOSES: dict[str, frozenset[str]] = {
    "requirements": frozenset({"jd_public"}),
    "fit": frozenset({"jd_public", "career_private"}),
    "tailor": frozenset({"jd_public", "career_private"}),
    "refine": frozenset({"jd_public", "career_private"}),
    "suggest": frozenset({"jd_public", "career_private"}),
    "interview": frozenset({"jd_public", "career_private"}),
    "profile_import": frozenset({"career_private"}),
    "work_import": frozenset({"career_private"}),
    "research": frozenset({"jd_public"}),
}


def get_grant(owner: int) -> dict | None:
    records = store.list_records(owner, GRANT)
    return records[0] if records else None


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def counted_tokens(data: dict) -> int:
    if data.get("tokens_in") is not None and data.get("tokens_out") is not None:
        return data["tokens_in"] + data["tokens_out"]
    return int(data.get("reserved_tokens") or 0)


def usage_today(owner: int, day: str | None = None) -> dict:
    day = day or today()
    usage = {"requests": 0, "tokens": 0}
    for record in store.list_records(owner, MODEL_CALL):
        if record["data"].get("day") == day:
            usage["requests"] += 1
            usage["tokens"] += counted_tokens(record["data"])
    return usage


def provider_status(owner: int) -> dict:
    backend = usersettings.get_backend(owner)
    if backend == "api":
        configured = bool(usersettings.get_api_key(owner))
    elif backend == "subscription":
        configured = shutil.which("claude") is not None
    else:
        configured = False
    return {"backend": backend, "configured": configured}


def ai_state(owner: int) -> str:
    grant = get_grant(owner)
    if grant is None:
        return "blocked_egress_not_configured"
    data = grant["data"]
    if not data.get("enabled"):
        return "blocked_egress_revoked" if data.get("revoked_at") else "blocked_egress_not_configured"
    if not provider_status(owner)["configured"]:
        return "blocked_egress_not_configured"
    return "enabled"


class AiGrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    purposes: list[str]
    data_classes: list[str]
    daily_request_cap: int = Field(ge=1, le=1000)
    daily_token_cap: int = Field(ge=1000, le=2_000_000)

    @field_validator("purposes")
    @classmethod
    def _known_purposes(cls, values: list[str]) -> list[str]:
        unknown = [value for value in values if value not in PURPOSES]
        if unknown:
            raise ValueError(f"unknown purposes: {unknown}")
        return values

    @field_validator("data_classes")
    @classmethod
    def _known_classes(cls, values: list[str]) -> list[str]:
        unknown = [value for value in values if value not in DATA_CLASSES]
        if unknown:
            raise ValueError(f"unknown data classes: {unknown}")
        return values


def excluded_fact_ids(owner: int) -> set[str]:
    """Facts the owner said must never be sent to a model (UC-09 S1.2). Kept apart from the fact record (C1)."""
    records = store.list_records(owner, FACT_POLICY)
    return set(records[0]["data"].get("excluded_fact_ids", [])) if records else set()


def set_fact_excluded(owner: int, actor: int, evidence_id: str, excluded: bool) -> dict:
    with store.transaction():
        records = store.list_records(owner, FACT_POLICY)
        if not records:
            return store.create(owner, FACT_POLICY, {"excluded_fact_ids": [evidence_id] if excluded else [],
                                                     "updated_at": store.now(), "actor": actor})

        def transform(data: dict) -> dict:
            ids = set(data.get("excluded_fact_ids", []))
            (ids.add if excluded else ids.discard)(evidence_id)
            return {**data, "excluded_fact_ids": sorted(ids), "updated_at": store.now(), "actor": actor}

        return store.mutate(owner, FACT_POLICY, records[0]["id"], records[0]["revision"], transform)


class FactPolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    excluded: bool


def _etag(response: Response, record: dict) -> dict:
    response.headers["ETag"] = f'"{record["revision"]}"'
    return record


def build_router(current_user) -> APIRouter:
    router = APIRouter(prefix="/api/workspace")
    if_match_header = Header(default=None, alias="If-Match")

    @router.get("/ai")
    def read_ai(user=Depends(current_user)) -> dict:
        return {
            "grant": get_grant(user.id),
            "purposes": {name: sorted(classes) for name, classes in PURPOSES.items()},
            "data_classes": list(DATA_CLASSES),
            "usage_today": usage_today(user.id),
            "provider": provider_status(user.id),
        }

    @router.put("/ai")
    def put_ai(body: AiGrantIn, response: Response, if_match: str | None = if_match_header,
               user=Depends(current_user)) -> dict:
        fields = {
            "purposes": body.purposes,
            "data_classes": body.data_classes,
            "daily_request_cap": body.daily_request_cap,
            "daily_token_cap": body.daily_token_cap,
            "enabled": body.enabled,
            "actor": user.id,
        }
        existing = get_grant(user.id)
        if existing is None:
            data = {**fields,
                    "granted_at": store.now() if body.enabled else None,
                    "revoked_at": None}
            return _etag(response, store.create(user.id, GRANT, data))

        def transform(old: dict) -> dict:
            replacement = {**old, **fields}
            if body.enabled:
                replacement["granted_at"] = store.now()
                replacement["revoked_at"] = None
            return replacement

        record = store.mutate(user.id, GRANT, existing["id"], if_match, transform)
        return _etag(response, record)

    @router.get("/ai/fact-policy")
    def read_fact_policy(user=Depends(current_user)) -> dict:
        return {"excluded_fact_ids": sorted(excluded_fact_ids(user.id))}

    @router.put("/ai/fact-policy/{evidence_id}")
    def put_fact_policy(evidence_id: str, body: FactPolicyIn, user=Depends(current_user)) -> dict:
        # An idempotent set of one ID: no If-Match (section 2.3). 404 when the fact is not the owner's.
        try:
            store.get(user.id, "evidence", evidence_id)
        except store.DomainError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        record = set_fact_excluded(user.id, user.id, evidence_id, body.excluded)
        return {"excluded_fact_ids": record["data"]["excluded_fact_ids"]}

    @router.post("/ai/revoke")
    def revoke_ai(response: Response, if_match: str | None = if_match_header,
                  user=Depends(current_user)) -> dict:
        existing = get_grant(user.id)
        if existing is None:
            raise store.DomainError(404, "grant not found")
        record = store.mutate(user.id, GRANT, existing["id"], if_match,
                              lambda d: {**d, "enabled": False, "revoked_at": store.now(), "actor": user.id})
        return _etag(response, record)

    return router
