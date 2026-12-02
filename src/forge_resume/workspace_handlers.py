"""Registers background handlers (UC-10 R4). Called by main.py and workspace_worker.py.

The web process and the worker must register the same set, or a task accepted by one fails as
`handler_not_registered` in the other. A model handler stores its result under a key derived from its inputs and
returns the stored result when that key exists, so a retry cannot pay twice; otherwise give it max_attempts=1.
"""
from . import workspace_ops as ops


def _rank(owner: int, input_ids: list[str], task: dict) -> dict:
    """UC-11 S2.3: the AI opinion for one search (input: the intent id). Its cache makes a repeat free."""
    from . import llm, workspace_discovery as discovery

    result = discovery.model_rank(owner, input_ids[0]) if input_ids else {}
    if result.get("state") == "degraded":
        raise llm.EgressBlocked(result["reason"])       # execute fails the task with this code and never retries it
    return {"result_ids": [result["record_id"]] if result.get("record_id") else []}


def _daily_check(owner: int, input_ids: list[str], task: dict) -> dict:
    """UC-11 S2.4: the scheduled check of every due source, then the manual-check reminders. No model."""
    from . import workspace_discovery as discovery

    check = discovery.check_sources(owner, force=False, trigger="scheduled")
    discovery.catch_up(owner)
    return {"result_ids": [check["id"]]}


def register_all() -> None:
    """Safe to call twice: register_handler replaces an entry of the same kind."""
    ops.register_handler("discovery.rank", _rank, uses_model=True, purpose="rank", max_attempts=1)
    ops.register_handler("discovery.daily_check", _daily_check, max_attempts=2)
