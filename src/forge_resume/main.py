"""The FastAPI app. It serves the job, profile and graph API as well as /health.

Run it with `forge` (the CLI) or `uvicorn forge_resume.main:app --reload`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, echo, extract, finalize, graph, guard, interview, jobs, refine, research, tailor, upskill, workextract, workgraph, workquestions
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


# --- auth: dependencies + routes (M1) ---------------------------------------
# These dependencies exist now; existing routes get them in M2, when data is scoped per user.

def current_user(forge_session: str | None = Cookie(default=None)) -> auth.User:
    user = auth.user_for_session(forge_session)
    if user is None:
        raise HTTPException(401, "not authenticated")
    return user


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


@app.get("/health")
def health() -> dict[str, str]:
    """A liveness check. The Docker HEALTHCHECK and the tests hit this."""
    return {"status": "ok", "app": "forge_resume"}


@app.post("/api/jobs")
def create_job_route(body: JobIn) -> dict:
    return jobs.create_job(body.jd, body.title, body.company).model_dump()


@app.get("/api/jobs")
def list_jobs_route() -> list[dict]:
    return [
        {"id": j.id, "title": j.title, "company": j.company, "fit": j.fit}
        for j in jobs.list_jobs()
    ]


@app.get("/api/jobs/{job_id}")
def get_job_route(job_id: int) -> dict:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    return job.model_dump()


@app.post("/api/jobs/{job_id}/tailor")
def tailor_job(job_id: int) -> list[dict]:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    prof = load_profile() or Profile()
    units = tailor.tailor(prof, job.requirements)
    jobs.save_units(job_id, units)
    return [u.model_dump() for u in units]


@app.post("/api/jobs/{job_id}/refine")
def refine_job(job_id: int, body: RefineIn) -> dict:
    """Ask for a change in chat: apply the proposed edits to the saved units and return the reply."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    if not job.units:
        raise HTTPException(400, "tailor the job before refining")
    profile = load_profile() or Profile()
    result = refine.refine(job.units, job.requirements, profile, body.request, body.history)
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
        jobs.save_units(job_id, units)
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
def set_unit(job_id: int, body: UnitIn) -> dict:
    """Set one unit's text by hand (also used for undo) and re-run the fact-guard on it."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    unit = next((u for u in job.units if u.id == body.unit_id), None)
    if unit is None:
        raise HTTPException(404, "unit not found")
    profile = load_profile() or Profile()
    unit.text = body.text
    unit.unverified = guard.unverified_facts(body.text, guard.fact_sources(profile))
    jobs.save_units(job_id, job.units)
    return unit.model_dump()


@app.post("/api/jobs/{job_id}/finalize")
def finalize_job(job_id: int):
    """Build the .docx from the job's saved tailored units and return it."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    if not job.units:
        raise HTTPException(400, "tailor the job before finalizing")
    basics = (load_profile() or Profile()).basics
    out = finalize.build_docx(job.units, basics, settings.data_dir / f"resume-{job_id}.docx")
    return FileResponse(
        out,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"resume-{job_id}.docx",
    )


@app.get("/api/jobs/{job_id}/echo")
def echo_job(job_id: int) -> list[str]:
    """Words the saved tailored resume echoes from the job posting."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    text = "\n".join(u.text for u in job.units)
    return echo.echo_check(text, job.raw_jd)


@app.get("/api/companies/{name}/research")
def company_research_route(name: str) -> dict:
    return research.research_for(name).model_dump()


@app.post("/api/jobs/{job_id}/interview")
def interview_job(job_id: int) -> dict:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    return interview.interview_prep(job, load_profile() or Profile()).model_dump()


@app.get("/api/graph")
def get_graph() -> dict[str, list[dict]]:
    g = graph.build_graph(jobs.all_scored())
    return {"best_at": graph.best_at(g), "gaps": graph.gaps(g), "learn_next": graph.learn_next(g)}


@app.get("/api/upskill")
def get_upskill() -> dict:
    return upskill.upskill_plan(jobs.all_scored())


@app.get("/api/profile")
def get_profile() -> dict:
    return (load_profile() or Profile()).model_dump()


@app.post("/api/profile")
def put_profile(body: Profile) -> dict:
    save_profile(body)
    return body.model_dump()


@app.post("/api/profile/import")
def import_profile(body: ImportIn) -> dict:
    """Parse a pasted text/Markdown resume into the Profile, save it and return it."""
    if not body.text.strip():
        raise HTTPException(400, "resume text required")
    profile = extract.extract_profile(body.text)
    save_profile(profile)
    return profile.model_dump()


@app.post("/api/workgraph/import")
def import_workgraph(body: WorkImportIn) -> dict:
    """Extract work items from a pasted AI chat, ingest them into the work graph and return its summary."""
    if not body.text.strip():
        raise HTTPException(400, "chat text required")
    source = body.source.strip() or "chat"
    g = workgraph.load()
    items = workextract.extract_work(body.text, source)
    workextract.ingest_work(g, items, source)
    workgraph.save(g)
    return workgraph.summary(g)


@app.get("/api/workgraph")
def get_workgraph() -> dict:
    g = workgraph.load()
    return {"summary": workgraph.summary(g), "works": workgraph.works(g)}


@app.get("/api/workgraph/questions")
def get_workgraph_questions() -> list[dict]:
    """The gap questions: one per missing fact kind for each work."""
    return workquestions.gap_questions(workgraph.load())


@app.post("/api/workgraph/answer")
def answer_workgraph(body: WorkAnswerIn) -> dict:
    """Save an answer as a fact on the work; the graph is written only if the answer is valid."""
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "answer text required")
    g = workgraph.load()
    try:
        workquestions.apply_answer(g, body.work_id, body.kind, text)
    except ValueError as err:
        raise HTTPException(400, str(err))
    workgraph.save(g)
    return workgraph.summary(g)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True), name="web")
