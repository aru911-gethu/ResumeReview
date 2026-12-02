"""Career evidence, opportunities, resumes and applications under /api/workspace.

Approval is a user assertion, never independent verification. Release gate (decision D-12, 2026-12-01,
replacing the exact-approved-wording rule): picking a line is the owner's approval of that wording.
Kept original text is the owner's own résumé wording. A changed line must cite at least one usable fact
(auto-linked when none is given), every number in it must appear in the original line or a cited fact, and
no cited fact may be rejected, revoked, disputed, missing or in conflict. A changed heading must be a
standard label. The draft title is a private label (it is never printed). Drafts stay freely editable.
"""
from __future__ import annotations

import functools
import hashlib
import importlib
import json
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import workspace_store as store
from . import workspace_discovery as discovery
from .config import settings

EVIDENCE, OPPORTUNITY, RESUME = "evidence", "opportunity", "resume"
CANDIDATE, RELEASE, APPLICATION = "resume_candidate", "resume_release", "application"

LENSES = {"technical-program-manager", "technical-product-manager"}
PROVISIONAL_LENSES = {"forward-deployed-engineer", "fde"}
SUPPORTING = {"direct", "partial", "adjacent"}
RELEASABLE_DECISIONS = {"keep", "accept", "edit", "reject"}
UNCHANGED_DECISIONS = {"keep", "reject"}
BLOCKED_EVIDENCE = frozenset({"rejected", "revoked", "disputed"})
EVIDENCE_TRANSITIONS = {
    "staged": {"approve", "reject", "dispute"},
    "needs_clarification": {"approve", "reject", "dispute"},
    "disputed": {"approve", "reject", "revoke"},
    "approved": {"revoke", "dispute"},
    "rejected": set(),
    "revoked": set(),
}
DECISION_STATUS = {"approve": "approved", "reject": "rejected", "revoke": "revoked", "dispute": "disputed"}
FACT_FIELDS = ("official_title", "period", "contribution", "mechanism", "outcome", "metric_context")
SECTION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_TEXT = 200_000
HISTORY_LIMIT = 50
STRUCTURAL_HEADINGS = {
    "", "summary", "professional summary", "experience", "professional experience", "work experience",
    "employment history", "education", "skills", "technical skills", "core competencies", "certifications",
    "projects", "publications", "awards", "languages", "volunteering", "contact",
}
STRUCTURAL_TITLES = {"resume", "résumé", "curriculum vitae", "cv"}
SERVER_SECTION_KEYS = frozenset({"alternatives", "legacy", "needs_resolution", "kind", "original_heading",
                                 "fact_link", "open_questions"})


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceIn(_Body):
    title: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    official_title: str | None = Field(default=None, max_length=500)
    period: str | None = Field(default=None, max_length=200)
    contribution: str | None = Field(default=None, max_length=5000)
    mechanism: str | None = Field(default=None, max_length=5000)
    outcome: str | None = Field(default=None, max_length=5000)
    metric_context: str | None = Field(default=None, max_length=5000)
    public_wording: str | None = Field(default=None, max_length=5000)
    publication: Literal["private", "public"] = "private"
    skill_ids: list[str] = Field(default_factory=list, max_length=100)


class EvidenceDecisionIn(_Body):
    decision: Literal["approve", "reject", "revoke", "dispute"]
    public_wording: str | None = Field(default=None, max_length=5000)


class RequirementIn(_Body):
    text: str = Field(min_length=1, max_length=2000)
    quote: str | None = Field(default=None, max_length=5000)
    kind: Literal["must", "nice", "other"] = "other"
    skill_ids: list[str] = Field(default_factory=list, max_length=50)


class OpportunityIn(_Body):
    title: str = Field(min_length=1, max_length=500)
    company: str = Field(min_length=1, max_length=500)
    jd: str = Field(min_length=1, max_length=MAX_TEXT)
    url: str | None = Field(default=None, max_length=2000)
    lens: str
    requirements: list[RequirementIn] = Field(default_factory=list, max_length=200)
    discovery_raw_listing_id: str | None = Field(default=None, max_length=64)
    discovery_version: int | None = Field(default=None, ge=1)
    discovery_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ConfirmIn(_Body):
    requirements: list[RequirementIn] = Field(min_length=1, max_length=200)


class MatchIn(_Body):
    requirement_index: int = Field(ge=0)
    fact_ids: list[str] = Field(default_factory=list, max_length=50)
    classification: Literal["direct", "partial", "adjacent", "none", "unknown"]
    reason: str = Field(min_length=1, max_length=5000)
    gap_type: Literal["none", "missing-evidence", "wording", "conceptual-knowledge",
                      "real-experience", "constraint", "unknown"]


class MatchesIn(_Body):
    matches: list[MatchIn] = Field(max_length=500)


class SectionIn(_Body):
    id: str
    heading: str = Field(max_length=200)
    original_text: str = Field(max_length=10_000)
    selected_text: str | None = Field(default=None, max_length=10_000)
    fact_ids: list[str] = Field(default_factory=list, max_length=50)


class ResumeIn(_Body):
    opportunity_id: str
    title: str = Field(min_length=1, max_length=200)
    sections: list[SectionIn] = Field(min_length=1, max_length=200)


class SectionPatch(_Body):
    id: str
    heading: str = Field(max_length=200)
    original_text: str = Field(max_length=10_000)
    selected_text: str = Field(max_length=10_000)
    fact_ids: list[str] = Field(default_factory=list, max_length=50)
    decision: Literal["keep", "accept", "edit", "reject", "defer"]
    confirm_fact_link: bool = False     # the owner states that the sent fact_ids support this line


class ResumePatch(_Body):
    sections: list[SectionPatch] = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=200)


class HistoricalSection(SectionPatch):
    # The creation revision stores decision None; a restore keeps it undecided rather than guessing.
    decision: Literal["keep", "accept", "edit", "reject", "defer"] | None


class RestoreIn(_Body):
    target_revision: int = Field(strict=True, ge=1)


class CandidateIn(_Body):
    pass


class ReleaseIn(_Body):
    candidate_id: str


Stage = Literal["prepared", "applied", "shortlisted", "interviewing", "rejected", "offer", "withdrawn"]


class ApplicationIn(_Body):
    opportunity_id: str
    resume_id: str
    release_id: str | None = None
    stage: Stage
    notes: str | None = Field(default=None, max_length=10_000)
    confirm_applied: bool = False


class ApplicationPatch(_Body):
    stage: Stage
    notes: str | None = Field(default=None, max_length=10_000)
    confirm_applied: bool = False


def _require_applied_confirmation(stage: str, confirmed: bool, history: list[dict] | None = None) -> None:
    if stage in {"applied", "shortlisted", "interviewing", "rejected", "offer"}:
        prior = bool(history and any(entry.get("applied_confirmed_by_user") is True for entry in history))
        if not confirmed and not prior:
            raise store.DomainError(422, "post-application stage requires confirm_applied: true or a previously confirmed applied entry")


