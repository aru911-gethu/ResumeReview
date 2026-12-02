"""Today and capability views over the same owner-scoped domain records.

No count is a job-market, ATS, hiring, or mastery estimate. A missing renderer
or disabled provider is surfaced as a blocked capability, never inferred ready.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from . import workspace_ai, workspace_store as store

KINDS = {"evidence": "evidence", "opportunities": "opportunity", "resumes": "resume", "applications": "application", "sessions": "session", "concepts": "concept", "practice": "practice", "bridge": "bridge"}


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
                     "automatic_crawling": False,              # nothing runs unattended before S2.4
                     "network_discovery": discovery.network_sources_active(owner) if owner is not None else False,
                     # Owner decision O2 (UC-09 S1.3): may an unconfirmed fact support a fit match?
                     "unconfirmed_facts_in_fit": settings.allow_unconfirmed_facts_in_fit,
                     "fde_rubric": False,
                     "validated_pdf_release": renderer.get("state") == "reachable"},
    }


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
        return {"counts": counts, "pending_evidence_review": approvals, "pending_approvals": approvals, "next_actions": actions,
                "pending_role_confirmations": unconfirmed, "undecided_sections": undecided,
                "sections_needing_resolution": resolve,
                "ai": state,
                "status": "ai_assisted_workspace" if on else "local_manual_workspace",
                "provider": "configured" if on else state,
                "renderer": capabilities(user.id)["renderer"]}

    return router
