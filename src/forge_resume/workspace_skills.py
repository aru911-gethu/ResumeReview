"""One skill registry per owner (UC-13 S4.1).

* A skill is a name with aliases. Its key is the normalised name; a key or an alias key names one live skill.
  A skill has no level: how well the owner knows it lives in learning records, never here.
* `ensure` creates `proposed` skills; only the owner confirms, renames or merges one. Merging moves the name and
  aliases into the target and rewrites requirement (`requirements[]` only) and concept references in one
  transaction. Facts are never rewritten (their revision and `fact_sha256` must not move); a fact's old ID
  resolves through `merged_into` when read.
* New writes are checked: a value shaped like a record ID must name the owner's skill (422 naming it). Stored
  free text stays readable; `forge migrate-skills` maps it.
* `demand` (S4.2) counts the owner's own roles and requirements per skill, from each role's current confirmation and
  its matches only. It is never a market statement and never a percentage.
* `gap_actions` (S4.3) sends each gap on a current match to the action that can close it. Missing evidence becomes a
  templated `evidence_question`, asked once per skill or requirement text; the owner's answer is the only fact this
  creates, staged and private. An experience or constraint gap gets no study action.
* `propose_plan` (S4.4) proposes study for each skill with a conceptual-knowledge gap in a saved role: a sort (must-have
  roles, roles, learning stage, name) with a reason from the same numbers, never a percentage. A skill whose only gap
  is real experience is never proposed. The one `learning_plan` is the owner's: only the owner's PUT sets its order,
  statuses and weekly time, and `owner_override` records where the owner chose otherwise than the app.
* No model call here.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, ConfigDict, Field

from . import workspace_career as career
from . import workspace_fit as fit
from . import workspace_learning as learning
from . import workspace_store as store

SKILL = "skill"
QUESTION = "evidence_question"
PLAN = "learning_plan"
MAX_OPEN_QUESTIONS = 3
QUESTION_TEMPLATE = "What have you done that shows {requirement}? Name the project, your part and one result."
EXPERIENCE_NOTE = "Experience gap. Study does not close it."
UNKNOWN_GAP_NOTE = "Gap type not set. Set it on the match to choose an action."
NO_SKILL_NOTE = "Add a skill to this requirement to plan study for it."
QUESTION_LIMIT_NOTE = "Three questions are open. Answer or dismiss one and this one is asked next."
ORIGINS = frozenset({"owner", "migration", "requirement", "concept"})
RECORD_ID = re.compile(r"[0-9a-f]{32}")
# `+` and `#` stay: "C", "C++" and "C#" are different skills.
_SEPARATORS = re.compile(r"[^\w+#]+|_+")
MAX_NAME = 200
DEFAULT_WEEKLY_MINUTES = 180
MAX_WEEKLY_MINUTES = 7 * 24 * 60
MAX_PLAN_ITEMS = 100

Name = Annotated[str, Field(min_length=1, max_length=MAX_NAME)]
Scope = Literal["applied", "saved", "all"]
SCOPES = get_args(Scope)
GAP_TYPES = get_args(career.MatchIn.model_fields["gap_type"].annotation)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SkillIn(_Body):
    name: Name


class SkillPatchIn(_Body):
    name: Name | None = None
    aliases: list[Name] | None = Field(default=None, max_length=50)
    status: Literal["proposed", "confirmed"] | None = None


class MergeIn(_Body):
    into_id: str = Field(min_length=1, max_length=64)


class AnswerIn(_Body):
    text: str = Field(min_length=1, max_length=career.MAX_TEXT)


class PlanItemIn(_Body):
    skill_id: str = Field(min_length=1, max_length=64)
    status: Literal["proposed", "active", "paused", "done"] = "active"


class PlanIn(_Body):
    weekly_minutes: int = Field(ge=0, le=MAX_WEEKLY_MINUTES)
    items: list[PlanItemIn] = Field(max_length=MAX_PLAN_ITEMS)


def normalise(name: str) -> str:
    return " ".join(_SEPARATORS.sub(" ", name.casefold()).split())


def _shown(value: str) -> str:
    return value if len(value) <= 64 else value[:64] + "…"


def _clean(name: str) -> tuple[str, str]:
    text = " ".join(name.split())
    if len(text) > MAX_NAME:
        raise store.DomainError(422, f"skill name is longer than {MAX_NAME} characters: {_shown(text)}")
    key = normalise(text)
    if not key:
        raise store.DomainError(422, f"skill name needs a letter or digit: {_shown(text)!r}")
    return text, key


def _by_id(owner: int) -> dict[str, dict]:
    return {r["id"]: r for r in store.list_records(owner, SKILL)}


def _keys(records: dict[str, dict], skip: str | None = None) -> dict[str, dict]:
    taken = {}
    for record in records.values():
        data = record["data"]
        if record["id"] == skip or data.get("merged_into"):
            continue
        for key in (data["key"], *(normalise(alias) for alias in data["aliases"])):
            taken[key] = record
    return taken


def _resolve(records: dict[str, dict], skill_id: str) -> str | None:
    seen = set()
    while skill_id in records and skill_id not in seen:
        seen.add(skill_id)
        target = records[skill_id]["data"].get("merged_into")
        if not target:
            return skill_id
        skill_id = target
    return None


def find(owner: int, name: str) -> dict | None:
    return _keys(_by_id(owner)).get(normalise(name))


def ensure(owner: int, actor: int, name: str, origin: str) -> dict:
    if origin not in ORIGINS:
        raise ValueError(f"unknown skill origin {origin!r}")
    text, key = _clean(name)
    with store.transaction():
        found = _keys(_by_id(owner)).get(key)
        if found:
            return found
        return store.create(owner, SKILL, _new(text, key, "proposed", origin, actor))


def _new(name: str, key: str, status: str, origin: str, actor: int) -> dict:
    return {"name": name, "key": key, "aliases": [], "status": status, "origin": origin,
            "created_at": store.now(), "actor": actor}


def require_ids(owner: int, ids: list[str]) -> list[str]:
    """Registry IDs only. A merged skill's ID becomes its live target."""
    if not ids:
        return []
    records, out = _by_id(owner), []
    for value in ids:
        skill_id = _resolve(records, value)
        if skill_id is None:
            raise store.DomainError(422, f"unknown skill_id {_shown(value)}")
        if skill_id not in out:
            out.append(skill_id)
    return out


