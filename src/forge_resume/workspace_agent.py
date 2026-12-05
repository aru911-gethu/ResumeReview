"""The job agent (UC-14): one press prepares a role as far as a machine may, then stops for the owner.

It walks the job page's own next step (`workspace_fit.next_step`) and does only machine steps:
pull requirements out of the JD (AI), suggest the fit, start a draft from a master résumé, tailor it (AI),
check every AI line (numbers and facts, deterministic), render a candidate PDF. It stops at the owner's
checkpoints and says exactly what is waiting:

1. confirm the requirements          (owner: what the JD asks for)
2. accept or correct the fit         (owner: how each requirement is covered)
3. review the suggested lines        (owner: which wording goes on the résumé)
4. approve the PDF, record applying  (owner: release and application)

It never confirms, never selects a line, never releases, never records an application, never changes a stage,
never approves a fact. Every run is logged as an `agent_run` record (steps, model call IDs, the checkpoint).
With AI off it still runs: AI steps are skipped with their reason and the offline paths are used.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, ConfigDict

from . import workspace_career as career
from . import workspace_fit as fit
from . import workspace_store as store
from . import workspace_tailor as tailor

RUN = "agent_run"
MAX_STEPS = 8
GATES = {
    "confirm_jd": "Confirm the requirements the agent pulled out of the JD.",
    "paste_requirements": "AI is off or could not read the JD: add the requirements, then confirm them.",
    "confirm_fit": "Accept or correct the suggested fit for each requirement.",
    "add_master": "Add a master résumé so the agent can start a draft.",
    "review_lines": "Review the suggested lines: pick the wording you want, then press Continue.",
    "approve_pdf": "Check the rendered PDF and approve it.",
    "render_blocked": "The PDF could not be rendered; see the reason.",
    "record_application": "Apply on the employer site, then record it here.",
    "resolve_stale": "Something the role depends on changed; review it.",
    "prepare_interview": "You were shortlisted: build your interview pack.",
    "stopped": "You stopped the agent.",
    "done": "Nothing left for the agent to do.",
}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunIn(_Body):
    lines_reviewed: bool = False          # the owner's "Continue" after reviewing the suggested lines
    master_id: str | None = None


class AcceptIn(_Body):
    pass


# --- helpers ------------------------------------------------------------------------------------------


def _ai_on(owner: int) -> bool:
    from . import workspace_ai
    return workspace_ai.ai_state(owner) == "enabled"


def _pick_master(owner: int, role: dict, wanted: str | None) -> str | None:
    if wanted:
        store.get(owner, "master_resume", wanted)
        return wanted
    prepared = (role["data"].get("prepare") or {}).get("master_id")
    if prepared:
        return prepared
    masters = store.list_records(owner, "master_resume")
    return masters[0]["id"] if masters else None


def _critic(owner: int, resume_id: str) -> dict:
    """Deterministic check of every AI line before the owner sees it: a number not in the original line or a
    cited fact, or a cited fact that is no longer usable, marks the line. Nothing is removed or selected."""
    resume = store.get(owner, career.RESUME, resume_id)
    flagged = checked = 0

    def transform(data: dict) -> dict:
        nonlocal flagged, checked
        for section in data["sections"]:
            for alt in section.get("alternatives") or []:
                if alt.get("origin") not in ("ai", "ai_answer") or "critic" in alt:
                    continue
                facts = [store.get(owner, career.EVIDENCE, f) for f in alt.get("fact_ids") or []
                         if _exists(owner, f)]
                reasons = []
                loose = tailor.ungrounded_numbers(alt["text"], section["original_text"], facts)
                if loose:
                    reasons.append(f"numbers not in your line or a cited fact: {', '.join(loose)}")
                if any(not career.evidence_use(e)["usable"] for e in facts):
                    reasons.append("cites a fact that is rejected, revoked or disputed")
                if not alt.get("fact_ids"):
                    reasons.append("cites no fact")
                alt["critic"] = {"passed": not reasons, "reasons": reasons}
                checked += 1
                flagged += bool(reasons)
        return data

    store.mutate(owner, career.RESUME, resume_id, resume["revision"], transform)
    return {"checked": checked, "flagged": flagged}


def _exists(owner: int, evidence_id: str) -> bool:
    try:
        store.get(owner, career.EVIDENCE, evidence_id)
        return True
    except store.DomainError:
        return False


def _fingerprint(space: dict) -> list:
    """What a repeat press compares: the role revision and each draft's revision and candidate."""
    return [space["opportunity"]["revision"],
            [[d["id"], d["revision"], (d.get("candidate") or {}).get("id")] for d in space["drafts"]]]


