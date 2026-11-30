from fastapi.testclient import TestClient
from forge_resume.main import app

def test_capabilities_do_not_select_provisional_fde_or_announce_provider():
    response = TestClient(app).get("/api/workspace/capabilities")
    assert response.status_code == 200
    data = response.json()
    assert data["egress_enabled"] is False
    assert data["lenses"][2]["selectable"] is False
    assert data["features"]["automatic_apply"] is False

def test_summary_is_grounded_in_empty_storage():
    response = TestClient(app).get("/api/workspace/summary")
    assert response.status_code == 200
    data = response.json()
    assert all(value == 0 for value in data["counts"].values())
    assert data["pending_evidence_review"] == 0


def test_today_revoked_session_kept_in_history_but_not_current_action():
    from forge_resume import workspace_store as store
    client = TestClient(app)
    session = store.create(1, "session", {"title": "Local lesson"})
    active = client.get("/api/workspace/summary").json()
    assert active["counts"]["sessions"] == 1
    assert any(a["label"] == "Continue learning" for a in active["next_actions"])
    store.update(1, "session", session["id"], session["revision"], {"title": "Local lesson", "revocation": {"scope": "session"}})
    revoked = client.get("/api/workspace/summary").json()
    assert revoked["counts"]["sessions"] == 1
    assert not any(a["label"] == "Continue learning" for a in revoked["next_actions"])
