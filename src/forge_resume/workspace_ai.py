"""Owner-scoped model consent: data classes, purposes, the model grant and today's usage.

The grant is one 'model_grant' record per owner. It stores only switches, caps and timestamps,
never prompt, response or key text. Usage is counted from 'model_call' records written by llm.py.
"""
from __future__ import annotations

import shutil
from datetime import datetime, timezone
from typing import Literal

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
    "interview_feedback": frozenset({"jd_public", "career_private", "answers"}),   # UC-12 S3.3; S3.4 calls it
    "profile_import": frozenset({"career_private"}),
    "work_import": frozenset({"career_private"}),
    "research": frozenset({"jd_public"}),
    "rank": frozenset({"jd_public", "career_private"}),             # UC-11 S2.3: an AI opinion on the short list
    "diagnose": frozenset({"course_private"}),                      # UC-13 S4.6: concepts from course lines
    "question_gen": frozenset({"course_private"}),                  # UC-13 S4.6: practice items for a concept
    "teach": frozenset({"course_private"}),                         # UC-13 S4.7: a lesson on one concept
    "tutor": frozenset({"course_private"}),                         # UC-13 S4.7: an answer to the owner's question
    "grade": frozenset({"course_private", "answers"}),              # UC-13 S4.8: a proposed grade, never a review
    "query": frozenset({"jd_public", "career_private", "course_private"}),   # UC-13 S4.10: Ask, IDs and labels only
}
# UC-10 R1: every purpose belongs to exactly one area. A step that adds a purpose adds it to its area too.
AREAS: dict[str, tuple[str, ...]] = {
    "resume":     ("requirements", "fit", "tailor", "suggest", "refine"),
    "job_search": ("research", "rank"),
    "interview":  ("interview", "interview_feedback"),
    "import":     ("profile_import", "work_import"),
    "teaching":   ("diagnose", "teach", "tutor"),
    "practice":   ("question_gen", "grade"),
    "ask":        ("query",),
}
AREA_LABELS = {"resume": "Résumé", "job_search": "Job search", "interview": "Interview",
               "import": "Import", "teaching": "Teaching", "practice": "Practice and grading", "ask": "Ask"}
MAX_TOKENS_MIN, MAX_TOKENS_MAX = 256, 8192


def area_of(purpose: str | None) -> str | None:
    return next((area for area, names in AREAS.items() if purpose in names), None)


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


class RouteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str | None = None
    max_tokens: int | None = Field(default=None, ge=MAX_TOKENS_MIN, le=MAX_TOKENS_MAX)
    connection_id: str | None = Field(default=None, max_length=64)       # UC-10 R2: "default" or a record id

    @field_validator("model")
    @classmethod
    def _known_model(cls, value: str | None) -> str | None:
        if value is not None and value not in usersettings.MODELS:
            raise ValueError(f"unknown model: {value}")
        return value


class AreaRouteIn(RouteIn):
    daily_request_cap: int | None = Field(default=None, ge=1, le=1000)          # UC-10 R2: a budget per area
    daily_token_cap: int | None = Field(default=None, ge=1000, le=2_000_000)


class RoutesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default: RouteIn = Field(default_factory=RouteIn)
    areas: dict[str, AreaRouteIn] = Field(default_factory=dict)
    purposes: dict[str, RouteIn] = Field(default_factory=dict)

    @field_validator("areas")
    @classmethod
    def _known_areas(cls, value: dict) -> dict:
        unknown = [key for key in value if key not in AREAS]
        if unknown:
            raise ValueError(f"unknown areas: {unknown}")
        return value

    @field_validator("purposes")
    @classmethod
    def _known_route_purposes(cls, value: dict) -> dict:
        unknown = [key for key in value if key not in PURPOSES]
        if unknown:
            raise ValueError(f"unknown purposes: {unknown}")
        return value


def resolve_route(owner: int, purpose: str, *, fallback_model: str, fallback_max_tokens: int) -> dict:
    """Model and reply size for a purpose, each field resolved on its own: purpose, area, default, settings."""
    grant = get_grant(owner)
    routes = (grant["data"].get("routes") if grant else None) or {}
    return resolve_from(routes, purpose, fallback_model=fallback_model, fallback_max_tokens=fallback_max_tokens)


