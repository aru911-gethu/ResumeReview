"""The FastAPI app. It serves the job, profile and graph API as well as /health.

Run it with `forge` (the CLI) or `uvicorn forge_resume.main:app --reload`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette._utils import get_route_path
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from pydantic import BaseModel, Field

from . import auth, echo, extract, graph, guard, interview, jobs, llm, refine, research, reviews, tailor, upskill, usersettings, workextract, workgraph, workquestions
from .config import settings
from . import workspace_agent, workspace_ai, workspace_career, workspace_discovery, workspace_fit, workspace_handlers, workspace_home, workspace_interview, workspace_learning, workspace_ops, workspace_skills, workspace_store, workspace_tailor
from .workspace_body_limit import LearningIntakeBodyLimit
from .profile import Profile, load_profile, save_profile

COOKIE = "forge_session"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()  # make sure data/ exists before we serve
    if settings.require_workspace_ui and not _workspace_ui_ready():
        raise RuntimeError("workspace_ui_missing: build the React frontend before serving")
    yield


app = FastAPI(title="forge_resume", version="0.1.0", lifespan=lifespan)
app.add_middleware(LearningIntakeBodyLimit)


@app.middleware("http")
async def _same_origin_mutations(request: Request, call_next):
    """Reject cross-origin browser writes and disallowed Host headers.

    Origin and Referer checks cover session-authenticated browser mutations;
    non-browser clients without either must present a same-origin token header.
    Authentication remains required on every workspace route.
    """
    from fastapi.responses import JSONResponse

    if get_route_path(request.scope).startswith("/api/"):
        configured = {item.strip().lower() for item in settings.allowed_origins.split(",") if item.strip()}
        expected = {urlsplit(item).netloc.lower() for item in configured}
        host = request.headers.get("host", "").lower()
        if not host or host not in expected:
            return JSONResponse(status_code=403, content={"detail": "untrusted host"})
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            referer = request.headers.get("referer")
            if origin and origin.rstrip("/").lower() not in configured:
                return JSONResponse(status_code=403, content={"detail": "cross-origin mutation blocked"})
            if referer:
                parts = urlsplit(referer)
                if f"{parts.scheme}://{parts.netloc}".lower() not in configured:
                    return JSONResponse(status_code=403, content={"detail": "cross-origin mutation blocked"})
            if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
                return JSONResponse(status_code=403, content={"detail": "cross-origin mutation blocked"})
            if not (origin or referer or request.headers.get("x-forge-request") == "same-origin"):
                return JSONResponse(status_code=403, content={"detail": "origin or X-Forge-Request required"})
    return await call_next(request)


@app.exception_handler(workspace_store.DomainError)
async def _workspace_error(request: Request, error: workspace_store.DomainError):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=error.status, content={"detail": error.detail})


_EGRESS_MESSAGES = {
    "blocked_egress_not_configured": "AI is not set up. Turn it on in Settings → AI use, with your own API key or backend.",
    "blocked_egress_revoked": "AI use was switched off in Settings → AI use. Turn it on again to continue.",
    "blocked_data_class_not_permitted": "This AI task is not allowed by your AI use settings (task or data type not granted).",
    "blocked_budget": "Today's AI budget is used up. Raise the daily cap in Settings → AI use, or try again tomorrow.",
    "blocked_route_not_configured": "This usage points to an AI connection that is missing, switched off or does not offer the chosen model. Fix it in Settings, AI use.",
    "blocked_route_budget": "Today's budget for this usage is used up.",
}


@app.exception_handler(llm.EgressBlocked)
async def _egress_blocked(request: Request, error: llm.EgressBlocked):
    # UC-05: nothing left the machine. A clear 403 with the code instead of a 500.
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=403, content={"detail": error.code,
                                                  "message": _EGRESS_MESSAGES.get(error.code, "AI call blocked.")})


@app.exception_handler(llm.ReplyTruncated)
async def _reply_truncated(request: Request, error: llm.ReplyTruncated):
    # UC-10 R1: the model stopped at the reply limit. Tokens were spent; say how to fix it.
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=502, content={
        "detail": "model_reply_truncated",
        "message": "The AI reply was cut off at the size limit. Raise the reply size for this usage in Settings, "
                   "or tailor fewer lines at once."})


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, error: RequestValidationError):
    # FastAPI's default validation body includes rejected input. Never reflect credentials.
    path = get_route_path(request.scope)
    if path.startswith("/api/workspace/ai/connections"):
        # UC-10 R2: a connection key is write-only; a rejected request never echoes what was sent.
        from fastapi.responses import JSONResponse
        fields = sorted({".".join(str(p) for p in e.get("loc", ())[1:]) for e in error.errors()})
        return JSONResponse(status_code=422, content={"detail": "invalid request", "fields": fields})
    if path in {"/api/auth/login", "/api/auth/signup"}:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=422, content={"detail": "Invalid credentials format or length."})
    return await request_validation_exception_handler(request, error)


class JobIn(BaseModel):
    jd: str
    title: str = ""
    company: str = ""


class RefineIn(BaseModel):
    request: str
    history: list[dict] = []


class UnitIn(BaseModel):
    unit_id: str
    text: str


class ImportIn(BaseModel):
    text: str


class WorkImportIn(BaseModel):
    text: str
    source: str = ""


class WorkAnswerIn(BaseModel):
    work_id: str
    kind: str
    text: str


class CredentialsIn(BaseModel):
    username: str = Field(min_length=1, max_length=auth.MAX_USERNAME_LEN)
    password: str = Field(min_length=1, max_length=auth.MAX_PASSWORD_LEN)


class SettingsIn(BaseModel):
    backend: str | None = None
    api_key: str | None = None
    model: str | None = None


# --- auth: dependencies + routes (M1) ---------------------------------------
# These dependencies exist now; existing routes get them in M2, when data is scoped per user.

async def current_user(forge_session: str | None = Cookie(default=None)) -> AsyncIterator[auth.User]:
    """Yield the logged-in user and set this request's LLM context from their settings."""
    user = auth.user_for_session(forge_session)
    if user is None:
        raise HTTPException(401, "not authenticated")
    workspace_ai.bind(user.id, user.role)   # UC-10 R2: same rules, shared with the background worker
    try:
        yield user
    finally:
        llm.clear_context()