def _domain_errors(handler):
    @functools.wraps(handler)
    def wrapper(*args, **kwargs):
        try:
            return handler(*args, **kwargs)
        except store.DomainError as error:
            raise HTTPException(error.status, error.detail) from None
    return wrapper


def _blocked(status: int, message: str, reasons: list[dict]) -> HTTPException:
    return HTTPException(status, {"message": message, "reasons": reasons})


def _etag(response: Response, record: dict) -> dict:
    response.headers["ETag"] = f'"{record["revision"]}"'
    return record


def _canonical_sha(value) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _renderer():
    return importlib.import_module("forge_resume.workspace_render")


def _render_module():
    try:
        return _renderer()
    except ImportError:
        raise store.DomainError(503, "renderer_unavailable: candidate PDF and release are blocked") from None


# --- evidence -------------------------------------------------------------------------------


def _norm(value: str | None) -> str:
    return " ".join((value or "").split()).casefold()


def _fact_conflicts(owner: int, evidence_id: str | None, fact: dict) -> list[str]:
    """Same work title with a different official title or period is a material conflict."""
    conflicts = []
    for other in store.list_records(owner, EVIDENCE):
        if other["id"] == evidence_id or other["data"]["status"] in {"rejected", "revoked"}:
            continue
        theirs = other["data"]["fact"]
        if _norm(theirs["title"]) != _norm(fact["title"]):
            continue
        for field in ("official_title", "period"):
            if theirs.get(field) and fact.get(field) and _norm(theirs[field]) != _norm(fact[field]):
                conflicts.append(other["id"])
                break
    return conflicts


def _create_evidence(owner: int, body: EvidenceIn, extra: dict | None = None) -> dict:
    """Create staged evidence. `extra` adds keys such as migration provenance (UC-02); it never sets status."""
    text = body.text
    source_sha = store.content_hash(text)
    fact = {"title": body.title, **{field: getattr(body, field) for field in FACT_FIELDS},
            "proposed_public_wording": body.public_wording, "skill_ids": list(body.skill_ids)}
    data = {
        "source": {"id": uuid.uuid4().hex, "sha256": source_sha, "text": text, "label": body.title,
                   "media_type": "text/plain", "line_count": len(text.splitlines()) or 1,
                   "imported_at": store.now(), "immutable": True},
        "source_sha256": source_sha,
        "fact": fact,
        "fact_sha256": _canonical_sha({"fact": fact, "source_sha256": source_sha}),
        "status": "staged",
        "basis": "user_assertion",
        "independently_verified": False,
        "processing": "local_only",
        "publication": body.publication,
        "public_wording_approved": False,
        "approved_public_wording": None,
        "approval": None,
        "decisions": [],
        "conflicts_at_import": [],
    }
    for key, value in (extra or {}).items():
        if key in data:
            raise ValueError(f"extra key {key!r} would overwrite evidence field")
        data[key] = value
    with store.transaction():
        if body.skill_ids:
            from . import workspace_skills

            fact.update(workspace_skills.fact_skills(owner, owner, body.skill_ids))
            data["fact_sha256"] = _canonical_sha({"fact": fact, "source_sha256": source_sha})
        data["conflicts_at_import"] = _fact_conflicts(owner, None, fact)
        return store.create(owner, EVIDENCE, data)


def _decide_evidence(owner: int, actor: int, evidence_id: str, expected, body: EvidenceDecisionIn) -> dict:
    expected_revision = store.require_version(expected)

    def transform(data: dict) -> dict:
        if body.decision not in EVIDENCE_TRANSITIONS[data["status"]]:
            raise store.DomainError(409, f"cannot {body.decision} evidence in status {data['status']}")
        if body.public_wording is not None:
            if body.decision != "approve":
                raise store.DomainError(422, "public_wording can only be approved with decision approve")
            if not body.public_wording.strip():
                raise store.DomainError(422, "public_wording must not be blank")
            if data["publication"] != "public":
                raise store.DomainError(422, "private evidence cannot have approved public wording")
        entry = {"decision": body.decision, "actor": actor, "at": store.now(),
                 "based_on_revision": expected_revision, "fact_sha256": data["fact_sha256"],
                 "public_wording": body.public_wording}
        if body.decision == "approve":
            data["approval"] = {"approval_id": uuid.uuid4().hex, **entry, "basis": "user_assertion",
                                "independently_verified": False}
            data["approved_public_wording"] = body.public_wording
            data["public_wording_approved"] = body.public_wording is not None
        else:
            data["approval"] = None
            data["approved_public_wording"] = None
            data["public_wording_approved"] = False
        data["status"] = DECISION_STATUS[body.decision]
        data["decisions"].append(entry)
        return data

    return store.mutate(owner, EVIDENCE, evidence_id, expected_revision, transform)


def _fact_ref(evidence: dict) -> dict:
    return {"evidence_id": evidence["id"], "revision": evidence["revision"],
            "approval_id": evidence["data"]["approval"]["approval_id"],
            "fact_sha256": evidence["data"]["fact_sha256"]}


def evidence_use(evidence: dict) -> dict:
    """The single rule for whether a fact may support a draft line, a match or a release."""
    status = evidence["data"]["status"]
    if status in BLOCKED_EVIDENCE:
        return {"usable": False, "confirmed": False, "status": status, "reason": f"evidence is {status}"}
    return {"usable": True, "confirmed": status == "approved", "status": status, "reason": None}


def _cited_ref(evidence: dict) -> dict:
    """A reference to a usable fact. Approved: today's exact four keys. Unconfirmed: plus its status."""
    data = evidence["data"]
    if data["status"] == "approved":
        return _fact_ref(evidence)
    return {"evidence_id": evidence["id"], "revision": evidence["revision"], "approval_id": None,
            "fact_sha256": data["fact_sha256"], "status": data["status"]}


def _approved_evidence(owner: int, evidence_id: str) -> dict:
    evidence = store.get(owner, EVIDENCE, evidence_id)
    if evidence["data"]["status"] != "approved":
        raise store.DomainError(409, f"evidence {evidence_id} is {evidence['data']['status']}, not approved")
    return evidence


def _match_evidence(owner: int, evidence_id: str) -> dict:
    """A fact for a fit match. Owner decision O2 (UC-09 S1.3): approved only unless the setting allows more."""
    if not settings.allow_unconfirmed_facts_in_fit:
        return _approved_evidence(owner, evidence_id)            # today's rule, today's 409
    evidence = store.get(owner, EVIDENCE, evidence_id)
    use = evidence_use(evidence)
    if not use["usable"]:
        raise store.DomainError(409, f"evidence {evidence_id} is {use['status']}, not usable")
    return evidence