# --- the agent ---------------------------------------------------------------------------------------


def run_agent(owner: int, actor: int, opportunity_id: str, body: RunIn | None = None) -> tuple[dict, bool]:
    """Do every machine step for one role until an owner checkpoint. Returns (run, created).
    A repeat press at the same checkpoint with nothing changed returns the last run (no new work)."""
    from . import llm

    body = body or RunIn()
    store.get(owner, career.OPPORTUNITY, opportunity_id)
    runs = [r for r in store.list_records(owner, RUN) if r["data"]["opportunity_id"] == opportunity_id]
    last = runs[0] if runs else None
    start = fit.job_workspace(owner, opportunity_id)
    if (last and not body.lines_reviewed and last["data"]["state"] == "waiting_for_owner"
            and last["data"].get("fingerprint") == _fingerprint(start)):
        return last, False

    steps: list[dict] = []
    gate = None
    ai = _ai_on(owner)

    def step(name: str, outcome: str, detail: str = "", call_id: str | None = None):
        steps.append({"name": name, "outcome": outcome, "detail": detail[:300], "model_call_id": call_id,
                      "at": store.now()})

    reviewed = body.lines_reviewed
    for _ in range(MAX_STEPS):
        space = fit.job_workspace(owner, opportunity_id)
        role = store.get(owner, career.OPPORTUNITY, opportunity_id)
        code = space["next_step"]["code"]
        current = next((d for d in space["drafts"] if d["current"]), None)

        if code == "confirm_jd":
            if role["data"].get("proposed_requirements"):
                gate = "confirm_jd"
                break
            if not ai:
                step("extract_requirements", "skipped", "AI is off")
                gate = "paste_requirements"
                break
            try:
                found = tailor.extract_requirements(role["data"]["jd"]["text"])
                call_id = llm.last_call_id()
            except llm.EgressBlocked as error:
                step("extract_requirements", "blocked", error.code)
                gate = "paste_requirements"
                break
            found = [{"index": i, "text": r["text"], "quote": r["quote"], "kind": r["kind"]} for i, r in enumerate(found)]
            store.mutate(owner, career.OPPORTUNITY, opportunity_id, role["revision"],
                         lambda d: {**d, "proposed_requirements": found})
            step("extract_requirements", "done", f"{len(found)} requirements proposed", call_id)
            gate = "confirm_jd"
            break

        if code == "assess_fit":
            producer = "model" if ai else "offline"
            try:
                fit.propose_matches(owner, opportunity_id, producer)
                step("propose_fit", "done", f"suggested with {producer}", llm.last_call_id() if ai else None)
            except llm.EgressBlocked as error:
                fit.propose_matches(owner, opportunity_id, "offline")
                step("propose_fit", "done", f"AI blocked ({error.code}); keyword overlap used")
            gate = "confirm_fit"
            break

        if code == "create_draft":
            master_id = _pick_master(owner, role, body.master_id)
            if master_id is None:
                gate = "add_master"
                break
            record, created = tailor.create_from_master(owner, opportunity_id, master_id, None)
            step("create_draft", "done" if created else "reused", record["id"])
            continue

        if code in ("render_pdf", "review_draft") and current:
            resume = store.get(owner, career.RESUME, current["id"])
            tailored = any(r.get("purpose") == "tailor" for r in resume["data"].get("ai_runs") or [])
            if not tailored and not reviewed:
                if ai:
                    try:
                        out = tailor.tailor(owner, current["id"])
                        step("tailor", "done", f"{out['proposed']} lines proposed ({out['fit_basis']} fit)",
                             llm.last_call_id())
                        result = _critic(owner, current["id"])
                        step("check_lines", "done", f"{result['checked']} AI lines checked, {result['flagged']} flagged")
                    except (llm.EgressBlocked, llm.ReplyTruncated) as error:
                        step("tailor", "blocked", getattr(error, "code", "model_reply_truncated"))
                else:
                    step("tailor", "skipped", "AI is off")
                gate = "review_lines"
                break
            if code == "review_draft":
                gate = "review_lines"
                break
            try:                                  # tried even when the service looks down: the real reason is logged
                resume = store.get(owner, career.RESUME, current["id"])
                candidate = career._create_candidate(owner, current["id"], resume["revision"])
                step("render_pdf", "done", candidate["id"])
                continue
            except store.DomainError as error:
                step("render_pdf", "blocked", str(error.detail))
            gate = "render_blocked"
            break

        gate = {"approve_pdf": "approve_pdf", "record_application": "record_application",
                "resolve_stale": "resolve_stale", "prepare_interview": "prepare_interview",
                "none": "done"}.get(code, code)
        break
    else:
        gate = gate or "done"

    final = fit.job_workspace(owner, opportunity_id)
    data = {"opportunity_id": opportunity_id, "actor": actor, "started_at": steps[0]["at"] if steps else store.now(),
            "finished_at": store.now(), "state": "done" if gate == "done" else "waiting_for_owner",
            "ai": ai, "steps": steps,
            "gate": {"code": gate, "message": GATES.get(gate, final["next_step"]["reason"]),
                     "href": final["next_step"]["href"]},
            "fingerprint": _fingerprint(final)}
    return store.create(owner, RUN, data), True