def require_admin(user: auth.User = Depends(current_user)) -> auth.User:
    if user.role != "admin":
        raise HTTPException(403, "admin only")
    return user


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(auth.SESSION_TTL.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@app.post("/api/auth/signup")
def signup(body: CredentialsIn, response: Response) -> dict:
    """Public signup is disabled; provision the first owner with forge bootstrap."""
    raise HTTPException(403, "public signup disabled; run forge bootstrap locally")


@app.post("/api/auth/login")
def login(body: CredentialsIn, response: Response, request: Request) -> dict:
    try:
        auth.reserve_login_attempt(request.client.host if request.client else None)
    except auth.LoginRateLimited as error:
        raise HTTPException(429, str(error), headers={"Retry-After": str(error.retry_after)}) from None
    except sqlite3.Error:
        raise HTTPException(503, "Sign-in temporarily unavailable.") from None
    user = auth.authenticate(body.username, body.password)
    if user is None:
        raise HTTPException(401, "invalid username or password")
    _set_session_cookie(response, auth.create_session(user.id))
    return user.model_dump()


@app.post("/api/auth/logout")
def logout(response: Response, forge_session: str | None = Cookie(default=None)) -> dict:
    auth.delete_session(forge_session)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def whoami(user: auth.User = Depends(current_user)) -> dict:
    return user.model_dump()


@app.get("/api/settings")
def get_settings_route(user: auth.User = Depends(current_user)) -> dict:
    return usersettings.get_settings(user.id)


@app.post("/api/settings")
def set_settings_route(body: SettingsIn, user: auth.User = Depends(current_user)) -> dict:
    """Set the backend and/or API key. The key is stored encrypted and never echoed back."""
    if body.backend is not None and body.backend not in ("api", "subscription"):
        raise HTTPException(400, "backend must be 'api' or 'subscription'")
    if body.backend == "subscription" and user.role != "admin":
        raise HTTPException(403, "subscription backend is admin only")
    if body.model is not None and body.model not in usersettings.MODELS:
        raise HTTPException(400, "unknown model")
    if body.api_key is not None and body.api_key.strip():
        usersettings.set_api_key(user.id, body.api_key.strip())
    if body.backend is not None:
        usersettings.set_backend(user.id, body.backend)
    if body.model is not None:
        usersettings.set_model(user.id, body.model)
    return usersettings.get_settings(user.id)


class DecisionIn(BaseModel):
    decisions: dict


class SuggestIn(BaseModel):
    index: int
    mode: str = "more"  # 'more' | 'answer'
    answer: str = ""


@app.get("/api/reviews")
def list_reviews_route(user: auth.User = Depends(current_user)) -> list[dict]:
    return reviews.list_reviews(user.id)


@app.get("/api/reviews/{review_id}")
def get_review_route(review_id: str, user: auth.User = Depends(current_user)) -> dict:
    doc = reviews.get_review(user.id, review_id)
    if doc is None:
        raise HTTPException(404, "review not found")
    return doc


@app.post("/api/reviews/{review_id}/decision")
def save_review_decision(review_id: str, body: DecisionIn, user: auth.User = Depends(current_user)) -> dict:
    saved = reviews.save_decisions(user.id, review_id, body.decisions)
    if saved is None:
        raise HTTPException(404, "review not found")
    return saved


@app.post("/api/reviews/{review_id}/suggest")
def suggest_review_versions(review_id: str, body: SuggestIn, user: auth.User = Depends(current_user)) -> dict:
    """Ask the model for more truthful rewrites of one line, or one that weaves in the user's answer."""
    doc = reviews.get_review(user.id, review_id)
    if doc is None:
        raise HTTPException(404, "review not found")
    try:
        versions = reviews.suggest_versions(doc, body.index, body.mode, body.answer)
    except ValueError as err:
        raise HTTPException(400, str(err))
    except llm.EgressBlocked:
        raise  # 403 with its code (UC-05 handler)
    except RuntimeError:
        raise HTTPException(400, "No model configured — set your API key or backend in Settings.")
    return {"versions": versions}


@app.get("/health")
def health() -> dict[str, str]:
    """A liveness check. The Docker HEALTHCHECK and the tests hit this."""
    if settings.require_workspace_ui and not _workspace_ui_ready():
        raise HTTPException(503, "workspace_ui_missing")
    return {"status": "ok", "app": "forge_resume"}


@app.post("/api/jobs")
def create_job_route(body: JobIn, user: auth.User = Depends(current_user)) -> dict:
    return jobs.create_job(body.jd, body.title, body.company, user.id).model_dump()


@app.get("/api/jobs")
def list_jobs_route(user: auth.User = Depends(current_user)) -> list[dict]:
    return [
        {"id": j.id, "title": j.title, "company": j.company, "fit": j.fit}
        for j in jobs.list_jobs(user.id)
    ]


@app.get("/api/jobs/{job_id}")
def get_job_route(job_id: int, user: auth.User = Depends(current_user)) -> dict:
    job = jobs.get_job(job_id, user.id)
    if job is None:
        raise HTTPException(404, "job not found")
    return job.model_dump()


@app.post("/api/jobs/{job_id}/tailor")
def tailor_job(job_id: int, user: auth.User = Depends(current_user)) -> list[dict]:
    job = jobs.get_job(job_id, user.id)
    if job is None:
        raise HTTPException(404, "job not found")
    prof = load_profile(user.id) or Profile()
    units = tailor.tailor(prof, job.requirements, user.id)
    jobs.save_units(job_id, units, user.id)
    return [u.model_dump() for u in units]


@app.post("/api/jobs/{job_id}/refine")
def refine_job(job_id: int, body: RefineIn, user: auth.User = Depends(current_user)) -> dict:
    """Ask for a change in chat: apply the proposed edits to the saved units and return the reply."""
    job = jobs.get_job(job_id, user.id)
    if job is None:
        raise HTTPException(404, "job not found")
    if not job.units:
        raise HTTPException(400, "tailor the job before refining")
    profile = load_profile(user.id) or Profile()
    result = refine.refine(job.units, job.requirements, profile, body.request, body.history, user.id)
    units = job.units
    applied = False
    for edit in result.edits:
        for unit in units:
            if unit.id == edit.unit_id:
                unit.text = edit.new_text
                unit.serves = edit.serves
                unit.unverified = edit.unverified
                applied = True
    if applied:
        jobs.save_units(job_id, units, user.id)
    return {
        "reply": result.reply,
        "declined": result.declined,
        "edits": [
            {"unit_id": e.unit_id, "previous_text": e.previous_text, "new_text": e.new_text}
            for e in result.edits
        ],
        "units": [u.model_dump() for u in units],
    }


@app.post("/api/jobs/{job_id}/unit")
def set_unit(job_id: int, body: UnitIn, user: auth.User = Depends(current_user)) -> dict:
    """Set one unit's text by hand (also used for undo) and re-run the fact-guard on it."""
    job = jobs.get_job(job_id, user.id)
    if job is None:
        raise HTTPException(404, "job not found")
    unit = next((u for u in job.units if u.id == body.unit_id), None)
    if unit is None:
        raise HTTPException(404, "unit not found")
    profile = load_profile(user.id) or Profile()
    unit.text = body.text
    unit.unverified = guard.unverified_facts(body.text, guard.fact_sources(profile))
    jobs.save_units(job_id, job.units, user.id)
    return unit.model_dump()


@app.post("/api/jobs/{job_id}/finalize")
def finalize_job(job_id: int, user: auth.User = Depends(current_user)):
    """Legacy export is not a reviewed workspace release; fail closed."""
    raise HTTPException(409, "legacy_finalize_disabled: use workspace candidate and release flow")


@app.get("/api/jobs/{job_id}/echo")
def echo_job(job_id: int, user: auth.User = Depends(current_user)) -> list[str]:
    """Words the saved tailored resume echoes from the job posting."""
    job = jobs.get_job(job_id, user.id)
    if job is None:
        raise HTTPException(404, "job not found")
    text = "\n".join(u.text for u in job.units)
    return echo.echo_check(text, job.raw_jd)


@app.get("/api/companies/{name}/research")
def company_research_route(name: str, user: auth.User = Depends(current_user)) -> dict:
    return research.research_for(name).model_dump()


@app.post("/api/jobs/{job_id}/interview")
def interview_job(job_id: int, user: auth.User = Depends(current_user)) -> dict:
    job = jobs.get_job(job_id, user.id)
    if job is None:
        raise HTTPException(404, "job not found")
    return interview.interview_prep(job, load_profile(user.id) or Profile()).model_dump()


@app.get("/api/graph")
def get_graph(user: auth.User = Depends(current_user)) -> dict[str, list[dict]]:
    g = graph.build_graph(jobs.all_scored(user.id))
    return {"best_at": graph.best_at(g), "gaps": graph.gaps(g), "learn_next": graph.learn_next(g)}


@app.get("/api/upskill")
def get_upskill(user: auth.User = Depends(current_user)) -> dict:
    return upskill.upskill_plan(jobs.all_scored(user.id))


@app.get("/api/profile")
def get_profile(user: auth.User = Depends(current_user)) -> dict:
    return (load_profile(user.id) or Profile()).model_dump()


@app.post("/api/profile")
def put_profile(body: Profile, user: auth.User = Depends(current_user)) -> dict:
    save_profile(body, user.id)
    return body.model_dump()


@app.post("/api/profile/import")
def import_profile(body: ImportIn, user: auth.User = Depends(current_user)) -> dict:
    """Parse a pasted text/Markdown resume into the Profile, save it and return it."""
    if not body.text.strip():
        raise HTTPException(400, "resume text required")
    profile = extract.extract_profile(body.text)
    save_profile(profile, user.id)
    return profile.model_dump()


@app.post("/api/workgraph/import")
def import_workgraph(body: WorkImportIn, user: auth.User = Depends(current_user)) -> dict:
    """Extract work items from a pasted AI chat, ingest them into the work graph and return its summary."""
    if not body.text.strip():
        raise HTTPException(400, "chat text required")
    source = body.source.strip() or "chat"
    g = workgraph.load(user.id)
    items = workextract.extract_work(body.text, source)
    workextract.ingest_work(g, items, source)
    workgraph.save(g, user.id)
    return workgraph.summary(g)


@app.get("/api/workgraph")
def get_workgraph(user: auth.User = Depends(current_user)) -> dict:
    g = workgraph.load(user.id)
    return {"summary": workgraph.summary(g), "works": workgraph.works(g)}


@app.get("/api/workgraph/questions")
def get_workgraph_questions(user: auth.User = Depends(current_user)) -> list[dict]:
    """The gap questions: one per missing fact kind for each work."""
    return workquestions.gap_questions(workgraph.load(user.id))


@app.post("/api/workgraph/answer")
def answer_workgraph(body: WorkAnswerIn, user: auth.User = Depends(current_user)) -> dict:
    """Save an answer as a fact on the work; the graph is written only if the answer is valid."""
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "answer text required")
    g = workgraph.load(user.id)
    try:
        workquestions.apply_answer(g, body.work_id, body.kind, text)
    except ValueError as err:
        raise HTTPException(400, str(err))
    workgraph.save(g, user.id)
    return workgraph.summary(g)


