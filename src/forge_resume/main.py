"""The FastAPI app. It serves the job, profile and graph API as well as /health.

Run it with `forge` (the CLI) or `uvicorn forge_resume.main:app --reload`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, echo, extract, finalize, graph, guard, interview, jobs, llm, refine, research, reviews, tailor, upskill, usersettings, workextract, workgraph, workquestions
from .config import settings
from .profile import Profile, load_profile, save_profile

COOKIE = "forge_session"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()  # make sure data/ exists before we serve
    yield


app = FastAPI(title="forge_resume", version="0.1.0", lifespan=lifespan)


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
    username: str
    password: str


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
    backend = usersettings.get_backend(user.id)
    key = usersettings.get_api_key(user.id)
    model = usersettings.get_model(user.id)
    if backend == "subscription" and user.role != "admin":
        backend = "api"
    llm.set_context(backend, key, model)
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
    """Register. The first ever user becomes the admin (you); the rest are plain users."""
    try:
        user = auth.register(body.username, body.password)
    except ValueError as err:
        raise HTTPException(400, str(err))
    _set_session_cookie(response, auth.create_session(user.id))
    return user.model_dump()


@app.post("/api/auth/login")
def login(body: CredentialsIn, response: Response) -> dict:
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
    except RuntimeError:
        raise HTTPException(400, "No model configured — set your API key or backend in Settings.")
    return {"versions": versions}


@app.get("/health")
def health() -> dict[str, str]:
    """A liveness check. The Docker HEALTHCHECK and the tests hit this."""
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
    """Build the .docx from the job's saved tailored units and return it."""
    job = jobs.get_job(job_id, user.id)
    if job is None:
        raise HTTPException(404, "job not found")
    if not job.units:
        raise HTTPException(400, "tailor the job before finalizing")
    basics = (load_profile(user.id) or Profile()).basics
    out = finalize.build_docx(job.units, basics, settings.data_dir / f"resume-{user.id}-{job_id}.docx")
    return FileResponse(
        out,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"resume-{job_id}.docx",
    )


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


# Serve the built React app (frontend/ -> web_dist) when present; otherwise the legacy
# vanilla web/ pages. Run `npm run build` in frontend/ to produce web_dist.
_web_root = Path(__file__).parent / "web_dist"
if not (_web_root / "index.html").exists():
    _web_root = Path(__file__).parent / "web"
app.mount("/", StaticFiles(directory=_web_root, html=True), name="web")