def _resolve_value(owner: int, actor: int, value: str, origin: str | None) -> tuple[str, str | None]:
    """An ID-shaped value must name a skill; other text resolves by name. With no origin, text that names no
    skill is kept as typed and nothing is created."""
    if RECORD_ID.fullmatch(value):
        return require_ids(owner, [value])[0], None
    if origin is None:
        found = find(owner, value)
        return (found["id"], value) if found else (value, None)
    return ensure(owner, actor, value, origin)["id"], value


def fact_skills(owner: int, actor: int, values: list[str]) -> dict:
    """`skill_ids` (and `skill_text` by ID for typed names) for a new fact; typed names become proposed skills."""
    ids, typed = [], {}
    for value in values:
        skill_id, text = _resolve_value(owner, actor, value, "owner")
        if skill_id not in ids:
            ids.append(skill_id)
        if text is not None:
            typed.setdefault(skill_id, text)
    return {"skill_ids": ids, **({"skill_text": typed} if typed else {})}


def concept_skill(owner: int, value: str | None) -> dict:
    if value is None:
        return {"skill_id": None}
    skill_id, text = _resolve_value(owner, owner, value, None)
    return {"skill_id": skill_id, **({"skill_text": text} if text is not None else {})}


def _usage(owner: int, records: dict[str, dict]) -> dict[str, dict]:
    usage = {skill_id: {"requirements": 0, "facts": 0, "concepts": 0} for skill_id in records}

    def live(value) -> str | None:
        return _resolve(records, value) if isinstance(value, str) else None

    for opportunity in store.list_records(owner, career.OPPORTUNITY):
        for requirement in opportunity["data"].get("requirements") or []:
            for skill_id in {live(v) for v in requirement.get("skill_ids") or []} - {None}:
                usage[skill_id]["requirements"] += 1
    facts: dict[str, set] = {skill_id: set() for skill_id in records}
    for evidence in store.list_records(owner, career.EVIDENCE):
        for value in (evidence["data"].get("fact") or {}).get("skill_ids") or []:
            if skill_id := live(value):
                facts[skill_id].add(evidence["id"])
    for record in records.values():
        if (skill_id := live(record["id"])) is not None:
            facts[skill_id].update(s["id"] for s in record["data"].get("sources", []) if s["kind"] == career.EVIDENCE)
    for concept in store.list_records(owner, learning.CONCEPT):
        if skill_id := live(concept["data"].get("skill_id")):
            usage[skill_id]["concepts"] += 1
    for skill_id, ids in facts.items():
        usage[skill_id]["facts"] = len(ids)
    return usage


