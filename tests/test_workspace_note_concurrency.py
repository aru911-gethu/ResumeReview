"""Real concurrent HTTP note writes and export against temporary SQLite data."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from test_workspace_learning import client, _session, _as, _match
from forge_resume import workspace_store


def test_parallel_note_writes_cannot_both_use_same_session_revision(client):
    session = _session(client, publication="public")
    url = f"/api/workspace/sessions/{session['id']}"
    barrier = Barrier(2)
    def create(text):
        barrier.wait(timeout=10)
        response = client.post(f"{url}/notes", json={"text": text, "publication": "public"},
                               headers=_match(session["revision"]))
        return response.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(create, ("FIRST", "SECOND")))
    assert sorted(statuses) == [200, 412]
    notes = workspace_store.list_records(1, "session_note")
    assert len(notes) == 1
    assert workspace_store.get(1, "session", session["id"])["revision"] == session["revision"] + 1
    assert client.get(f"{url}/export", headers=_match(session["revision"])).status_code == 412
    assert notes[0]["data"]["text"] in client.get(f"{url}/export", headers=_as(1)).text


def test_export_and_note_write_return_one_serialized_snapshot(client):
    session = _session(client, publication="public")
    url = f"/api/workspace/sessions/{session['id']}"
    barrier = Barrier(2)
    def export():
        barrier.wait(timeout=10)
        return client.get(f"{url}/export", headers=_match(session["revision"]))
    def create():
        barrier.wait(timeout=10)
        return client.post(f"{url}/notes", json={"text": "SERIALIZED-NOTE", "publication": "public"},
                           headers=_match(session["revision"]))
    with ThreadPoolExecutor(max_workers=2) as pool:
        future_export = pool.submit(export)
        future_create = pool.submit(create)
        result, added = future_export.result(), future_create.result()
    assert added.status_code == 200
    assert result.status_code in (200, 412)
    if result.status_code == 200:
        assert "SERIALIZED-NOTE" not in result.text
    assert "SERIALIZED-NOTE" in client.get(f"{url}/export", headers=_match(added.json()["session_revision"])).text