app.include_router(workspace_home.build_router(current_user))
app.include_router(workspace_career.build_router(current_user))
app.include_router(workspace_discovery.build_router(current_user))
app.include_router(workspace_learning.build_router(current_user))
app.include_router(workspace_ops.build_router(current_user))
app.include_router(workspace_ai.build_router(current_user))
app.include_router(workspace_tailor.build_router(current_user))
app.include_router(workspace_fit.build_router(current_user))
app.include_router(workspace_interview.build_router(current_user))
app.include_router(workspace_agent.build_router(current_user))
app.include_router(workspace_skills.build_router(current_user))
workspace_handlers.register_all()   # UC-10 R4: the same set as the worker

# Strict deployment requires the React build; developer mode keeps the legacy
# vanilla web/ pages. Run `npm run build` in frontend/ to produce web_dist.
def _workspace_index() -> Path:
    return Path(__file__).parent / "web_dist" / "index.html"


def _workspace_ui_ready() -> bool:
    return _workspace_index().is_file() and _web_root == _workspace_index().parent


_web_root = _workspace_index().parent
if not settings.require_workspace_ui and not _workspace_index().is_file():
    _web_root = Path(__file__).parent / "web"


@app.middleware("http")
async def _require_workspace_ui(request: Request, call_next):
    if settings.require_workspace_ui and not _workspace_ui_ready():
        if request.url.path != "/health" and not request.url.path.startswith("/api/"):
            from fastapi.responses import PlainTextResponse
            return PlainTextResponse("workspace_ui_missing", status_code=503)
    return await call_next(request)