def resolve_from(routes: dict, purpose: str, *, fallback_model, fallback_max_tokens) -> dict:
    area = area_of(purpose)
    layers = (("purpose", (routes.get("purposes") or {}).get(purpose) or {}),
              ("area", (routes.get("areas") or {}).get(area) or {}),
              ("default", routes.get("default") or {}))

    def pick(field: str, fallback):
        for name, layer in layers:
            if layer.get(field) is not None:
                return layer[field], name
        return fallback, "settings"

    model, model_from = pick("model", fallback_model)
    max_tokens, tokens_from = pick("max_tokens", fallback_max_tokens)
    connection_id, connection_from = pick("connection_id", DEFAULT_CONNECTION)
    area_route = (routes.get("areas") or {}).get(area) or {}
    return {"area": area, "model": model, "max_tokens": max_tokens, "connection_id": connection_id,
            "caps": (area_route.get("daily_request_cap"), area_route.get("daily_token_cap")),
            "resolved_from": {"model": model_from, "max_tokens": tokens_from, "connection_id": connection_from}}


# --- connections (UC-10 R2) ------------------------------------------------------------------------

CONNECTION = "model_connection"
PROVIDERS = ("anthropic_api", "claude_cli")
DEFAULT_CONNECTION = "default"
MAX_CONNECTIONS = 10


class ConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    provider: Literal["anthropic_api", "claude_cli"]
    enabled: bool = True
    allowed_data_classes: list[str]
    models: list[str] = Field(min_length=1)

    @field_validator("allowed_data_classes")
    @classmethod
    def _classes(cls, values: list[str]) -> list[str]:
        unknown = [v for v in values if v not in DATA_CLASSES]
        if unknown:
            raise ValueError(f"unknown data classes: {unknown}")
        return values

    @field_validator("models")
    @classmethod
    def _models(cls, values: list[str]) -> list[str]:
        unknown = [v for v in values if v not in usersettings.MODELS]
        if unknown:
            raise ValueError(f"unknown models: {unknown}")
        return values


class ConnectionPing(BaseModel):
    word: str = ""


class ConnectionKeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(min_length=8, max_length=400)          # never logged, never returned


def default_connection(owner: int) -> dict:
    """The built-in connection: today's backend and key, built on read. Never stored."""
    status = provider_status(owner)
    return {"id": DEFAULT_CONNECTION, "builtin": True, "revision": None,
            "data": {"name": "Default", "enabled": True,
                     "provider": "claude_cli" if status["backend"] == "subscription" else "anthropic_api",
                     "allowed_data_classes": list(DATA_CLASSES), "models": list(usersettings.MODELS),
                     "has_key": status["configured"]}}


def connection(owner: int, connection_id: str) -> dict | None:
    if connection_id == DEFAULT_CONNECTION:
        return default_connection(owner)
    try:
        record = store.get(owner, CONNECTION, connection_id)
    except store.DomainError:
        return None
    return None if record["data"].get("deleted_at") else record


def list_connections(owner: int) -> list[dict]:
    stored = [c for c in store.list_records(owner, CONNECTION) if not c["data"].get("deleted_at")]
    stored.sort(key=lambda c: c["created_at"])
    return [default_connection(owner), *stored]


def bind(owner: int, role: str) -> None:
    """Put this owner's default connection into the gateway context. Same rules as main.current_user."""
    from . import llm
    backend = usersettings.get_backend(owner)
    if backend == "subscription" and role != "admin":
        backend = "api"
    llm.set_context(backend, usersettings.get_api_key(owner), usersettings.get_model(owner))
    llm.set_owner(owner)
    llm.set_role(role)


def _route_entries(routes: dict) -> list[tuple[str, dict]]:
    entries = [("default", routes.get("default") or {})]
    entries += [(f"areas.{k}", v or {}) for k, v in (routes.get("areas") or {}).items()]
    entries += [(f"purposes.{k}", v or {}) for k, v in (routes.get("purposes") or {}).items()]
    return entries


