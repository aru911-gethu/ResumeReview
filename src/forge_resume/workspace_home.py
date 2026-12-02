"""Today and capability views over the same owner-scoped domain records.

No count is a job-market, ATS, hiring, or mastery estimate. A missing renderer
or disabled provider is surfaced as a blocked capability, never inferred ready.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from . import workspace_ai, workspace_store as store

KINDS = {"evidence": "evidence", "opportunities": "opportunity", "resumes": "resume", "applications": "application", "sessions": "session", "concepts": "concept", "practice": "practice", "bridge": "bridge"}


def _scheduled_checks_recent(owner: int) -> bool:
    """UC-11 S2.4: true when a scheduled source check ran in the last 48 hours."""
    from datetime import datetime, timedelta, timezone

    from . import workspace_discovery as discovery
    since = datetime.now(timezone.utc) - timedelta(hours=48)
    return any(c["data"].get("trigger") == "scheduled" and discovery._parse_moment(c["data"]["started_at"]) >= since
               for c in store.list_records(owner, discovery.CHECK))


def capabilities(owner: int | None = None):
    """What this owner's workspace can do right now. Never names a provider or backend (UC-09 S1.6)."""
    from . import workspace_discovery as discovery
    from .config import settings

    try:
        from . import workspace_render
        renderer = workspace_render.renderer_status()
    except (ImportError, AttributeError):
        renderer = {"available": False, "reason": "renderer_unavailable"}
    state = workspace_ai.ai_state(owner) if owner is not None else "blocked_egress_not_configured"
    on = state == "enabled"
    return {
        "egress_enabled": on,
        "provider": {"configured": on, "reason": None if on else state},
        "egress_reason": None if on else state,
        "lenses": [
            {"id": "technical-program-manager", "label": "Technical Program Manager", "selectable": True},
            {"id": "technical-product-manager", "label": "Technical Product Manager", "selectable": True},
            {"id": "forward-deployed-engineer", "label": "Forward Deployed Engineer (provisional)", "selectable": False,
             "provisional_fields": ["role meaning", "engineering rubric"], "unsupported_dimensions": ["hands-on engineering readiness"]},
        ],
        "renderer": renderer,
        "features": {"manual_career": True, "manual_learning": True,
                     "external_models": on, "automatic_apply": False,
                     "automatic_crawling": False,              # never: a scheduled check fetches registered sources only
                     "scheduled_source_checks": _scheduled_checks_recent(owner) if owner is not None else False,
                     "network_discovery": discovery.network_sources_active(owner) if owner is not None else False,
                     # Owner decision O2 (UC-09 S1.3): may an unconfirmed fact support a fit match?
                     "unconfirmed_facts_in_fit": settings.allow_unconfirmed_facts_in_fit,
                     "fde_rubric": False,
                     "validated_pdf_release": renderer.get("state") == "reachable"},
    }


QUEUE_KINDS = ("release_stale", "interview_prep", "fact_blocks_release", "draft_needs_decisions",
               "role_needs_confirmation", "fit_not_assessed", "pdf_needs_approval", "release_not_applied",
               "facts_to_review", "inbox_new", "source_check_failed")   # UC-11 S2.6: after the UC-09 kinds
QUEUE_LIMIT = 30
CLOSED_STAGES = {"rejected", "withdrawn"}
REVIEW_STATUSES = ("staged", "proposed", "needs_clarification")