def _ref_problem(owner: int, ref: dict) -> str | None:
    try:
        evidence = store.get(owner, EVIDENCE, ref["evidence_id"])
    except store.DomainError:
        return "evidence missing"
    data = evidence["data"]
    recorded = ref.get("status", "approved")      # a reference without the key was recorded as approved
    if recorded == "approved":
        if data["status"] != "approved":
            return f"evidence now {data['status']}"
        if (evidence["revision"] != ref["revision"] or data["approval"]["approval_id"] != ref["approval_id"]
                or data["fact_sha256"] != ref["fact_sha256"]):
            return "evidence approval changed since it was used"
        return None
    # Recorded while unconfirmed: a later approval is fine; a rejection, revocation, dispute or edit is not.
    if data["status"] in BLOCKED_EVIDENCE:
        return f"evidence now {data['status']}"
    if data["fact_sha256"] != ref["fact_sha256"]:
        return "evidence text changed since it was used"
    return None


# --- opportunities --------------------------------------------------------------------------


def _check_lens(lens: str) -> str:
    if lens in PROVISIONAL_LENSES:
        raise store.DomainError(422, "FDE lens is provisional and display-only; it is not selectable")
    if lens not in LENSES:
        raise store.DomainError(422, "unknown lens")
    return lens


def _requirements(owner: int, jd: str, requirements: list[RequirementIn]) -> list[dict]:
    from . import workspace_skills

    result = []
    for index, requirement in enumerate(requirements):
        if not requirement.text.strip():
            raise store.DomainError(422, f"requirement {index} text is blank")
        if requirement.quote is not None and requirement.quote not in jd:
            raise store.DomainError(422, f"requirement {index} quote is not an exact excerpt of the JD")
        result.append({"index": index, "text": requirement.text, "quote": requirement.quote,
                       "kind": requirement.kind,
                       "skill_ids": workspace_skills.require_ids(owner, requirement.skill_ids)})
    return result


def _create_opportunity(owner: int, body: OpportunityIn) -> dict:
    lens = _check_lens(body.lens)
    with store.transaction():
        origin = None
        compensation = None
        supplied = (body.discovery_raw_listing_id, body.discovery_version, body.discovery_sha256)
        if any(value is not None for value in supplied):
            if not all(value is not None for value in supplied):
                raise store.DomainError(422, "discovery listing ID, version and sha256 are required together")
            raw = store.get(owner, discovery.RAW, body.discovery_raw_listing_id)
            data = raw["data"]
            if (body.discovery_version != data["version"]
                    or body.discovery_sha256 != store.content_hash(data["raw"])):
                raise store.DomainError(409, "discovery listing changed; reload its current version")
            if (body.jd != data["raw"] or body.title != data["fields"]["title"]
                    or body.company != data["fields"]["employer"]
                    or body.url != data["fields"]["apply_url"]):
                raise store.DomainError(422, "discovery listing fields differ from the selected version")
            blocked = discovery.evaluation_block(owner, raw["id"], data)
            if blocked:
                raise store.DomainError(409, blocked)
            origin = {"raw_listing_id": raw["id"], "source_id": data["source_id"],
                      "version": data["version"], "sha256": body.discovery_sha256,
                      "raw_revision": raw["revision"], "fields_sha256": _canonical_sha(data["fields"]),
                      "fields_snapshot": data["fields"]}
            if data["fields"].get("salary"):
                compensation = {**data["fields"]["salary"], "basis": "employer_listed", "note": None}
        return store.create(owner, OPPORTUNITY, {
            "title": body.title, "company": body.company, "lens": lens,
            "url": body.url, "url_fetched": False,
            "discovery_origin": origin,
            "compensation": compensation,
            "jd":{"text": body.jd, "sha256": store.content_hash(body.jd), "received_at": store.now(),
                   "untrusted": True, "immutable": True},
            "status": "unconfirmed",
            "proposed_requirements": _requirements(owner, body.jd, body.requirements),
            "requirements": [],
            "confirmation": None,
            "confirmations": [],
            "matches": [],
            "matches_confirmation_id": None,
            "match_history": [],
        })

def _confirm_opportunity(owner: int, actor: int, opportunity_id: str, expected, body: ConfirmIn) -> dict:
    def transform(data: dict) -> dict:
        if problem := _discovery_origin_problem(owner, data.get("discovery_origin")):
            raise store.DomainError(409, f"discovery listing must be rechecked before JD confirmation: {problem}")
        requirements = _requirements(owner, data["jd"]["text"], body.requirements)
        confirmation = {"confirmation_id": uuid.uuid4().hex, "number": len(data["confirmations"]) + 1,
                        "actor": actor, "at": store.now(), "jd_sha256": data["jd"]["sha256"],
                        "lens": data["lens"], "requirements": requirements}
        if data["matches"]:
            data["match_history"].append({"confirmation_id": data["matches_confirmation_id"],
                                          "matches": data["matches"], "superseded_at": store.now()})
        data["confirmations"].append(confirmation)
        data.update(confirmation=confirmation, requirements=requirements, status="confirmed",
                    matches=[], matches_confirmation_id=None)
        data.pop("match_proposals", None)            # proposals belong to one confirmation (UC-09 S1.3)
        return data

    return store.mutate(owner, OPPORTUNITY, opportunity_id, expected, transform)


def _set_matches(owner: int, actor: int, opportunity_id: str, expected, body: MatchesIn) -> dict:
    def transform(data: dict) -> dict:
        if problem := _discovery_origin_problem(owner, data.get("discovery_origin")):
            raise store.DomainError(409, f"discovery listing must be rechecked before matching: {problem}")
        if data["confirmation"] is None:
            raise store.DomainError(409, "confirm the JD requirements before matching")
        seen = set()
        items = []
        for match in body.matches:
            if match.requirement_index >= len(data["requirements"]):
                raise store.DomainError(422, f"requirement_index {match.requirement_index} out of range")
            if match.requirement_index in seen:
                raise store.DomainError(422, f"duplicate requirement_index {match.requirement_index}")
            seen.add(match.requirement_index)
            if match.classification in SUPPORTING and not match.fact_ids:
                raise store.DomainError(422, f"{match.classification} match needs approved fact_ids")
            if match.classification not in SUPPORTING and match.fact_ids:
                raise store.DomainError(422, f"{match.classification} match cannot cite facts")
            refs = [_cited_ref(_match_evidence(owner, fact_id)) for fact_id in dict.fromkeys(match.fact_ids)]
            items.append({**match.model_dump(), "fact_revisions": refs, "actor": actor, "at": store.now(),
                          "basis": "user_classified; not machine-verified semantics"})
        data["matches"] = items
        data["matches_confirmation_id"] = data["confirmation"]["confirmation_id"]
        return data

    return store.mutate(owner, OPPORTUNITY, opportunity_id, expected, transform)