def check_routes(owner: int, routes: dict) -> None:
    """Every named connection exists for this owner, and for every purpose the model it resolves to is offered
    by the connection it resolves to (fields resolve on their own, so the pair is checked as resolved)."""
    for where, route in _route_entries(routes):
        cid = route.get("connection_id")
        if cid is not None and connection(owner, cid) is None:
            raise HTTPException(422, f"{where}: connection {cid} does not exist")
    for purpose in PURPOSES:
        resolved = resolve_from(routes, purpose, fallback_model=None, fallback_max_tokens=None)
        conn = connection(owner, resolved["connection_id"])
        if resolved["model"] is not None and resolved["model"] not in conn["data"]["models"]:
            raise HTTPException(422, f"purposes.{purpose}: model {resolved['model']} is not offered by "
                                     f"connection {conn['data']['name']}")


def routes_naming(owner: int, connection_id: str) -> list[str]:
    grant = get_grant(owner)
    routes = (grant["data"].get("routes") if grant else None) or {}
    return [where for where, route in _route_entries(routes) if route.get("connection_id") == connection_id]


def usage_by_area(owner: int, day: str | None = None) -> dict[str, dict]:
    day = day or today()
    out = {area: {"requests": 0, "tokens": 0} for area in AREAS}
    for record in store.list_records(owner, MODEL_CALL):
        data = record["data"]
        area = data.get("area") or area_of(data.get("purpose"))      # older records have no area
        if data.get("day") == day and area in out:
            out[area]["requests"] += 1
            out[area]["tokens"] += counted_tokens(data)
    return out


class AiGrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    purposes: list[str]
    data_classes: list[str]
    daily_request_cap: int = Field(ge=1, le=1000)
    daily_token_cap: int = Field(ge=1000, le=2_000_000)
    routes: RoutesIn | None = None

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
        from . import llm

        return {
            "grant": get_grant(user.id),
            "purposes": {name: sorted(classes) for name, classes in PURPOSES.items()},
            "data_classes": list(DATA_CLASSES),
            "usage_today": usage_today(user.id),
            "provider": provider_status(user.id),
            "areas": {a: {"label": AREA_LABELS[a], "purposes": list(p)} for a, p in AREAS.items() if p},
            "routes": ((get_grant(user.id) or {}).get("data") or {}).get("routes") or {},
            "models": list(usersettings.MODELS),
            "usage_by_area": usage_by_area(user.id),
            "resolved": {p: resolve_route(user.id, p, fallback_model=usersettings.get_model(user.id),
                                          fallback_max_tokens=llm.MAX_TOKENS) for p in PURPOSES},
            "route_problems": llm.route_problems(),          # UC-10 R2: checked without sending anything
            "connections": list_connections(user.id),        # never a key
        }

    # --- connections (UC-10 R2). A key is write-only: no route returns it. ---------------------------

    def _domain(fn):
        try:
            return fn()
        except store.DomainError as error:
            raise HTTPException(error.status_code, str(error)) from error

    def _named(owner: int, connection_id: str) -> dict:
        record = connection(owner, connection_id) if connection_id != DEFAULT_CONNECTION else None
        if record is None:
            raise HTTPException(404, "connection not found")
        return record

    def _check_connection(owner: int, role: str, body: ConnectionIn, own_id: str | None = None) -> None:
        if body.provider == "claude_cli" and role != "admin":
            raise HTTPException(403, "the claude CLI connection is for an administrator only")
        others = [c for c in list_connections(owner)[1:] if c["id"] != own_id]
        if any(c["data"]["name"].casefold() == body.name.casefold() for c in others):
            raise HTTPException(409, "a connection with this name exists")

    @router.get("/ai/connections")
    def read_connections(user=Depends(current_user)) -> list[dict]:
        return list_connections(user.id)

    @router.post("/ai/connections", status_code=201)
    def create_connection(body: ConnectionIn, response: Response, user=Depends(current_user)) -> dict:
        _check_connection(user.id, getattr(user, "role", "user"), body)
        if len(list_connections(user.id)) - 1 >= MAX_CONNECTIONS:
            raise HTTPException(409, f"at most {MAX_CONNECTIONS} connections")
        record = store.create(user.id, CONNECTION, {**body.model_dump(), "has_key": False, "created_at": store.now(),
                                                    "actor": user.id, "deleted_at": None})
        return _etag(response, record)

    @router.put("/ai/connections/{connection_id}")
    def update_connection(connection_id: str, body: ConnectionIn, response: Response,
                          if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        _named(user.id, connection_id)
        _check_connection(user.id, getattr(user, "role", "user"), body, connection_id)
        record = _domain(lambda: store.mutate(user.id, CONNECTION, connection_id, if_match,
                                              lambda d: {**d, **body.model_dump(), "actor": user.id}))
        return _etag(response, record)

    @router.put("/ai/connections/{connection_id}/key")
    def put_connection_key(connection_id: str, body: ConnectionKeyIn, response: Response,
                           if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        record = _named(user.id, connection_id)
        if record["data"]["provider"] != "anthropic_api":
            raise HTTPException(422, "only an API connection takes a key")
        _domain(lambda: store.require_version(if_match))
        if store.require_version(if_match) != record["revision"]:
            raise HTTPException(412, f"revision conflict; current revision is {record['revision']}")
        previous = usersettings.get_connection_key(user.id, connection_id)
        usersettings.set_connection_key(user.id, connection_id, body.api_key)
        try:
            record = _domain(lambda: store.mutate(user.id, CONNECTION, connection_id, if_match,
                                                  lambda d: {**d, "has_key": True, "actor": user.id}))
        except Exception:                                    # the record did not change, so neither may the secret
            if previous is None:
                usersettings.clear_connection_key(user.id, connection_id)
            else:
                usersettings.set_connection_key(user.id, connection_id, previous)
            raise
        return _etag(response, record)

    @router.delete("/ai/connections/{connection_id}", status_code=204)
    def delete_connection(connection_id: str, if_match: str | None = if_match_header,
                          user=Depends(current_user)) -> Response:
        record = _named(user.id, connection_id)
        used = routes_naming(user.id, connection_id)
        if used:
            raise HTTPException(409, f"still used by: {', '.join(used)}")
        _domain(lambda: store.require_version(if_match))
        if store.require_version(if_match) != record["revision"]:
            raise HTTPException(412, f"revision conflict; current revision is {record['revision']}")
        previous = usersettings.get_connection_key(user.id, connection_id)
        usersettings.clear_connection_key(user.id, connection_id)
        try:
            _domain(lambda: store.mutate(user.id, CONNECTION, connection_id, if_match,
                                         lambda d: {**d, "deleted_at": store.now(), "enabled": False, "has_key": False,
                                                    "actor": user.id}))
        except Exception:                                    # the record did not change, so neither may the secret
            if previous is not None:
                usersettings.set_connection_key(user.id, connection_id, previous)
            raise
        return Response(status_code=204)

    @router.post("/ai/connections/{connection_id}/test")
    def test_connection(connection_id: str, user=Depends(current_user)) -> dict:
        """One fixed, content-free prompt through the gateway (purpose `requirements`, 256-token reply).
        It needs the grant, counts against the budget and writes a model_call. It never raises."""
        from . import llm

        record = connection(user.id, connection_id)
        if record is None:
            raise HTTPException(404, "connection not found")
        model = usersettings.get_model(user.id)
        if model not in record["data"]["models"]:
            model = record["data"]["models"][0]
        try:
            with llm.route_override(connection_id=connection_id, model=model, max_tokens=256):
                llm.ask("Reply with the word ok.", "Reply with the word ok.", ConnectionPing, purpose="requirements")
        except llm.EgressBlocked as error:
            return {"ok": False, "code": error.code}
        except llm.ReplyTruncated:
            return {"ok": False, "code": "model_reply_truncated"}
        except Exception:                                    # never echo provider errors (they may name the key)
            return {"ok": False, "code": "call_failed"}
        return {"ok": True, "code": None}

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
        if body.routes is not None:                          # UC-10 R1: a request without routes keeps them
            fields["routes"] = body.routes.model_dump(exclude_none=True)
            check_routes(user.id, fields["routes"])          # UC-10 R2: named connections and their models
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