def _discovery_items(owner: int, item) -> list[dict]:
    """UC-11 S2.6: new inbox roles (one item with a count) and sources whose latest run failed (one per source).
    "New" means first seen after the check before the latest one, untriaged, across all searches."""
    from . import workspace_discovery as discovery

    out = []
    checks = store.list_records(owner, discovery.CHECK)
    if len(checks) >= 2:
        since = checks[1]["data"]["started_at"]
        raws = {r["id"]: r for r in store.list_records(owner, discovery.RAW)}
        fresh = [g for g in store.list_records(owner, discovery.GROUP)
                 if discovery.triage_state(g["data"]) == "new" and not g["data"].get("manually_closed")
                 and min((raws[m["raw_listing_id"]]["data"]["first_seen_at"] for m in g["data"]["members"]
                          if m["raw_listing_id"] in raws), default="") > since]
        if fresh:
            out.append(item("inbox_new", f"{len(fresh)} new role{'' if len(fresh) == 1 else 's'} in your inbox",
                            "First seen in the latest check.", "#/opportunities/inbox", None,
                            checks[0]["data"]["started_at"], len(fresh)))
    for source in store.list_records(owner, discovery.SOURCE):
        if source["data"].get("last_status") == "failed":
            out.append(item("source_check_failed", f"Source check failed: {source['data'].get('name')}",
                            str(source["data"].get("last_error") or "the latest run failed"),
                            "#/opportunities/discovery/sources", source["id"], source["data"].get("last_attempt_at") or ""))
    return out


def _interview_items(owner: int, applications: list[dict], role_title, item) -> list[dict]:
    """UC-12 S3.4: an application at shortlisted or interviewing with no current pack, or with one and no attempt."""
    from . import workspace_interview as interview

    practised = {a["data"]["pack_id"] for a in store.list_records(owner, interview.ATTEMPT)}
    out = []
    for application in applications:
        if application["data"]["stage"] not in interview.PACK_STAGES:
            continue
        pack = interview.current_pack(owner, application["id"])
        if pack is not None and pack["id"] in practised:
            continue
        rid = application["data"]["package"]["opportunity"]["id"]
        out.append(item("interview_prep", f"Prepare for your interview: {role_title(rid)}",
                        "Build your interview pack." if pack is None else "Start your mock interview.",
                        f"#/opportunities/{rid}/interview", application["id"], application["updated_at"]))
    return out


def queue(owner: int, records: dict) -> tuple[list[dict], bool]:
    """Today as a decision queue (UC-09 S1.9): fixed order, oldest first inside a kind. No score, no model.

    `records` are the lists `summary` already loaded (evidence, opportunities, resumes, applications)."""
    import copy

    from . import workspace_career as career
    from . import workspace_fit as fit

    def item(kind, title, reason, href, record_id, updated_at, count=1):
        return {"kind": kind, "title": title, "reason": reason, "href": href, "count": count,
                "record_id": record_id, "_at": updated_at or ""}

    roles = {r["id"]: r for r in records["opportunities"]}
    role_title = lambda rid: (f"{roles[rid]['data'].get('title')} — {roles[rid]['data'].get('company')}"
                              if rid in roles else "a role")
    apps = records["applications"]
    items: list[dict] = []
    drafts_by_role: dict[str, int] = {}
    for record in records["resumes"]:
        try:
            view = career._resume_view(owner, copy.deepcopy(record))
            rid = view["data"]["opportunity"]["id"]
        except (KeyError, TypeError, store.DomainError):
            continue        # not a complete workspace draft (e.g. a partial migrated record); the counts above still list it
        data = view["data"]
        drafts_by_role[rid] = drafts_by_role.get(rid, 0) + 1
        title = data.get("title") or "Draft"
        release = data.get("release")
        if release:
            entry = next((r for r in data.get("releases", []) if r["release_id"] == release["release_id"]), {})
            closed = any(a["data"]["package"]["release_id"] == release["release_id"] and a["data"]["stage"] in CLOSED_STAGES
                         for a in apps)
            if entry.get("stale_reasons") and not closed:
                items.append(item("release_stale", f"Approved PDF out of date: {title}", entry["stale_reasons"][0],
                                  f"#/opportunities/{rid}/apply", view["id"], view["updated_at"]))
        for blocker in data.get("release_blockers") or []:
            fid = blocker.get("fact_id")
            items.append(item("fact_blocks_release", f"Confirm a fact for {title}",
                              "An approved PDF is waiting on this fact.", f"#/evidence/{fid}", fid, view["updated_at"]))
        if not release:
            undecided = [s for s in data["sections"] if s.get("decision") is None]
            if undecided:
                again = sum(1 for s in undecided if s.get("needs_resolution"))
                reason = f"{len(undecided)} line{'' if len(undecided) == 1 else 's'} undecided"
                if again:
                    reason += f", {again} need you to pick again"
                items.append(item("draft_needs_decisions", f"Decide lines in {title}", reason,
                                  f"#/resumes/{view['id']}", view["id"], view["updated_at"], len(undecided)))
        current = fit.current_release(owner, view)
        if current is None and any(c.get("status") == "validated" for c in data.get("candidates") or []):
            items.append(item("pdf_needs_approval", f"Approve the PDF of {title}", "PDF rendered, not approved.",
                              f"#/resumes/{view['id']}/preview", view["id"], view["updated_at"]))
        if current is not None and not any(a["data"]["package"]["release_id"] == current["release_id"] for a in apps):
            items.append(item("release_not_applied", f"Apply with {title}", "PDF approved, no application recorded.",
                              f"#/opportunities/{rid}/apply", view["id"], view["updated_at"]))
    for role in records["opportunities"]:
        data = role["data"]
        if data.get("status") == "unconfirmed":
            items.append(item("role_needs_confirmation", f"Confirm {role_title(role['id'])}", "Requirements not confirmed.",
                              f"#/opportunities/{role['id']}/fit", role["id"], role["updated_at"]))
        elif (data.get("confirmation") and not drafts_by_role.get(role["id"])
              and fit.fit_summary(data, None)["state"] == "not_assessed"):
            items.append(item("fit_not_assessed", f"Assess fit for {role_title(role['id'])}", "Fit not assessed.",
                              f"#/opportunities/{role['id']}/fit", role["id"], role["updated_at"]))
    waiting = [e for e in records["evidence"] if e["data"].get("status") in REVIEW_STATUSES]
    if waiting:
        items.append(item("facts_to_review", "Review your facts",
                          f"{len(waiting)} fact{'' if len(waiting) == 1 else 's'} waiting for your review.",
                          "#/evidence", None, min(e["updated_at"] for e in waiting), len(waiting)))
    items.extend(_interview_items(owner, apps, role_title, item))
    items.extend(_discovery_items(owner, item))
    items.sort(key=lambda i: (QUEUE_KINDS.index(i["kind"]), i["_at"]))
    for i in items:
        del i["_at"]
    return items[:QUEUE_LIMIT], len(items) > QUEUE_LIMIT