def _discovery_origin_problem(owner: int, origin: dict | None) -> str | None:
    """A saved Discovery copy is a snapshot; later checks can invalidate future packages."""
    if not origin:
        return None
    try:
        current = store.get(owner, discovery.RAW, origin["raw_listing_id"])
    except store.DomainError:
        return "discovery listing no longer available; review its source"
    data = current["data"]
    if (data["source_id"] != origin["source_id"] or data["version"] != origin["version"]
            or store.content_hash(data["raw"]) != origin["sha256"]
            or (origin.get("fields_sha256") and _canonical_sha(data["fields"]) != origin["fields_sha256"])):
        return "discovery listing changed since the JD was saved; review and confirm a current role"
    return discovery.evaluation_block(owner, current["id"], data)


def _opportunity_view(owner: int, record: dict) -> dict:
    data = record["data"]
    issues = []
    if problem := _discovery_origin_problem(owner, data.get("discovery_origin")):
        issues.append({"code": "discovery_listing_stale", "message": problem})
    for match in data["matches"]:
        for ref in match["fact_revisions"]:
            problem = _ref_problem(owner, ref)
            if problem:
                issues.append({"code": "match_evidence_stale", "requirement_index": match["requirement_index"],
                               "evidence_id": ref["evidence_id"], "message": problem})
    data["issues"] = issues
    if data["confirmation"] is not None and issues:
        data["status"] = "stale"
    return record


# --- resumes --------------------------------------------------------------------------------


def _check_fact_ids(owner: int, fact_ids: list[str]) -> list[str]:
    for fact_id in fact_ids:
        store.get(owner, EVIDENCE, fact_id)
    return list(dict.fromkeys(fact_ids))


def _create_resume(owner: int, body: ResumeIn) -> dict:
    with store.transaction():
        opportunity = store.get(owner, OPPORTUNITY, body.opportunity_id)
        confirmation = opportunity["data"]["confirmation"]
        if confirmation is None:
            raise store.DomainError(409, "confirm the opportunity JD before creating a resume")
        if problem := _discovery_origin_problem(owner, opportunity["data"].get("discovery_origin")):
            raise store.DomainError(409, f"discovery listing must be rechecked before a new resume: {problem}")
        ids = [section.id for section in body.sections]
        if len(set(ids)) != len(ids):
            raise store.DomainError(422, "section ids must be unique")
        sections = []
        for section in body.sections:
            if not SECTION_ID.fullmatch(section.id):
                raise store.DomainError(422, f"invalid section id {section.id!r}")
            sections.append({"id": section.id, "heading": section.heading, "original_heading": section.heading,
                             "original_text": section.original_text,
                             "selected_text": section.original_text,
                             "fact_ids": _check_fact_ids(owner, section.fact_ids),
                             "decision": None})
        return store.create(owner, RESUME, {
            "title": body.title,
            "opportunity": {"id": opportunity["id"], "confirmation_id": confirmation["confirmation_id"],
                            "jd_sha256": confirmation["jd_sha256"], "lens": confirmation["lens"]},
            "sections": sections,
            "quality": "unevaluated",
            "release": None,
            "releases": [],
        })


def _checked_sections(owner: int, existing: list[dict], proposed: list[SectionPatch]) -> list[dict]:
    from . import workspace_tailor as tailor

    current = {section["id"]: section for section in existing}
    if [section.id for section in proposed] != [section["id"] for section in existing]:
        raise store.DomainError(422, "sections must keep the original ids and order")
    sections = []
    facts = None
    for patch in proposed:
        original = current[patch.id]
        if patch.original_text != original["original_text"]:
            raise store.DomainError(422, f"section {patch.id} original_text is immutable")
        if patch.decision in UNCHANGED_DECISIONS and patch.selected_text != original["original_text"]:
            raise store.DomainError(422, f"section {patch.id} {patch.decision} must select the original text")
        fact_ids = _check_fact_ids(owner, patch.fact_ids)
        changed = patch.selected_text != original["original_text"]
        fact_link = None
        if fact_ids:
            # Sending the stored IDs back unchanged keeps an automatic link automatic; only an explicit
            # confirmation (or a different set of IDs) makes it the owner's link.
            echoed = (fact_ids == original.get("fact_ids") and patch.selected_text == original["selected_text"])
            fact_link = original.get("fact_link", "owner") if echoed and not patch.confirm_fact_link else "owner"
        elif changed and patch.decision in {"accept", "edit"}:
            # D-12: a picked line is linked to the facts it rests on; the gate still checks its numbers.
            facts = facts if facts is not None else store.list_records(owner, EVIDENCE)
            fact_ids = tailor.link_facts(owner, patch.selected_text, facts=facts)
            fact_link = "auto" if fact_ids else None
        section = {"id": patch.id, "heading": patch.heading,
                   "original_text": original["original_text"],
                   "selected_text": patch.selected_text,
                   "fact_ids": fact_ids,
                   "decision": patch.decision}
        if fact_link:
            section["fact_link"] = fact_link
        # Migrated drafts (UC-01) carry stored alternatives and legacy provenance; a PATCH keeps them.
        for key in ("alternatives", "legacy", "kind", "original_heading", "open_questions"):
            if key in original:
                section[key] = original[key]
        if "needs_resolution" in original:
            # A sent decision resolves it; a restore to an undecided revision (decision None) keeps it open.
            section["needs_resolution"] = False if patch.decision is not None else original["needs_resolution"]
        sections.append(section)
    return sections


def _patch_resume(owner: int, resume_id: str, expected, body: ResumePatch) -> dict:
    def transform(data: dict) -> dict:
        data["sections"] = _checked_sections(owner, data["sections"], body.sections)
        if body.title is not None:
            data["title"] = body.title
        data["quality"] = "unevaluated"
        return data

    return store.mutate(owner, RESUME, resume_id, expected, transform)


def _editable(data: dict) -> dict:
    return {"title": data.get("title"), "sections": data.get("sections")}


def _restorable(owner: int, current: dict, past: dict) -> tuple[dict | None, str | None]:
    """Validate a past revision's title/sections against the current draft as a PATCH would."""
    title = past.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 200:
        return None, "historical title is not a valid document title"
    try:
        # Server-managed keys (stored alternatives, provenance, line kind) are not part of what a PATCH sends.
        proposed = [HistoricalSection.model_validate({k: v for k, v in section.items() if k not in SERVER_SECTION_KEYS}
                                                     if isinstance(section, dict) else section)
                    for section in past.get("sections") or []]
    except ValidationError:
        return None, "historical sections do not match the current section format"
    if not proposed:
        return None, "historical revision has no sections"
    try:
        sections = _checked_sections(owner, current["sections"], proposed)
    except store.DomainError as error:
        if error.status == 404:
            return None, "historical revision cites evidence that is not available to you"
        return None, f"historical revision is not restorable: {error.detail}"
    for section, old in zip(sections, past["sections"]):
        # The past link was not the owner's; restoring its text does not confirm it.
        if section["fact_ids"] and old.get("fact_link") == "auto" and section["fact_ids"] == old.get("fact_ids"):
            section["fact_link"] = "auto"
    if title == current["title"] and sections == current["sections"]:
        return None, "matches the current draft"
    return {"title": title, "sections": sections}, None


