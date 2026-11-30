"""Today and capability views over the same owner-scoped domain records.

No count is a job-market, ATS, hiring, or mastery estimate. A missing renderer
or disabled provider is surfaced as a blocked capability, never inferred ready.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from . import workspace_ai, workspace_store as store

KINDS = {"evidence": "evidence", "opportunities": "opportunity", "resumes": "resume", "applications": "application", "sessions": "session", "concepts": "concept", "practice": "practice", "bridge": "bridge"}


def capabilities():
    try:
        from . import workspace_render
        renderer = workspace_render.renderer_status()
    except (ImportError, AttributeError):
        renderer = {"available": False, "reason": "renderer_unavailable"}
    return {
        "egress_enabled": False,
        "provider": {"configured": False, "reason": "blocked_egress_not_configured"},
        "egress_reason": "blocked_egress_not_configured",
        "lenses": [
            {"id": "technical-program-manager", "label": "Technical Program Manager", "selectable": True},
            {"id": "technical-product-manager", "label": "Technical Product Manager", "selectable": True},
            {"id": "forward-deployed-engineer", "label": "Forward Deployed Engineer (provisional)", "selectable": False,
             "provisional_fields": ["role meaning", "engineering rubric"], "unsupported_dimensions": ["hands-on engineering readiness"]},
        ],
        "renderer": renderer,
        "features": {"manual_career": True, "manual_learning": True,
                     "external_models": False, "automatic_apply": False,
                     "automatic_crawling": False, "fde_rubric": False,
                     "validated_pdf_release": renderer.get("state") == "reachable"},
    }


def build_router(current_user):
    router = APIRouter(prefix="/api/workspace", tags=["workspace"])

    @router.get("/capabilities")
    def get_capabilities(user=Depends(current_user)):
        return capabilities()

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
        return {"counts": counts, "pending_evidence_review": approvals, "pending_approvals": approvals, "next_actions": actions,
                "pending_role_confirmations": unconfirmed, "undecided_sections": undecided,
                "sections_needing_resolution": resolve,
                "ai": workspace_ai.ai_state(user.id),  # UC-05: "enabled" or the block code
                "status": "local_manual_workspace", "provider": "blocked_egress_not_configured",
                "renderer": capabilities()["renderer"]}

    return router