def pilot_metrics(owner: int) -> dict:
    """Read-only. One row per released draft. No estimate, no average across owners."""
    import statistics
    from datetime import datetime

    from . import workspace_career as career
    from .workspace_tailor import MAX_RUNS_KEPT

    def minutes(start: str, end: str) -> int:
        return int((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() // 60)

    rows = []
    for record in store.list_records(owner, career.RESUME):
        data = record["data"]
        releases = data.get("releases") or []
        if not releases:
            continue
        first = min(releases, key=lambda r: r["released_at"])
        row = {"resume_id": record["id"], "opportunity_id": data["opportunity"]["id"], "title": data.get("title"),
               "created_at": record["created_at"], "first_released_at": first["released_at"],
               "minutes_to_first_release": minutes(record["created_at"], first["released_at"])}
        released = next((h for h in store.history(owner, career.RESUME, record["id"])
                         if h["revision"] == first.get("resume_revision")), None)
        if released is None:
            row.update(lines=None, lines_reason="released revision not found")
        else:
            sections = released["data"]["sections"]
            ai_texts = lambda s: {a.get("text") for a in s.get("alternatives") or [] if a.get("origin") in ("ai", "ai_answer")}
            row["lines"] = {
                "total": len(sections),
                "kept": sum(1 for s in sections if s.get("decision") == "keep"),
                "ai_accepted": sum(1 for s in sections if s.get("decision") == "accept" and s["selected_text"] in ai_texts(s)),
                "edited": sum(1 for s in sections if s.get("decision") == "edit"),
                "rejected": sum(1 for s in sections if s.get("decision") == "reject"),
            }
        runs = data.get("ai_runs") or []
        proposed = sum(int(r.get("proposed") or 0) for r in runs)
        accepted = (row.get("lines") or {}).get("ai_accepted", 0)
        trimmed = len(runs) >= MAX_RUNS_KEPT              # accepted lines may come from runs no longer counted
        try:
            refs = store.get(owner, career.RELEASE, first["release_id"])["data"].get("fact_refs") or []
        except store.DomainError:
            refs = []
        row.update(ai_runs=len(runs), ai_proposed=proposed,
                   ai_accepted_share=round(accepted / proposed, 2) if proposed and not trimmed else None,
                   unconfirmed_facts_at_release=sum(1 for r in refs if "status" in r),
                   review_notes_at_release=(None if released is None else
                                            sum(1 for s in released["data"]["sections"]
                                                if s.get("fact_link") == "auto" and s["selected_text"] != s["original_text"])))
        if trimmed:
            row["ai_accepted_share_note"] = "older AI runs are no longer stored for at least one draft"
        rows.append(row)
    times = [r["minutes_to_first_release"] for r in rows]
    return {"definition": "pilot-metrics-1", "released_drafts": rows,
            "totals": {"released_drafts": len(rows),
                       "applications_recorded": len(store.list_records(owner, career.APPLICATION)),
                       "median_minutes_to_first_release": statistics.median(times) if times else None}}


def build_router(current_user):
    router = APIRouter(prefix="/api/workspace", tags=["workspace"])

    @router.get("/capabilities")
    def get_capabilities(user=Depends(current_user)):
        return capabilities(user.id)

    @router.get("/summary")
    def summary(user=Depends(current_user)):
        records = {key: store.list_records(user.id, kind) for key, kind in KINDS.items()}
        counts = {key: len(items) for key, items in records.items()}
        approvals = sum(1 for rec in records["evidence"] if rec["data"].get("status") in ("staged", "proposed", "needs_clarification"))
        actions = []
        if approvals:
            actions.append({"label": f"Review {approvals} staged career facts", "href": "#/evidence"})
        # UC-03: surface work that is waiting on the user, including drafts migrated from earlier reviews.
        unconfirmed = sum(1 for rec in records["opportunities"] if rec["data"].get("status") == "unconfirmed")
        if unconfirmed:
            actions.append({"label": f"Confirm the job description for {unconfirmed} role{'' if unconfirmed == 1 else 's'}",
                            "href": "#/opportunities"})
        undecided = resolve = drafts = 0
        for rec in records["resumes"]:
            if rec["data"].get("release"):
                continue
            open_sections = [s for s in rec["data"].get("sections") or [] if isinstance(s, dict) and s.get("decision") is None]
            if open_sections:
                drafts += 1
                undecided += len(open_sections)
                resolve += sum(1 for s in open_sections if s.get("needs_resolution"))
        if undecided:
            label = (f"Decide {undecided} section{'' if undecided == 1 else 's'} "
                     f"across {drafts} draft{'' if drafts == 1 else 's'}")
            if resolve:
                label += f" ({resolve} need you to pick again)"
            actions.append({"label": label, "href": "#/resumes"})
        if not records["opportunities"]:
            actions.append({"label": "Paste a job description", "href": "#/opportunities"})
        # Revoked sessions remain in history, but are not current learning actions.
        active_sessions = sum(1 for rec in records["sessions"] if not rec["data"].get("revocation"))
        if active_sessions:
            actions.append({"label": "Continue learning", "href": "#/learning"})
        state = workspace_ai.ai_state(user.id)  # UC-05: "enabled" or the block code
        on = state == "enabled"
        queue_items, truncated = queue(user.id, records)
        return {"counts": counts, "pending_evidence_review": approvals, "pending_approvals": approvals, "next_actions": actions,
                "pending_role_confirmations": unconfirmed, "undecided_sections": undecided,
                "sections_needing_resolution": resolve,
                "ai": state,
                "status": "ai_assisted_workspace" if on else "local_manual_workspace",
                "provider": "configured" if on else state,
                "renderer": capabilities(user.id)["renderer"],
                "queue": queue_items, "queue_truncated": truncated}

    @router.get("/metrics/pilot")
    def read_pilot_metrics(user=Depends(current_user)):
        return pilot_metrics(user.id)

    return router
