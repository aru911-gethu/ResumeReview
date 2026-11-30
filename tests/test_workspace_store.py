"""Workspace storage invariants; per-test temp directory from conftest."""
import sqlite3
import pytest
from forge_resume import workspace_store as store

def test_owner_history_and_literal_round_trip():
    rec = store.create(1, "evidence", {"text": "literal $& café"})
    assert store.get(1, "evidence", rec["id"])["data"]["text"] == "literal $& café"
    assert store.list_records(2, "evidence") == []
    with pytest.raises(store.DomainError) as failure:
        store.get(2, "evidence", rec["id"])
    assert failure.value.status == 404
    assert len(store.events(1)) == 1
    assert store.events(2) == []

def test_missing_and_stale_preconditions_preserve_committed_data():
    rec = store.create(1, "resume", {"text": "original"})
    with pytest.raises(store.DomainError) as failure:
        store.update(1, "resume", rec["id"], None, {"text": "lost"})
    assert failure.value.status == 428
    current = store.mutate(1, "resume", rec["id"], 1, lambda data: {**data, "text": "literal $&"})
    assert current["revision"] == 2
    with pytest.raises(store.DomainError) as failure:
        store.update(1, "resume", rec["id"], 1, {"text": "stale"})
    assert failure.value.status == 412
    assert store.get(1, "resume", rec["id"])["data"]["text"] == "literal $&"
    assert [entry["revision"] for entry in store.history(1, "resume", rec["id"])] == [1, 2]

def test_atomic_rollback_and_immutable_audit():
    rec = store.create(1, "resume", {"text": "original"})
    with pytest.raises(ValueError):
        with store.transaction():
            store.update(1, "resume", rec["id"], 1, {"text": "not committed"})
            store.create(1, "application", {"stage": "applied"})
            raise ValueError("interrupt")
    assert store.get(1, "resume", rec["id"])["revision"] == 1
    assert store.list_records(1, "application") == []
    assert len(store.events(1)) == 1
    with sqlite3.connect(store.db_path()) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM revisions WHERE record_id=?", (rec["id"],))