def list_skills(owner: int) -> list[dict]:
    records = _by_id(owner)
    usage = _usage(owner, records)
    rows = [{**record, "usage": usage[record["id"]]} for record in records.values()]
    return sorted(rows, key=lambda r: (bool(r["data"].get("merged_into")), r["data"]["key"], r["id"]))


def _applied(owner: int) -> set[str]:
    """Roles with an application the owner confirmed sending; `prepared` alone is not applied."""
    return {a["data"]["package"]["opportunity_id"] for a in store.list_records(owner, career.APPLICATION)
            if a["data"]["stage"] != "prepared"
            and any(h.get("applied_confirmed_by_user") is True for h in a["data"].get("history") or [])}


def demand(owner: int, scope: str = "saved") -> dict:
    """Per skill, how many of the owner's roles in `scope` ask for it, from each role's current confirmation and its
    current matches. Read-only and deterministic."""
    if scope not in SCOPES:
        raise store.DomainError(422, f"unknown scope {_shown(scope)!r}")
    records, roles = _by_id(owner), store.list_records(owner, career.OPPORTUNITY)
    if scope == "applied":
        sent = _applied(owner)
        roles = [r for r in roles if r["id"] in sent]
    if scope != "all":
        roles = [r for r in roles if r["data"].get("confirmation")]
    counted: dict[str, dict] = {}
    unassigned = 0
    for role in roles:
        data = role["data"]
        if not data.get("confirmation"):
            continue
        matches = fit._current_matches(data)
        for requirement in data.get("requirements") or []:
            values = [v for v in requirement.get("skill_ids") or [] if isinstance(v, str)]
            ids = [s for s in dict.fromkeys(_resolve(records, v) for v in values) if s is not None]
            if not ids:
                unassigned += 1
                continue
            match = matches.get(requirement["index"]) or {}
            for skill_id in ids:
                row = counted.setdefault(skill_id, {"roles": {}, "must": set(), "requirements": 0,
                                                    "classifications": dict.fromkeys(fit.CLASSES, 0),
                                                    "gap_types": dict.fromkeys(GAP_TYPES, 0)})
                row["roles"][role["id"]] = data["confirmation"]["at"]
                if requirement.get("kind") == "must":
                    row["must"].add(role["id"])
                row["requirements"] += 1
                row["classifications"][match.get("classification", "unknown")] += 1
                row["gap_types"][match.get("gap_type", "unknown")] += 1
    total = len(roles)
    skills = [{"skill_id": skill_id, "name": records[skill_id]["data"]["name"], "roles": len(row["roles"]),
               "roles_total": total, "as_must": len(row["must"]), "requirements": row["requirements"],
               "classifications": row["classifications"], "gap_types": row["gap_types"],
               "role_ids": sorted(row["roles"]),
               "window": {"from": min(row["roles"].values()), "to": max(row["roles"].values())}}
              for skill_id, row in counted.items()]
    skills.sort(key=lambda s: (-s["roles"], -s["as_must"], records[s["skill_id"]]["data"]["key"], s["skill_id"]))
    return {"scope": scope, "roles_total": total,
            "unconfirmed_roles": sum(1 for r in roles if not r["data"].get("confirmation")),
            "skills": skills, "unassigned_requirements": unassigned}


def _first_skill(records: dict[str, dict], requirement: dict) -> str | None:
    values = (v for v in requirement.get("skill_ids") or [] if isinstance(v, str))
    return next((s for s in (_resolve(records, v) for v in values) if s is not None), None)


def _dedupe_key(skill_id: str | None, requirement_text: str) -> str:
    return store.content_hash(skill_id or normalise(requirement_text))


def _reword_lines(owner: int, role: dict) -> dict[int, tuple[str, str]]:
    """Per requirement, the line S1.8 links to it in the role's current draft (the newest one bound to the current
    confirmation): a line chosen for it first, else one that shares a fact with its match."""
    confirmation_id = (role["data"].get("confirmation") or {}).get("confirmation_id")
    drafts = [r for r in store.list_records(owner, career.RESUME) if r["data"]["opportunity"]["id"] == role["id"]
              and r["data"]["opportunity"].get("confirmation_id") == confirmation_id]
    current = max(drafts, key=lambda r: r["updated_at"], default=None)
    if current is None:
        return {}
    found = {}
    for row in fit.trace(owner, role["id"])["requirements"]:
        lines = sorted((line for line in row["lines"] if line["resume_id"] == current["id"]),
                       key=lambda line: line["via"] != "serves")
        if lines:
            found[row["index"]] = (current["id"], lines[0]["section_id"])
    return found


