"""Source identity prevents concept citations from silently moving to a newer version."""
import pytest

from test_workspace_learning import client, _session, _as, _match, TRANSCRIPT, CODE
from forge_resume import workspace_store


@pytest.mark.parametrize("updated_quote", ["Idempotency keys stop duplicate side effects.", "This source was revised."])
def test_matching_quote_from_different_source_version_is_not_silently_rebound(client, updated_quote):
    session = _session(client)
    sid = session["id"]
    source = session["data"]["versions"][0]["transcript"]
    body = {"name": "idempotency", "session_id": sid, "source": "transcript", "source_start": 2,
            "source_end": 2, "quote": "Idempotency keys stop duplicate side effects.",
            "source_id": source["source_id"], "source_sha256": source["sha256"], "session_version": 1}
    partial = {k: v for k, v in body.items() if k != "source_id"}
    assert client.post("/api/workspace/concepts", json=partial, headers=_as(1)).status_code == 422
    updated_text = TRANSCRIPT.replace(body["quote"], updated_quote)
    version = client.post(f"/api/workspace/sessions/{sid}/versions", json={"text": updated_text, "code": CODE},
                          headers=_match(session["revision"]))
    assert version.status_code == 200, version.text
    response = client.post("/api/workspace/concepts", json=body, headers=_as(1))
    assert response.status_code == 409 and "citation identity changed" in response.json()["detail"]
    assert workspace_store.list_records(1, "concept") == []
    current = version.json()["data"]["versions"][-1]["transcript"]
    correct = {**body, "quote": updated_quote, "source_id": current["source_id"],
               "source_sha256": current["sha256"], "session_version": 2}
    saved = client.post("/api/workspace/concepts", json=correct, headers=_as(1))
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["span"]["source_id"] == current["source_id"]
    assert saved.json()["data"]["span"]["session_version"] == 2