def accept_fit(owner: int, actor: int, opportunity_id: str, expected) -> dict:
    """The owner's one-click "accept the suggested fit": proposals become the owner's matches. A supporting
    suggestion keeps its candidate facts; anything else is saved as `unknown`, never as a claim."""
    role = store.get(owner, career.OPPORTUNITY, opportunity_id)
    proposals = role["data"].get("match_proposals") or {}
    confirmation = (role["data"].get("confirmation") or {}).get("confirmation_id")
    if not proposals or proposals.get("confirmation_id") != confirmation:
        raise store.DomainError(409, "no current fit suggestions to accept")
    matches = []
    for item in proposals["items"]:
        supporting = item["classification"] in career.SUPPORTING and item["candidate_fact_ids"]
        matches.append(career.MatchIn(
            requirement_index=item["requirement_index"],
            fact_ids=item["candidate_fact_ids"] if supporting else [],
            classification=item["classification"] if supporting else "unknown",
            reason=(item.get("reason") or "accepted suggestion")[:5000] or "accepted suggestion",
            gap_type=item.get("gap_type") or "unknown"))
    return career._set_matches(owner, actor, opportunity_id, expected, career.MatchesIn(matches=matches))


def stop_run(owner: int, run_id: str) -> dict:
    run = store.get(owner, RUN, run_id)
    return store.mutate(owner, RUN, run_id, run["revision"],
                        lambda d: {**d, "state": "stopped", "gate": {"code": "stopped", "message": GATES["stopped"],
                                                                     "href": d["gate"].get("href")}})


def latest_run(owner: int, opportunity_id: str) -> dict | None:
    return next((r for r in store.list_records(owner, RUN) if r["data"]["opportunity_id"] == opportunity_id), None)


def waiting(owner: int) -> list[dict]:
    """The newest run per role that is waiting for the owner (for Today)."""
    seen, out = set(), []
    for run in store.list_records(owner, RUN):
        oid = run["data"]["opportunity_id"]
        if oid in seen:
            continue
        seen.add(oid)
        if run["data"]["state"] == "waiting_for_owner":
            out.append(run)
    return out


# --- routes ---------------------------------------------------------------------------------------------


def build_router(current_user) -> APIRouter:
    router = APIRouter(prefix="/api/workspace")
    errors = career._domain_errors
    if_match_header = Header(default=None, alias="If-Match")

    @router.post("/opportunities/{opportunity_id}/agent", status_code=201)
    @errors
    def post_run(opportunity_id: str, response: Response, body: RunIn | None = None,
                 user=Depends(current_user)) -> dict:
        run, created = run_agent(user.id, user.id, opportunity_id, body)
        if not created:
            response.status_code = 200
        return {**run, "created": created}

    @router.get("/opportunities/{opportunity_id}/agent")
    @errors
    def get_run(opportunity_id: str, user=Depends(current_user)) -> dict | None:
        store.get(user.id, career.OPPORTUNITY, opportunity_id)
        return latest_run(user.id, opportunity_id)

    @router.post("/opportunities/{opportunity_id}/fit/accept")
    @errors
    def post_accept(opportunity_id: str, response: Response, if_match: str | None = if_match_header,
                    user=Depends(current_user)) -> dict:
        record = accept_fit(user.id, user.id, opportunity_id, if_match)
        return career._etag(response, career._opportunity_view(user.id, record))

    @router.post("/agent-runs/{run_id}/stop")
    @errors
    def post_stop(run_id: str, user=Depends(current_user)) -> dict:
        return stop_run(user.id, run_id)

    return router