def _ask(owner: int, wanted: list[tuple[dict, str]]) -> None:
    """Attach a question to each missing-evidence item. A key with an answered or dismissed question is never asked
    again (a question on a merged skill counts for its target), and no more than three are open at once."""
    with store.transaction():
        records, questions = _by_id(owner), store.list_records(owner, QUESTION)
        asked: dict[str, dict] = {}
        for question in questions:
            data = question["data"]
            live = _resolve(records, data["skill_id"]) if data.get("skill_id") else None
            for key in {data["dedupe_key"], *([_dedupe_key(live, "")] if live else [])}:
                if key not in asked or (asked[key]["data"]["status"] == "open" and data["status"] != "open"):
                    asked[key] = question
        open_now = sum(1 for q in questions if q["data"]["status"] == "open")
        for item, requirement_text in wanted:
            key = _dedupe_key(item["skill_id"], requirement_text)
            question = asked.get(key)
            if question is None and open_now < MAX_OPEN_QUESTIONS:
                text = " ".join(requirement_text.split()).rstrip(" .,;:!?")
                question = asked[key] = store.create(owner, QUESTION, {
                    "opportunity_id": item["opportunity_id"], "requirement_index": item["requirement_index"],
                    "skill_id": item["skill_id"], "text": QUESTION_TEMPLATE.format(requirement=text),
                    "status": "open", "answer_evidence_id": None, "asked_at": store.now(), "answered_at": None,
                    "dedupe_key": key})
                open_now += 1
            if question is None:
                item.update(question_id=None, question=None, status="not_asked", answer_evidence_id=None,
                            note=QUESTION_LIMIT_NOTE)
            else:
                data = question["data"]
                item.update(question_id=question["id"], question=data["text"], status=data["status"],
                            answer_evidence_id=data["answer_evidence_id"])


def gap_actions(owner: int, opportunity_id: str | None = None) -> list[dict]:
    """One action per gap on each current match of the owner's roles (or of one role), in requirement order. No model
    call. The only write is a new `evidence_question` for missing evidence; a repeat call returns the same items."""
    roles = ([store.get(owner, career.OPPORTUNITY, opportunity_id)] if opportunity_id
             else store.list_records(owner, career.OPPORTUNITY))
    records = _by_id(owner)
    items: list[dict] = []
    wanted: list[tuple[dict, str]] = []
    for role in roles:
        matches = fit._current_matches(role["data"])
        lines = None
        for requirement in role["data"].get("requirements") or []:
            match = matches.get(requirement["index"])
            if match is None or match["gap_type"] == "none":
                continue
            gap, skill_id = match["gap_type"], _first_skill(records, requirement)
            item = {"opportunity_id": role["id"], "requirement_index": requirement["index"],
                    "requirement": requirement["text"], "skill_id": skill_id, "gap_type": gap}
            if gap == "wording":
                lines = _reword_lines(owner, role) if lines is None else lines
                draft_id, section_id = lines.get(requirement["index"], (None, None))
                item.update(action="reword", section_id=section_id,
                            href=f"#/resumes/{draft_id}" if draft_id else f"#/opportunities/{role['id']}/resume")
            elif gap == "missing-evidence":
                item["action"] = "answer_question"
                wanted.append((item, requirement["text"]))
            elif gap == "conceptual-knowledge":
                item.update(action="plan_item", **({} if skill_id else {"note": NO_SKILL_NOTE}))
            elif gap == "real-experience":
                item.update(action="none", note=EXPERIENCE_NOTE)
            elif gap == "constraint":
                item.update(action="none", note=match["reason"])
            else:
                item.update(action="none", note=UNKNOWN_GAP_NOTE)
            items.append(item)
    if wanted:
        _ask(owner, wanted)
    return items


def answer_question(owner: int, question_id: str, text: str) -> dict:
    """The owner's answer becomes a new fact, staged and private, linked from the question in one transaction."""
    answer = text.strip()
    if not answer:
        raise store.DomainError(422, "answer text is blank")
    with store.transaction():
        question = store.get(owner, QUESTION, question_id)
        data = question["data"]
        if data["status"] != "open":
            raise store.DomainError(409, f"question was already {data['status']}")
        skill_id = _resolve(_by_id(owner), data["skill_id"]) if data.get("skill_id") else None
        evidence = career._create_evidence(owner, career.EvidenceIn(
            title=f"Answer: {data['text'][:120]}", text=answer, publication="private",
            skill_ids=[skill_id] if skill_id else []), extra={"evidence_question_id": question_id})
        question = store.mutate(owner, QUESTION, question_id, question["revision"], lambda d: {
            **d, "status": "answered", "answer_evidence_id": evidence["id"], "answered_at": store.now()})
    return {"question": question, "evidence": evidence}


