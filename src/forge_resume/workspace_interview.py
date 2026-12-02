"""Interview pack (UC-12 S3.2): questions from the PDF that was sent and the JD confirmation it was built for.

* The pack binds to the application's released package. Line text comes from the release `document`; the facts
  a line cites come from the draft's revision at the released `resume_revision`, never the live draft. The
  requirements and matches are those of the confirmation the package names, even after the JD is confirmed again.
* The template producer makes no model call. A talking point is the title and first sentence of a usable fact,
  with its ID; a gap question has none. No score and no hiring prediction. Nothing here changes an application.
* The same inputs return the current pack; a new pack supersedes the older ones of its application.
"""
from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict

from . import workspace_career as career
from . import workspace_store as store
from . import workspace_tailor as tailor

PACK, ATTEMPT = "interview_pack", "interview_attempt"
PACK_STAGES = frozenset({"shortlisted", "interviewing"})
GROUPS = ("role", "resume_line", "gap", "behavioural", "company")
MAX_ROLE, MAX_LINES, MAX_GAPS = 10, 6, 5
GAP_CLASSES = frozenset({"none", "adjacent"})
GAP_TYPES = frozenset({"real-experience", "conceptual-knowledge"})
NO_FACT = "No fact of yours covers this."
MODEL_FALLBACK = "the model producer is not available yet; the pack was built from templates"
JD_RECONFIRMED = "the JD was confirmed again after this PDF"
FACT_CHANGED = "a cited fact changed"
BEHAVIOURAL = (
    "Tell me about a time you disagreed with a stakeholder. What did you do?",
    "Tell me about a project that slipped. How did you handle it?",
    "Tell me about a decision you made without all the data you wanted.",
    "Tell me about a time you persuaded people who did not report to you.",
    "Tell me about a mistake you made and what you changed afterwards.",
)
QUESTIONS_TO_ASK = (
    "What would success in this role look like after six months?",
    "What is the biggest challenge the team faces right now?",
    "How does the team decide what to work on next?",
    "Who would I work with most closely, and how?",
    "What are the next steps in the process?",
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PackIn(_Body):
    producer: Literal["template", "model"] = "template"
    force: bool = False


def _clause(text: str) -> str:
    """Requirement text inside a sentence: one line, no closing stop, lower-case first word unless an acronym."""
    text = " ".join(text.split()).rstrip(" .;:")
    return text[:1].lower() + text[1:] if text[:2] != text[:2].upper() else text


def _first_sentence(text: str) -> str:
    line = next((row.strip() for row in (text or "").splitlines() if row.strip()), "")
    return _SENTENCE_END.split(line, maxsplit=1)[0][:300]


def _point(evidence: dict) -> dict:
    data = evidence["data"]
    title = " ".join(((data.get("fact") or {}).get("title") or "").split())
    sentence = _first_sentence((data.get("source") or {}).get("text", ""))
    text = sentence if title and sentence.startswith(title) else ": ".join(p for p in (title, sentence) if p)
    return {"text": text, "fact_ids": [evidence["id"]]}


def _fact_revisions(owner: int, fact_ids) -> list[list]:
    rows = []
    for fact_id in sorted(set(fact_ids)):
        try:
            rows.append([fact_id, store.get(owner, career.EVIDENCE, fact_id)["revision"]])
        except store.DomainError:
            rows.append([fact_id, None])
    return rows


def _usable_facts(owner: int, fact_ids) -> dict[str, dict]:
    facts = {}
    for fact_id in set(fact_ids):
        try:
            evidence = store.get(owner, career.EVIDENCE, fact_id)
        except store.DomainError:
            continue
        if career.evidence_use(evidence)["usable"]:
            facts[fact_id] = evidence
    return facts


def _sent_confirmation(role: dict | None, confirmation_id: str | None) -> tuple[list[dict], list[dict]]:
    """Requirements and matches of the confirmation the package was built for (UC-12 spec gap 3)."""
    data = (role or {}).get("data") or {}
    confirmations = [*(data.get("confirmations") or []), data.get("confirmation") or {}]
    confirmation = next((c for c in confirmations if c.get("confirmation_id") == confirmation_id), {})
    if confirmation_id and data.get("matches_confirmation_id") == confirmation_id:
        matches = data.get("matches") or []
    else:
        matches = next((h["matches"] for h in reversed(data.get("match_history") or [])
                        if h.get("confirmation_id") == confirmation_id), [])
    return confirmation.get("requirements") or [], matches


def _released_lines(owner: int, release: dict) -> list[tuple[dict, list[str]]]:
    """Each released section with the facts it cited at the released revision (UC-12 spec gap 2)."""
    rdata = release["data"]
    try:
        past = next((e["data"] for e in store.history(owner, career.RESUME, rdata["resume_id"])
                     if e["revision"] == rdata["resume_revision"]), {})
    except store.DomainError:
        past = {}
    cited = {s["id"]: list(s.get("fact_ids") or []) for s in past.get("sections") or []}
    return [(s, cited.get(s["id"], [])) for s in rdata["document"]["sections"]]


def _question(group: str, text: str, *, requirement_index: int | None = None, section_id: str | None = None,
              fact_ids: list[str] | None = None, talking_points: list[dict] | None = None,
              note: str | None = None) -> dict:
    return {"group": group, "text": text,
            "basis": {"requirement_index": requirement_index, "section_id": section_id, "fact_ids": fact_ids or []},
            "talking_points": talking_points or [], "note": note}


def _template_questions(requirements: list[dict], matches: dict[int, dict],
                        lines: list[tuple[dict, list[str]]], facts: dict[str, dict]) -> list[dict]:
    def usable(ids) -> list[str]:
        return [fact_id for fact_id in dict.fromkeys(ids) if fact_id in facts]

    questions = []
    ranked = [r for kind in ("must", "nice") for r in requirements if r.get("kind", "other") == kind]
    for requirement in ranked[:MAX_ROLE]:
        ids = usable((matches.get(requirement["index"]) or {}).get("fact_ids") or [])
        questions.append(_question("role", f"Tell me about a time you {_clause(requirement['text'])}.",
                                   requirement_index=requirement["index"], fact_ids=ids,
                                   talking_points=[_point(facts[i]) for i in ids]))
    numbered = [(s, ids, n) for s, ids in lines if ids and (n := tailor._NUMBER.search(s["selected_text"] or ""))]
    for section, cited, number in numbered[:MAX_LINES]:
        ids = usable(cited)
        line = " ".join(section["selected_text"].split()).rstrip(" .")
        questions.append(_question(
            "resume_line", f"Walk me through this line: {line}. What did you do, and how was "
                           f"{number.group(0).rstrip('.,')} measured?",
            section_id=section["id"], fact_ids=ids, talking_points=[_point(facts[i]) for i in ids]))
    gaps = [r for r in requirements if (m := matches.get(r["index"]))
            and (m.get("classification") in GAP_CLASSES or m.get("gap_type") in GAP_TYPES)]
    for requirement in gaps[:MAX_GAPS]:
        text = f"This role asks for {_clause(requirement['text'])}. How would you approach it?"
        questions.append(_question("gap", text, requirement_index=requirement["index"], note=NO_FACT))
    questions += [_question("behavioural", text) for text in BEHAVIOURAL]
    return [{"id": f"q{n}", **q} for n, q in enumerate(questions, start=1)]


def current_pack(owner: int, application_id: str) -> dict | None:
    return next((p for p in store.list_records(owner, PACK)
                 if p["data"]["application_id"] == application_id and p["data"]["state"] == "current"), None)


def build_pack(owner: int, actor: int, application_id: str, producer: str = "template",
               force: bool = False) -> tuple[dict, bool]:
    # The model producer lands in UC-12 S3.3; until then a model request is served by the template
    # producer, stored as such (UC-12 spec gap 7), so no model call is ever made here.
    fallback_reason = MODEL_FALLBACK if producer == "model" else None
    with store.transaction():
        application = store.get(owner, career.APPLICATION, application_id)
        if application["data"]["stage"] not in PACK_STAGES:
            raise store.DomainError(409, "an interview pack needs an application at shortlisted or interviewing")
        package = application["data"]["package"]
        try:
            release = store.get(owner, career.RELEASE, package["release_id"])
        except store.DomainError:
            raise store.DomainError(409, "released package is no longer available") from None
        binding = package["opportunity"]
        try:
            role = store.get(owner, career.OPPORTUNITY, binding["id"])
        except store.DomainError:
            role = None
        confirmation_id = binding.get("confirmation_id")
        requirements, matches = _sent_confirmation(role, confirmation_id)
        lines = _released_lines(owner, release)
        cited = [i for m in matches for i in m.get("fact_ids") or []] + [i for _, ids in lines for i in ids]
        revisions = _fact_revisions(owner, cited)
        input_sha = career._canonical_sha({"release_id": release["id"], "confirmation_id": confirmation_id,
                                           "producer": "template", "facts": revisions})
        existing = current_pack(owner, application_id)
        if existing and existing["data"]["input_sha256"] == input_sha and not force:
            return existing, False
        questions = _template_questions(requirements, {m["requirement_index"]: m for m in matches}, lines,
                                        _usable_facts(owner, cited))
        pack = store.create(owner, PACK, {
            "application_id": application_id, "release_id": release["id"],
            "pdf_sha256": release["data"]["pdf_sha256"],
            "opportunity": {"id": binding["id"], "confirmation_id": confirmation_id},
            "producer": "template", "fallback_reason": fallback_reason, "state": "current",
            "input_sha256": input_sha, "fact_revisions": revisions, "created_at": store.now(), "actor": actor,
            "model_call_id": None, "fact_ids_sent": [], "questions": questions,
            "questions_to_ask": list(QUESTIONS_TO_ASK), "company_notes": None})

        def supersede(data: dict) -> dict:
            return {**data, "state": "superseded", "superseded_by": pack["id"], "superseded_at": store.now()}

        older = [p for p in store.list_records(owner, PACK) if p["id"] != pack["id"]
                 and p["data"]["application_id"] == application_id and p["data"]["state"] == "current"]
        for old in older:
            store.mutate(owner, PACK, old["id"], old["revision"], supersede)
        return pack, True


def pack_view(owner: int, pack: dict) -> dict:
    data = pack["data"]
    try:
        reasons = career._release_problems(owner, store.get(owner, career.RELEASE, data["release_id"]))
    except store.DomainError:
        reasons = ["released package is no longer available"]
    if _fact_revisions(owner, [row[0] for row in data["fact_revisions"]]) != data["fact_revisions"]:
        reasons.append(FACT_CHANGED)
    try:
        role = store.get(owner, career.OPPORTUNITY, data["opportunity"]["id"])
    except store.DomainError:
        role = None                                   # the release reasons already say "opportunity missing"
    confirmed = (role["data"].get("confirmation") or {}).get("confirmation_id") if role else None
    if role and confirmed != data["opportunity"]["confirmation_id"]:
        reasons.append(JD_RECONFIRMED)
    return {**pack, "stale_reasons": reasons}


def build_router(current_user) -> APIRouter:
    router = APIRouter(prefix="/api/workspace")
    errors = career._domain_errors

    @router.post("/applications/{application_id}/interview-pack", status_code=201)
    @errors
    def create_pack(application_id: str, response: Response, body: PackIn | None = None,
                    user=Depends(current_user)) -> dict:
        body = body or PackIn()
        pack, created = build_pack(user.id, user.id, application_id, body.producer, body.force)
        if not created:
            response.status_code = 200
        return {**career._etag(response, pack_view(user.id, pack)), "created": created}

    @router.get("/applications/{application_id}/interview-pack")
    @errors
    def read_current_pack(application_id: str, response: Response, user=Depends(current_user)) -> dict:
        store.get(user.id, career.APPLICATION, application_id)
        pack = current_pack(user.id, application_id)
        if pack is None:
            raise store.DomainError(404, "no interview pack yet")
        return career._etag(response, pack_view(user.id, pack))

    @router.get("/interview-packs/{pack_id}")
    @errors
    def read_pack(pack_id: str, response: Response, user=Depends(current_user)) -> dict:
        return career._etag(response, pack_view(user.id, store.get(user.id, PACK, pack_id)))

    return router