def _resume_history(owner: int, resume_id: str, limit: int) -> dict:
    with store.transaction():
        resume = store.get(owner, RESUME, resume_id)
        entries = store.history(owner, RESUME, resume_id)
        return _history_page(owner, resume, entries, limit)


def _history_page(owner: int, resume: dict, entries: list[dict], limit: int) -> dict:
    restored = {entry["to_revision"]: entry["from_revision"] for entry in resume["data"].get("restorations", [])}
    previous: dict | None = None
    views = []
    for entry in entries:
        data = entry["data"]
        if entry["revision"] in restored:
            change = "restored"
        elif previous is None:
            change = "created"
        elif _editable(previous) == _editable(data):
            change = "release_recorded" if len(data.get("releases", [])) > len(previous.get("releases", [])) else "metadata"
        else:
            change = "edited"
        views.append((entry, change))
        previous = data
    page = []
    for entry, change in reversed(views[-limit:]):
        data = entry["data"]
        is_current = entry["revision"] == resume["revision"]
        blocked = "this is the current revision" if is_current else _restorable(owner, resume["data"], data)[1]
        page.append({
            "revision": entry["revision"], "created_at": entry["created_at"], "change": change,
            "restored_from_revision": restored.get(entry["revision"]), "is_current": is_current,
            "restorable": blocked is None, "restore_blocked_reason": blocked,
            "title": data.get("title"),
            "sections": [{field: section.get(field) for field in
                          ("id", "heading", "original_text", "selected_text", "fact_ids", "decision")}
                         for section in data.get("sections") or [] if isinstance(section, dict)],
        })
    return {"resume_id": resume["id"], "current_revision": resume["revision"], "order": "newest_first",
            "total": len(views), "limit": limit, "truncated": len(views) > limit, "revisions": page}


def _restore_resume(owner: int, resume_id: str, expected, body: RestoreIn) -> dict:
    current_revision = store.require_version(expected)

    def transform(data: dict) -> dict:
        if body.target_revision >= current_revision:
            raise store.DomainError(422, "target_revision must be an earlier revision of this resume")
        past = next((entry["data"] for entry in store.history(owner, RESUME, resume_id)
                     if entry["revision"] == body.target_revision), None)
        if past is None:
            raise store.DomainError(404, "revision not found")
        restored, problem = _restorable(owner, data, past)
        if restored is None:
            raise store.DomainError(409, f"revision {body.target_revision} cannot be restored: {problem}")
        data.update(restored)
        data["quality"] = "unevaluated"
        data.setdefault("restorations", []).append(
            {"from_revision": body.target_revision, "to_revision": current_revision + 1, "at": store.now()})
        return data

    return store.mutate(owner, RESUME, resume_id, expected, transform)


def _document(data: dict) -> dict:
    return {"title": data["title"],
            "sections": [{"id": s["id"], "heading": s["heading"], "selected_text": s["selected_text"]}
                         for s in data["sections"]]}


def _reason(code: str, message: str, **where) -> dict:
    return {"code": code, "message": message, **where}


def _readiness(owner: int, resume: dict) -> dict:
    data = resume["data"]
    reasons: list[dict] = []
    binding = data["opportunity"]
    try:
        opportunity = store.get(owner, OPPORTUNITY, binding["id"])
        confirmation = opportunity["data"]["confirmation"]
        if confirmation is None or confirmation["confirmation_id"] != binding["confirmation_id"]:
            reasons.append(_reason("opportunity_changed",
                                   "the JD confirmation changed; create a resume for the current confirmation"))
        if problem := _discovery_origin_problem(owner, opportunity["data"].get("discovery_origin")):
            reasons.append(_reason("discovery_listing_stale", problem))
    except store.DomainError:
        reasons.append(_reason("opportunity_missing", "the bound opportunity no longer exists"))
    from . import workspace_tailor as tailor

    refs: dict[str, dict] = {}
    unconfirmed: set[str] = set()
    for section in data["sections"]:
        where = {"section_id": section["id"]}
        if section["decision"] is None:
            reasons.append(_reason("undecided", "choose keep, accept, edit or reject", **where))
        elif section["decision"] not in RELEASABLE_DECISIONS:
            reasons.append(_reason("deferred", "deferred sections block release", **where))
        if not section["selected_text"].strip():
            reasons.append(_reason("empty_section", "selected text is empty", **where))
        cited = []
        for fact_id in section["fact_ids"]:
            try:
                evidence = store.get(owner, EVIDENCE, fact_id)
            except store.DomainError:
                reasons.append(_reason("evidence_missing", "cited evidence no longer exists", fact_id=fact_id, **where))
                continue
            status = evidence["data"]["status"]
            if not evidence_use(evidence)["usable"]:
                reasons.append(_reason("evidence_not_approved", f"cited evidence is {status}",
                                       fact_id=fact_id, **where))
                continue
            if status == "approved":
                conflicts = _fact_conflicts(owner, fact_id, evidence["data"]["fact"])
                if conflicts:
                    reasons.append(_reason("evidence_conflict", "cited evidence conflicts on official title or period",
                                           fact_id=fact_id, conflicts=conflicts, **where))
            else:
                unconfirmed.add(fact_id)
            refs[fact_id] = _cited_ref(evidence)
            cited.append(evidence)
        changed_heading = section["heading"] != section.get("original_heading", section["heading"])
        if changed_heading and section["heading"].strip().casefold() not in STRUCTURAL_HEADINGS:
            reasons.append(_reason("unsupported_heading",
                                   "a changed heading must be a standard section label (Experience, Skills, ...)",
                                   **where))
        if section["selected_text"] == section["original_text"]:
            continue  # your own résumé wording
        if not cited:
            reasons.append(_reason("no_supporting_fact",
                                   "this changed line is not linked to any of your facts; link one, or answer the "
                                   "line's question so it becomes a fact", **where))
            continue
        missing = tailor.ungrounded_numbers(section["selected_text"], section["original_text"], cited)
        if missing:
            reasons.append(_reason("ungrounded_number",
                                   f"number(s) {', '.join(missing)} are not in the original line or a linked fact",
                                   numbers=missing, **where))
    notes = [{"code": "auto_linked_fact", "section_id": s["id"], "fact_ids": s["fact_ids"],
              "message": "linked to these facts by word overlap; check that they support this line"}
             for s in data["sections"]
             if s.get("fact_link") == "auto" and s["selected_text"] != s["original_text"]]
    release_blockers = ([_reason("evidence_unconfirmed", "confirm this fact before release", fact_id=fact_id)
                         for fact_id in sorted(unconfirmed)]
                        if settings.require_confirmed_facts_for_release else [])
    return {"ready": not reasons, "reasons": reasons, "fact_refs": list(refs.values()),
            "unconfirmed_fact_ids": sorted(unconfirmed), "notes": notes, "release_blockers": release_blockers,
            "quality": data["quality"], "semantic_verification": "not performed",
            "content_sha256": _canonical_sha(_document(data))}