def dismiss_question(owner: int, question_id: str) -> dict:
    with store.transaction():
        question = store.get(owner, QUESTION, question_id)
        status = question["data"]["status"]
        if status == "dismissed":
            return question
        if status != "open":
            raise store.DomainError(409, f"question was already {status}")
        return store.mutate(owner, QUESTION, question_id, question["revision"], lambda d: {**d, "status": "dismissed"})


def _moment(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _revisit_due(revisit, now: datetime) -> bool:
    """S4.9 puts `revisit` on a concept. Without it nothing is due; a time that does not parse is not past."""
    if not isinstance(revisit, dict) or revisit.get("paused"):
        return False
    due, snoozed = _moment(revisit.get("due_at")), revisit.get("snoozed_until")
    return due is not None and due <= now and (not snoozed or (_moment(snoozed) or now) < now)


def _concepts_by_skill(owner: int, records: dict[str, dict]) -> dict[str, dict]:
    """Per live skill: the highest stage over its concepts and whether one of them is due for a revisit."""
    now, found = datetime.now(timezone.utc), {}
    for concept in store.list_records(owner, learning.CONCEPT):
        value = concept["data"].get("skill_id")
        skill_id = _resolve(records, value) if isinstance(value, str) else None
        if skill_id is None:
            continue
        stage = learning.STAGES.index(learning.assessment(owner, concept)["stage"])
        row = found.setdefault(skill_id, {"stage": 0, "due": False})
        row["stage"] = max(row["stage"], stage)
        row["due"] = row["due"] or _revisit_due(concept["data"].get("revisit"), now)
    return found


def _mentioned(owner: int, records: dict[str, dict], skill_ids: list[str]) -> set[str]:
    """Skills whose name or alias is in a session title or current transcript, as whole words. A revoked session or
    transcript is not read."""
    if not skill_ids:
        return set()
    texts = []
    for session in store.list_records(owner, learning.SESSION):
        if session["data"].get("revocation"):
            continue
        parts = [session["data"].get("title") or ""]
        ref = learning._version_entry(session).get("transcript")
        if ref and ref["source_id"] not in learning.revoked_source_ids(session):
            parts.append(store.get(owner, learning.SOURCE, ref["source_id"])["data"]["text"])
        texts.append(f" {normalise(' '.join(parts))} ")
    found = set()
    for skill_id in skill_ids:
        data = records[skill_id]["data"]
        keys = {data["key"], *(normalise(alias) for alias in data["aliases"])}
        if any(f" {key} " in text for key in keys for text in texts):
            found.add(skill_id)
    return found


def _reason(row: dict, total: int, stage: str) -> str:
    must, roles = row["as_must"], row["roles"]
    noun = "saved role" if total == 1 else "saved roles"
    if must:
        head = f"Must-have in {must} of {total} {noun}" + (f", asked in {roles}" if roles > must else "")
    elif roles:
        head = f"Asked in {roles} of {total} {noun}"
    else:
        head = "No saved role asks for it"
    return f"{head}; stage {stage.replace('_', ' ')}"


def _plan_rows(owner: int, extra: list[str] | None = None) -> tuple[list[dict], set[str]]:
    """Rows for the candidates (a conceptual-knowledge gap on a current match of a saved role) and for `extra`, in
    proposal order: `as_must` descending, `roles` descending, learning stage ascending, name. Reads only."""
    records, found = _by_id(owner), demand(owner, "saved")
    counted = {row["skill_id"]: row for row in found["skills"]}
    candidates = {s for s, row in counted.items() if row["gap_types"]["conceptual-knowledge"]}
    skill_ids = list(dict.fromkeys([*candidates, *(extra or [])]))
    concepts = _concepts_by_skill(owner, records)
    mentioned = _mentioned(owner, records, [s for s in skill_ids if s not in concepts])
    ranked = []
    for skill_id in skill_ids:
        row = counted.get(skill_id, {"as_must": 0, "roles": 0, "gap_types": {}})
        concept = concepts.get(skill_id)
        stage = learning.STAGES[concept["stage"]] if concept else "unknown"
        if concept:
            step = "revisit" if concept["due"] else "practise"
        else:
            step = "learn" if skill_id in mentioned else "diagnose"
        data = records[skill_id]["data"]
        ranked.append(((-row["as_must"], -row["roles"], learning.STAGES.index(stage), data["key"], skill_id), {
            "skill_id": skill_id, "name": data["name"], "reason": _reason(row, found["roles_total"], stage),
            "next_step": step, **({"note": EXPERIENCE_NOTE} if row["gap_types"].get("real-experience") else {})}))
    ranked.sort(key=lambda pair: pair[0])
    return [row for _, row in ranked], candidates


def _proposals(rows: list[dict], candidates: set[str], planned: set[str] = frozenset()) -> list[dict]:
    shown = [row for row in rows if row["skill_id"] in candidates and row["skill_id"] not in planned]
    return [{**row, "priority": i, "status": "proposed", "owner_override": None, "added_at": None, "source": "demand"}
            for i, row in enumerate(shown, 1)]


def propose_plan(owner: int) -> dict:
    """What the app would plan now, from `demand` and the learning assessment. Writes nothing."""
    rows, candidates = _plan_rows(owner)
    return {"weekly_minutes": DEFAULT_WEEKLY_MINUTES, "items": _proposals(rows, candidates)}


def _plan_record(owner: int) -> dict | None:
    return next(iter(store.list_records(owner, PLAN)), None)


def _planned(owner: int, record: dict) -> dict[str, dict]:
    """The plan's items by live skill; after a merge the first item for the target wins."""
    records, items = _by_id(owner), {}
    for item in record["data"]["items"]:
        if (skill_id := _resolve(records, item["skill_id"])) is not None:
            items.setdefault(skill_id, {**item, "skill_id": skill_id})
    return items


def plan_view(owner: int) -> dict:
    """The plan with each item's name, reason and next step read fresh, and the proposals not in it."""
    record = _plan_record(owner)
    if record is None:
        return {"plan": None, "proposals": propose_plan(owner)["items"]}
    items = _planned(owner, record)
    rows, candidates = _plan_rows(owner, list(items))
    fresh = {row["skill_id"]: row for row in rows}
    shown = [{**{k: v for k, v in item.items() if k != "note"}, **fresh[skill_id]} for skill_id, item in items.items()]
    return {"plan": {**record, "data": {**record["data"], "items": shown}},
            "proposals": _proposals(rows, candidates, set(items))}


def _override(status: str, priority: int, app_rank: int, before: dict | None, now: str) -> dict | None:
    """What the owner chose that the app would not: a status other than active, or a place other than the app's
    order. It keeps its first time while it stays the same."""
    chosen = {**({"status": status} if status != "active" else {}),
              **({"priority": priority} if priority != app_rank else {})}
    if not chosen:
        return None
    if before and {k: v for k, v in before.items() if k != "at"} == chosen:
        return before
    return {**chosen, "at": now}


def put_plan(owner: int, expected, body: PlanIn) -> dict:
    """The owner's plan: list order is priority. The first PUT creates it without If-Match."""
    with store.transaction():
        ids = require_ids(owner, [item.skill_id for item in body.items])
        if len(ids) != len(body.items):
            raise store.DomainError(422, "a skill is listed twice")
        existing = _plan_record(owner)
        before = _planned(owner, existing) if existing else {}
        rows, candidates = _plan_rows(owner, ids)
        fresh = {row["skill_id"]: row for row in rows}
        rank = {row["skill_id"]: i for i, row in enumerate((r for r in rows if r["skill_id"] in set(ids)), 1)}
        now, items = store.now(), []
        for priority, (skill_id, entry) in enumerate(zip(ids, body.items), 1):
            old = before.get(skill_id, {})
            items.append({**{k: v for k, v in fresh[skill_id].items() if k != "name"}, "priority": priority,
                          "status": entry.status,
                          "owner_override": _override(entry.status, priority, rank[skill_id],
                                                      old.get("owner_override"), now),
                          "added_at": old.get("added_at") or now,
                          "source": old.get("source") or ("demand" if skill_id in candidates else "owner")})
        data = {"weekly_minutes": body.weekly_minutes, "status": "active", "updated_at": now, "items": items}
        if existing is None:
            return store.create(owner, PLAN, data)
        return store.mutate(owner, PLAN, existing["id"], expected, lambda _: data)


def create_skill(owner: int, actor: int, name: str) -> tuple[dict, bool]:
    text, key = _clean(name)
    with store.transaction():
        found = _keys(_by_id(owner)).get(key)
        if found:
            return found, False
        return store.create(owner, SKILL, _new(text, key, "confirmed", "owner", actor)), True


def _taken(taken: dict[str, dict], key: str, label: str) -> None:
    if key in taken:
        raise store.DomainError(409, f"{label} is already a name or alias of the skill {taken[key]['data']['name']!r}")


def patch_skill(owner: int, skill_id: str, expected, body: SkillPatchIn) -> dict:
    if body.name is None and body.aliases is None and body.status is None:
        raise store.DomainError(422, "nothing to change")

    def transform(data: dict) -> dict:
        if data.get("merged_into"):
            raise store.DomainError(409, f"skill was merged into {data['merged_into']}")
        taken = _keys(_by_id(owner), skip=skill_id)
        name, key = _clean(body.name) if body.name is not None else (data["name"], data["key"])
        _taken(taken, key, repr(name))
        aliases, seen = [], {key}
        for alias in data["aliases"] if body.aliases is None else body.aliases:
            text, alias_key = _clean(alias)
            if alias_key in seen:
                continue
            _taken(taken, alias_key, f"alias {text!r}")
            seen.add(alias_key)
            aliases.append(text)
        data.update(name=name, key=key, aliases=aliases)
        if body.status is not None:
            data["status"] = body.status
        return data

    return store.mutate(owner, SKILL, skill_id, expected, transform)


def merge_skill(owner: int, actor: int, skill_id: str, expected, into_id: str) -> dict:
    store.require_version(expected)
    with store.transaction():
        records = _by_id(owner)
        if skill_id not in records:
            raise store.DomainError(404, "record not found")
        if into_id == skill_id:
            raise store.DomainError(422, "a skill cannot be merged into itself")
        target = records.get(into_id)
        if target is None:
            raise store.DomainError(422, f"unknown skill_id {_shown(into_id)}")
        if target["data"].get("merged_into"):
            raise store.DomainError(409, f"target skill was merged into {target['data']['merged_into']}; "
                                         "merge into that one")

        def mark(data: dict) -> dict:
            if data.get("merged_into"):
                raise store.DomainError(409, f"skill was already merged into {data['merged_into']}")
            return {**data, "merged_into": into_id, "merged_at": store.now(), "merged_by": actor}

        merged = store.mutate(owner, SKILL, skill_id, expected, mark)
        source = merged["data"]

        def absorb(data: dict) -> dict:
            seen = {data["key"], *(normalise(alias) for alias in data["aliases"])}
            for name in (source["name"], *source["aliases"]):
                if (key := normalise(name)) not in seen:
                    seen.add(key)
                    data["aliases"].append(name)
            return data

        store.mutate(owner, SKILL, into_id, target["revision"], absorb)

        def swap(ids: list[str]) -> list[str]:
            return list(dict.fromkeys(into_id if value == skill_id else value for value in ids))

        def rewrite(data: dict) -> dict:
            data["requirements"] = [{**r, "skill_ids": swap(r["skill_ids"])} if skill_id in (r.get("skill_ids") or [])
                                    else r for r in data["requirements"]]
            return data

        for opportunity in store.list_records(owner, career.OPPORTUNITY):
            if any(skill_id in (r.get("skill_ids") or []) for r in opportunity["data"].get("requirements") or []):
                store.mutate(owner, career.OPPORTUNITY, opportunity["id"], opportunity["revision"], rewrite)
        for concept in store.list_records(owner, learning.CONCEPT):
            if concept["data"].get("skill_id") == skill_id:
                store.mutate(owner, learning.CONCEPT, concept["id"], concept["revision"],
                             lambda d: {**d, "skill_id": into_id})
        return merged


def migrate(owner: int, dry_run: bool = False) -> dict:
    """`forge migrate-skills`: map stored free text on facts and concepts to registry skills. Concepts are rewritten
    (the typed value moves to `skill_text`); a fact is never rewritten, its mapping is stored on the skill as
    `sources`. A second run changes nothing."""
    report = {"owner": owner, "dry_run": dry_run, "create": [], "rewrite": [], "map": [], "skipped": []}
    with store.transaction():
        records = _by_id(owner)
        taken = {key: record["id"] for key, record in _keys(records).items()}
        planned: dict[str, dict] = {}

        def skill_for(kind: str, record_id: str, value) -> tuple[str | None, str] | None:
            if not isinstance(value, str) or _resolve(records, value) is not None:
                return None
            if RECORD_ID.fullmatch(value):
                report["skipped"].append({"kind": kind, "id": record_id, "value": value,
                                          "reason": "shaped like a record ID but names no skill"})
                return None
            text, key = " ".join(value.split()), normalise(value)
            if not key or len(text) > MAX_NAME:
                report["skipped"].append({"kind": kind, "id": record_id, "value": _shown(value),
                                          "reason": "not usable as a skill name"})
                return None
            if key not in taken and key not in planned:
                planned[key] = {"name": text, "key": key, "id": None}
                report["create"].append(planned[key])
                if not dry_run:
                    made = store.create(owner, SKILL, _new(text, key, "proposed", "migration", owner))
                    records[made["id"]] = made
                    taken[key] = planned[key]["id"] = made["id"]
            return taken.get(key), key

        for concept in store.list_records(owner, learning.CONCEPT):
            value = concept["data"].get("skill_id")
            if found := skill_for(learning.CONCEPT, concept["id"], value):
                skill_id, key = found
                report["rewrite"].append({"kind": learning.CONCEPT, "id": concept["id"], "skill_text": value,
                                          "skill_key": key, "skill_id": skill_id})
                if not dry_run:
                    store.mutate(owner, learning.CONCEPT, concept["id"], concept["revision"],
                                 lambda d, s=skill_id, v=value: {**d, "skill_id": s, "skill_text": v})
        sources: dict[str | None, list] = {}
        for evidence in store.list_records(owner, career.EVIDENCE):
            mapped = set()
            for value in (evidence["data"].get("fact") or {}).get("skill_ids") or []:
                found = skill_for(career.EVIDENCE, evidence["id"], value)
                if not found or found[1] in mapped:
                    continue
                skill_id, key = found
                mapped.add(key)
                existing = records[skill_id]["data"].get("sources", []) if skill_id else []
                if any(s["kind"] == career.EVIDENCE and s["id"] == evidence["id"] for s in existing):
                    continue
                report["map"].append({"kind": career.EVIDENCE, "id": evidence["id"], "skill_text": value,
                                      "skill_key": key, "skill_id": skill_id})
                sources.setdefault(skill_id, []).append({"kind": career.EVIDENCE, "id": evidence["id"], "text": value})
        if not dry_run:
            for skill_id, added in sources.items():
                record = records[skill_id]
                store.mutate(owner, SKILL, skill_id, record["revision"],
                             lambda d, a=added: {**d, "sources": [*d.get("sources", []), *a]})
    return report


def build_router(current_user) -> APIRouter:
    router = APIRouter(prefix="/api/workspace")
    errors = career._domain_errors
    if_match_header = Header(default=None, alias="If-Match")

    @router.get("/skills")
    @errors
    def read_skills(user=Depends(current_user)) -> list[dict]:
        return list_skills(user.id)

    @router.post("/skills", status_code=201)
    @errors
    def post_skill(body: SkillIn, response: Response, user=Depends(current_user)) -> dict:
        record, created = create_skill(user.id, user.id, body.name)
        if not created:
            response.status_code = 200
        return career._etag(response, record)

    @router.patch("/skills/{skill_id}")
    @errors
    def patch_skill_route(skill_id: str, body: SkillPatchIn, response: Response,
                          if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        return career._etag(response, patch_skill(user.id, skill_id, if_match, body))

    @router.post("/skills/{skill_id}/merge")
    @errors
    def merge_skill_route(skill_id: str, body: MergeIn, response: Response,
                          if_match: str | None = if_match_header, user=Depends(current_user)) -> dict:
        return career._etag(response, merge_skill(user.id, user.id, skill_id, if_match, body.into_id))

    @router.get("/learning/demand")
    @errors
    def read_demand(scope: Scope = "saved", user=Depends(current_user)) -> dict:
        return demand(user.id, scope)

    @router.get("/learning/gap-actions")
    @errors
    def read_gap_actions(opportunity_id: str | None = None, user=Depends(current_user)) -> list[dict]:
        return gap_actions(user.id, opportunity_id)

    @router.get("/learning/plan")
    @errors
    def read_plan(user=Depends(current_user)) -> dict:
        return plan_view(user.id)

    @router.put("/learning/plan")
    @errors
    def put_plan_route(body: PlanIn, response: Response, if_match: str | None = if_match_header,
                       user=Depends(current_user)) -> dict:
        return career._etag(response, put_plan(user.id, if_match, body))

    @router.post("/evidence-questions/{question_id}/answer", status_code=201)
    @errors
    def answer_question_route(question_id: str, body: AnswerIn, user=Depends(current_user)) -> dict:
        return answer_question(user.id, question_id, body.text)

    @router.post("/evidence-questions/{question_id}/dismiss")
    @errors
    def dismiss_question_route(question_id: str, response: Response, user=Depends(current_user)) -> dict:
        return career._etag(response, dismiss_question(user.id, question_id))

    return router
