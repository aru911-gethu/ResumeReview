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


GRANT = {"enabled": True, "purposes": ["fit", "tailor"], "data_classes": ["jd_public", "career_private"],
         "daily_request_cap": 5, "daily_token_cap": 100_000}


def test_capabilities_follow_the_owners_grant(monkeypatch):
    import json
    from forge_resume import usersettings

    client = TestClient(app)
    before = client.get("/api/workspace/capabilities").json()
    assert before["egress_enabled"] is False and before["features"]["external_models"] is False
    assert before["egress_reason"] == "blocked_egress_not_configured"
    monkeypatch.setattr(usersettings, "get_api_key", lambda uid: "owner-key")
    assert client.put("/api/workspace/ai", json=GRANT).status_code == 200
    after = client.get("/api/workspace/capabilities").json()
    assert after["egress_enabled"] is True and after["features"]["external_models"] is True
    assert after["provider"] == {"configured": True, "reason": None} and after["egress_reason"] is None
    text = json.dumps(after).lower()
    for name in ("anthropic", "claude", "openai", "subscription", "owner-key", "backend"):
        assert name not in text


def test_summary_status_and_provider_are_derived(monkeypatch):
    from forge_resume import usersettings

    client = TestClient(app)
    off = client.get("/api/workspace/summary").json()
    assert off["status"] == "local_manual_workspace" and off["provider"] == "blocked_egress_not_configured"
    monkeypatch.setattr(usersettings, "get_api_key", lambda uid: "owner-key")
    client.put("/api/workspace/ai", json=GRANT)
    on = client.get("/api/workspace/summary").json()
    assert on["status"] == "ai_assisted_workspace" and on["provider"] == "configured"