def _release_problems(owner: int, release: dict) -> list[str]:
    problems = []
    for ref in release["data"]["fact_refs"]:
        problem = _ref_problem(owner, ref)
        if problem:
            problems.append(f"{ref['evidence_id']}: {problem}")
    binding = release["data"]["opportunity"]
    try:
        opportunity = store.get(owner, OPPORTUNITY, binding["id"])
        confirmation = opportunity["data"]["confirmation"]
        if confirmation is None or confirmation["confirmation_id"] != binding["confirmation_id"]:
            problems.append("opportunity JD confirmation superseded")
        if problem := _discovery_origin_problem(owner, opportunity["data"].get("discovery_origin")):
            problems.append(problem)
    except store.DomainError:
        problems.append("opportunity missing")
    return problems


def _candidate_view(candidate: dict, resume: dict) -> dict:
    data = candidate["data"]
    manifest = data["manifest"]
    released_ids = {entry["candidate_id"] for entry in resume["data"]["releases"]}
    current = (data["resume_revision"] == resume["revision"]
               and data["content_sha256"] == _canonical_sha(_document(resume["data"])))
    validated = manifest.get("state") == "validated"
    validation = manifest.get("validation") or {}
    verified = {"text_parity", "min_font_px", "embedded_fonts", "overflow", "hidden"}
    checks = [{"name": name, "passed": (validation.get("state") == "passed" if name in verified else None),
               "detail": value} for name, value in validation.items() if name != "state"]
    view = {"id": candidate["id"], "created_at": candidate["created_at"],
            "resume_revision": data["resume_revision"], "page_count": manifest.get("pages"),
            "label": "Candidate, not approved",
            "manifest": {"validated": validated, "page_count": manifest.get("pages"),
                         "pdf_sha256": manifest.get("pdf_sha256"),
                         "checks": checks}}
    if candidate["id"] in released_ids:
        view.update(status="released", label="Released")
    elif not validated:
        view.update(status="blocked", blocked_reason="renderer did not validate this candidate")
    elif not current:
        view.update(status="blocked", blocked_reason="stale: resume changed after this candidate was rendered")
    else:
        view["status"] = "validated"
    return view


def _resume_view(owner: int, resume: dict) -> dict:
    readiness = _readiness(owner, resume)
    data = resume["data"]
    candidates = [c for c in store.list_records(owner, CANDIDATE) if c["data"]["resume_id"] == resume["id"]]
    data["candidates"] = [_candidate_view(c, resume) for c in candidates]
    data["gate"] = {"ready": readiness["ready"], "reasons": readiness["reasons"],
                    "unconfirmed_fact_ids": readiness["unconfirmed_fact_ids"]}
    data["review_notes"] = readiness["notes"]                 # beside gate, never inside it (C3)
    data["release_blockers"] = readiness["release_blockers"]
    data["issues"] = readiness["reasons"]
    for entry in data["releases"]:
        try:
            entry["stale_reasons"] = _release_problems(owner, store.get(owner, RELEASE, entry["release_id"]))
        except store.DomainError:
            entry["stale_reasons"] = ["release record missing"]
    return resume


def _create_candidate(owner: int, resume_id: str, expected) -> dict:
    revision = store.require_version(expected)
    resume = store.get(owner, RESUME, resume_id)
    if resume["revision"] != revision:
        raise store.DomainError(412, f"revision conflict; current revision is {resume['revision']}")
    readiness = _readiness(owner, resume)
    if not readiness["ready"]:
        raise _blocked(409, "release checks block a candidate render", readiness["reasons"])
    document = _document(resume["data"])
    renderer = _render_module()
    if not hasattr(renderer, "render_candidate"):
        raise store.DomainError(503, "renderer_unavailable: candidate PDF and release are blocked")
    manifest = renderer.render_candidate(owner, resume_id, revision, document)
    renderer_sha = renderer.canonical_sha256(document)
    if (manifest.get("state") != "validated" or manifest.get("owner") != owner
            or manifest.get("resume_id") != resume_id or manifest.get("revision") != revision
            or manifest.get("content_sha256") != renderer_sha or not manifest.get("pdf_sha256")):
        raise store.DomainError(502, "renderer manifest does not match the exact resume revision")
    with store.transaction():
        current = store.get(owner, RESUME, resume_id)
        if current["revision"] != revision:
            raise store.DomainError(412, "resume changed while rendering; render again")
        recheck = _readiness(owner, current)
        if not recheck["ready"] or recheck["fact_refs"] != readiness["fact_refs"]:
            raise _blocked(409, "dependencies changed while rendering; render again", recheck["reasons"])
        return store.create(owner, CANDIDATE, {
            "resume_id": resume_id, "resume_revision": revision, "document": document,
            "content_sha256": _canonical_sha(document), "renderer_content_sha256": renderer_sha,
            "manifest": manifest, "state": "candidate"})


def _release(owner: int, actor: int, resume_id: str, expected, body: ReleaseIn) -> dict:
    revision = store.require_version(expected)
    renderer = _render_module()
    candidate = store.get(owner, CANDIDATE, body.candidate_id)
    cdata, manifest = candidate["data"], candidate["data"]["manifest"]
    if cdata["resume_id"] != resume_id:
        raise store.DomainError(404, "record not found")
    pdf_sha = manifest.get("pdf_sha256")
    pdf = renderer.read_artifact(owner, pdf_sha) if pdf_sha else b""
    if not pdf_sha or hashlib.sha256(pdf).hexdigest() != pdf_sha or len(pdf) != manifest.get("bytes"):
        raise store.DomainError(409, "artifact bytes do not match the candidate hash")
    with store.transaction():
        resume = store.get(owner, RESUME, resume_id)
        if resume["revision"] != revision:
            raise store.DomainError(412, f"revision conflict; current revision is {resume['revision']}")
        if store.get(owner, CANDIDATE, candidate["id"])["data"] != cdata:
            raise store.DomainError(409, "candidate changed; reload")
        if any(entry["candidate_id"] == candidate["id"] for entry in resume["data"]["releases"]):
            raise store.DomainError(409, "candidate already released")
        document = _document(resume["data"])
        if (cdata["resume_revision"] != revision or cdata["content_sha256"] != _canonical_sha(document)
                or manifest.get("content_sha256") != renderer.canonical_sha256(document)):
            raise store.DomainError(409, "candidate is stale for the current resume revision")
        if (manifest.get("state") != "validated" or manifest.get("owner") != owner
                or manifest.get("resume_id") != resume_id or manifest.get("revision") != revision):
            raise store.DomainError(409, "candidate is not a validated render of this revision")
        for other in store.list_records(owner, RELEASE):
            if other["data"]["pdf_sha256"] == pdf_sha and other["data"]["content_sha256"] != cdata["content_sha256"]:
                raise store.DomainError(409, "artifact hash already released for different content")
        readiness = _readiness(owner, resume)
        if not readiness["ready"]:
            raise _blocked(409, "release blocked", readiness["reasons"])
        if readiness["release_blockers"]:
            raise _blocked(409, "confirm the facts this PDF relies on before release", readiness["release_blockers"])
        opportunity = store.get(owner, OPPORTUNITY, resume["data"]["opportunity"]["id"])
        released_at = store.now()
        release = store.create(owner, RELEASE, {
            "resume_id": resume_id, "resume_revision": revision, "candidate_id": candidate["id"],
            "document": document, "content_sha256": cdata["content_sha256"], "pdf_sha256": pdf_sha,
            "bytes": len(pdf), "manifest": manifest, "fact_refs": readiness["fact_refs"],
            "opportunity": {**resume["data"]["opportunity"], "revision": opportunity["revision"],
                            "title": opportunity["data"]["title"], "company": opportunity["data"]["company"],
                            "url": opportunity["data"]["url"]},
            "released_at": released_at, "released_by": actor, "state": "released", "immutable": True})
        summary = {"release_id": release["id"], "candidate_id": candidate["id"], "released_at": released_at,
                   "resume_revision": revision, "pdf_sha256": pdf_sha}

        def link(data: dict) -> dict:
            data["releases"].append(summary)
            data["release"] = summary
            return data

        store.mutate(owner, RESUME, resume_id, revision, link)
        return release