# Browser-side egress defense (technical design 11.5). The CSP limits what the
# browser loads or connects to; it does not prove zero egress and is no substitute
# for a browser test. Sonner injects a runtime <style> element, so style-src allows
# inline styles; script-src allows no inline script. frame-src covers the
# same-origin candidate PDF iframe. Ordinary link navigation is not restricted.
HTML_CSP = "; ".join((
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "frame-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
))


class BrowserSecurityHeaders:
    """Add browser hardening headers without replacing any a route already set."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        private_api = get_route_path(scope).startswith("/api/")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                html = headers.get("content-type", "").lower().startswith("text/html")
                headers.setdefault("X-Content-Type-Options", "nosniff")
                # no-referrer on the page would make browsers send Origin: null on
                # same-origin writes, which _same_origin_mutations rejects.
                headers.setdefault("Referrer-Policy", "same-origin" if html else "no-referrer")
                if html and "content-security-policy" not in headers:
                    headers["Content-Security-Policy"] = HTML_CSP
                    headers.setdefault("X-Frame-Options", "DENY")
                if private_api:
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)


# Added last so it is outermost and also covers middleware-generated rejections.
app.add_middleware(BrowserSecurityHeaders)
app.mount("/", StaticFiles(directory=_web_root, html=True), name="web")
