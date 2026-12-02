"""Registers background handlers (UC-10 R4). Called by main.py and workspace_worker.py.

The web process and the worker must register the same set, or a task accepted by one fails as
`handler_not_registered` in the other. A model handler stores its result under a key derived from its inputs and
returns the stored result when that key exists, so a retry cannot pay twice; otherwise give it max_attempts=1.
"""
from . import workspace_ops as ops


def register_all() -> None:
    """Safe to call twice: register_handler replaces an entry of the same kind."""
    # S2.3 adds: ops.register_handler("discovery.rank", _rank, uses_model=True, purpose="rank", max_attempts=1)
    # S2.4 adds: ops.register_handler("discovery.daily_check", _daily_check)
    _ = ops