def _linked_release(owner: int, resume: dict, release_id: str | None) -> dict:
    if release_id is None:
        if resume["data"]["release"] is None:
            raise store.DomainError(409, "no released package; release a validated candidate first")
        release_id = resume["data"]["release"]["release_id"]
    if not any(entry["release_id"] == release_id for entry in resume["data"]["releases"]):
        raise store.DomainError(404, "record not found")
    return store.get(owner, RELEASE, release_id)


# --- applications ---------------------------------------------------------------------------


def _history_entry(actor: int, stage: str, notes: str | None, confirmed: bool) -> dict:
    return {"stage": stage, "notes": notes, "actor": actor, "at": store.now(), "source": "explicit_user_action",
            "applied_confirmed_by_user": True if confirmed and stage in {"applied", "shortlisted", "interviewing", "rejected", "offer"} else None}


def _create_application(owner: int, actor: int, body: ApplicationIn) -> dict:
    with store.transaction():
        opportunity = store.get(owner, OPPORTUNITY, body.opportunity_id)
        resume = store.get(owner, RESUME, body.resume_id)
        release = _linked_release(owner, resume, body.release_id)
        rdata = release["data"]
        if body.stage == "prepared" and release["id"] != resume["data"]["release"]["release_id"]:
            raise store.DomainError(409, "preparation requires the latest released package")
        if rdata["opportunity"]["id"] != opportunity["id"]:
            raise store.DomainError(422, "released resume belongs to a different opportunity")
        problems = _release_problems(owner, release)
        if problems and body.stage == "prepared":
            raise _blocked(409, "released package is stale; recheck before preparing an application",
                           [_reason("release_stale", problem) for problem in problems])
        _require_applied_confirmation(body.stage, body.confirm_applied)
        entry = {**_history_entry(actor, body.stage, body.notes, body.confirm_applied),
                 "package_issues_at_recording": problems}
        return store.create(owner, APPLICATION, {
            "package": {"opportunity_id": opportunity["id"], "opportunity": rdata["opportunity"],
                        "resume_id": resume["id"], "release_id": release["id"],
                        "resume_revision": rdata["resume_revision"], "pdf_sha256": rdata["pdf_sha256"],
                        "content_sha256": rdata["content_sha256"], "fact_refs": rdata["fact_refs"],
                        "immutable": True},
            "stage": body.stage,
            "notes": body.notes,
            "package_issues_at_recording": problems,
            "history": [entry],
        })


def _application_view(owner: int, record: dict) -> dict:
    try:
        release = store.get(owner, RELEASE, record["data"]["package"]["release_id"])
        problems = _release_problems(owner, release)
    except store.DomainError:
        problems = ["released package is no longer available"]
    record["data"]["current_package_issues"] = problems
    return record


def _patch_application(owner: int, actor: int, application_id: str, expected, body: ApplicationPatch) -> dict:
    def transform(data: dict) -> dict:
        _require_applied_confirmation(body.stage, body.confirm_applied, data["history"])
        if body.stage == "prepared":
            if any(entry.get("applied_confirmed_by_user") is True for entry in data["history"]):
                raise store.DomainError(409, "a confirmed application cannot return to preparation")
            resume = store.get(owner, RESUME, data["package"]["resume_id"])
            if data["package"]["release_id"] != resume["data"]["release"]["release_id"]:
                raise store.DomainError(409, "preparation requires the latest released package")
        release = store.get(owner, RELEASE, data["package"]["release_id"])
        problems = _release_problems(owner, release)
        if problems and body.stage == "prepared":
            raise _blocked(409, "released package is stale; recheck before preparing an application",
                           [_reason("release_stale", problem) for problem in problems])
        data["stage"] = body.stage
        if body.notes is not None:
            data["notes"] = body.notes
        data["history"].append({**_history_entry(actor, body.stage, body.notes, body.confirm_applied),
                                "package_issues_at_recording": problems})
        return data

    return store.mutate(owner, APPLICATION, application_id, expected, transform)


# --- router ---------------------------------------------------------------------------------


def _pdf_response(pdf: bytes, candidate: bool, headers: dict, *, attachment: bool = False) -> Response:
    base = _render_module().inline_headers(candidate)
    if candidate and attachment:
        base["Content-Disposition"] = 'attachment; filename="candidate-not-approved.pdf"'
    return Response(pdf, media_type="application/pdf", headers={**base, **headers})


def build_router(current_user) -> APIRouter:
    router = APIRouter(prefix="/api/workspace")
    if_match_header = Header(default=None, alias="If-Match")

    @router.get("/evidence")
    @_domain_errors
    def list_evidence(user=Depends(current_user)) -> list[dict]:
        return store.list_records(user.id, EVIDENCE)

    @router.post("/evidence", status_code=201)
    @_domain_errors
    def create_evidence(body: EvidenceIn, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, _create_evidence(user.id, body))

    @router.get("/evidence/{evidence_id}")
    @_domain_errors
    def get_evidence(evidence_id: str, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, store.get(user.id, EVIDENCE, evidence_id))

    @router.post("/evidence/{evidence_id}/decision")
    @_domain_errors
    def decide_evidence(evidence_id: str, body: EvidenceDecisionIn, response: Response,
                        if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        return _etag(response, _decide_evidence(user.id, user.id, evidence_id, if_match, body))

    @router.get("/opportunities")
    @_domain_errors
    def list_opportunities(user=Depends(current_user)) -> list[dict]:
        return [_opportunity_view(user.id, r) for r in store.list_records(user.id, OPPORTUNITY)]

    @router.post("/opportunities", status_code=201)
    @_domain_errors
    def create_opportunity(body: OpportunityIn, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, _opportunity_view(user.id, _create_opportunity(user.id, body)))

    @router.get("/opportunities/{opportunity_id}")
    @_domain_errors
    def get_opportunity(opportunity_id: str, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, _opportunity_view(user.id, store.get(user.id, OPPORTUNITY, opportunity_id)))

    @router.post("/opportunities/{opportunity_id}/confirm")
    @_domain_errors
    def confirm_opportunity(opportunity_id: str, body: ConfirmIn, response: Response,
                            if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        record = _confirm_opportunity(user.id, user.id, opportunity_id, if_match, body)
        return _etag(response, _opportunity_view(user.id, record))

    @router.post("/opportunities/{opportunity_id}/matches")
    @_domain_errors
    def set_matches(opportunity_id: str, body: MatchesIn, response: Response,
                    if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        record = _set_matches(user.id, user.id, opportunity_id, if_match, body)
        return _etag(response, _opportunity_view(user.id, record))

    @router.get("/resumes")
    @_domain_errors
    def list_resumes(user=Depends(current_user)) -> list[dict]:
        return [_resume_view(user.id, r) for r in store.list_records(user.id, RESUME)]

    @router.get("/masters")
    @_domain_errors
    def list_masters(user=Depends(current_user)) -> list[dict]:
        """Master résumés brought over from proofcv (UC-04); a new draft can start from one."""
        return store.list_records(user.id, "master_resume")

    @router.post("/resumes", status_code=201)
    @_domain_errors
    def create_resume(body: ResumeIn, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, _resume_view(user.id, _create_resume(user.id, body)))

    @router.get("/resumes/{resume_id}")
    @_domain_errors
    def get_resume(resume_id: str, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, _resume_view(user.id, store.get(user.id, RESUME, resume_id)))

    @router.patch("/resumes/{resume_id}")
    @_domain_errors
    def patch_resume(resume_id: str, body: ResumePatch, response: Response,
                     if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        return _etag(response, _resume_view(user.id, _patch_resume(user.id, resume_id, if_match, body)))

    @router.get("/resumes/{resume_id}/history")
    @_domain_errors
    def resume_history(resume_id: str, limit: int = Query(default=HISTORY_LIMIT, ge=1, le=HISTORY_LIMIT),
                       user=Depends(current_user)) -> dict:
        return _resume_history(user.id, resume_id, limit)

    @router.post("/resumes/{resume_id}/restore")
    @_domain_errors
    def restore_resume(resume_id: str, body: RestoreIn, response: Response,
                       if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        return _etag(response, _resume_view(user.id, _restore_resume(user.id, resume_id, if_match, body)))

    @router.get("/resumes/{resume_id}/readiness")
    @_domain_errors
    def resume_readiness(resume_id: str, user=Depends(current_user)) -> dict:
        return _readiness(user.id, store.get(user.id, RESUME, resume_id))

    @router.post("/resumes/{resume_id}/candidate", status_code=201)
    @_domain_errors
    def create_candidate(resume_id: str, body: CandidateIn, if_match: str | None = if_match_header,
                         user=Depends(current_user)) -> dict:
        return _create_candidate(user.id, resume_id, if_match)

    @router.get("/resumes/{resume_id}/candidate/{candidate_id}")
    @_domain_errors
    def preview_candidate(resume_id: str, candidate_id: str, download: bool = False, user=Depends(current_user)) -> Response:
        resume = store.get(user.id, RESUME, resume_id)
        candidate = store.get(user.id, CANDIDATE, candidate_id)
        if candidate["data"]["resume_id"] != resume_id:
            raise store.DomainError(404, "record not found")
        view = _candidate_view(candidate, resume)
        if view["status"] not in {"validated", "released"}:
            raise store.DomainError(409, f"candidate preview blocked: {view.get('blocked_reason')}")
        manifest = candidate["data"]["manifest"]
        pdf_sha = manifest.get("pdf_sha256")
        if not isinstance(pdf_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", pdf_sha):
            raise store.DomainError(409, "candidate artifact hash missing or invalid")
        pdf = _render_module().read_artifact(user.id, pdf_sha)
        if hashlib.sha256(pdf).hexdigest() != pdf_sha or len(pdf) != manifest.get("bytes"):
            raise store.DomainError(409, "artifact bytes do not match the candidate hash")
        return _pdf_response(pdf, True, {"X-Forge-Artifact-State": view["status"],
                                         "X-Forge-Artifact-Label": view["label"]}, attachment=download)

    @router.post("/resumes/{resume_id}/release", status_code=201)
    @_domain_errors
    def release_resume(resume_id: str, body: ReleaseIn, if_match: str | None = if_match_header,
                       user=Depends(current_user)) -> dict:
        return _release(user.id, user.id, resume_id, if_match, body)

    @router.get("/resumes/{resume_id}/download")
    @_domain_errors
    def download_release(resume_id: str, release_id: str | None = None, user=Depends(current_user)) -> Response:
        release = _linked_release(user.id, store.get(user.id, RESUME, resume_id), release_id)
        pdf_sha = release["data"]["pdf_sha256"]
        pdf = _render_module().read_artifact(user.id, pdf_sha)
        if hashlib.sha256(pdf).hexdigest() != pdf_sha:
            raise store.DomainError(409, "released artifact bytes do not match the release hash")
        headers = {"X-Forge-Release-Id": release["id"], "X-Forge-Pdf-Sha256": pdf_sha}
        if _release_problems(user.id, release):
            headers["X-Forge-Release-Warning"] = "superseded-dependencies"
        return _pdf_response(pdf, False, headers)

    @router.get("/applications")
    @_domain_errors
    def list_applications(user=Depends(current_user)) -> list[dict]:
        return [_application_view(user.id, r) for r in store.list_records(user.id, APPLICATION)]

    @router.post("/applications", status_code=201)
    @_domain_errors
    def create_application(body: ApplicationIn, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, _application_view(user.id, _create_application(user.id, user.id, body)))

    @router.get("/applications/{application_id}")
    @_domain_errors
    def get_application(application_id: str, response: Response, user=Depends(current_user)) -> dict:
        return _etag(response, _application_view(user.id, store.get(user.id, APPLICATION, application_id)))

    @router.patch("/applications/{application_id}")
    @_domain_errors
    def patch_application(application_id: str, body: ApplicationPatch, response: Response,
                          if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        return _etag(response, _application_view(user.id, _patch_application(user.id, user.id, application_id, if_match, body)))

    return router
