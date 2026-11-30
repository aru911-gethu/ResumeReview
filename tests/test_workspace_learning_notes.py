"""Typed owner annotations: source identity, privacy, atomic revisions and preservation."""
import pytest
from forge_resume import workspace_store
from test_workspace_learning import client, _session, _as, _match, _revoke, TRANSCRIPT, CODE


def citation(session, role="transcript"):
    source = session["data"]["versions"][-1][role]
    return {"source_id": source["source_id"], "sha256": source["sha256"],
            "session_version": session["data"]["current_version"], "source": role,
            "start": 2, "end": 2,
            "quote": "Idempotency keys stop duplicate side effects." if role == "transcript" else "return call()"}


@pytest.mark.parametrize("kind", ["note", "bookmark", "glossary", "question", "correction", "pinned_summary"])
def test_typed_notes_preserve_exact_text_and_user_authorship(client, kind):
    session = _session(client)
    url = f"/api/workspace/sessions/{session['id']}"
    text = "  A personal correction with $& and café. \n"
    response = client.post(f"{url}/notes", json={"text": text, "note_type": kind, "title": "Idempotency",
                                                "citation": citation(session)},
                           headers=_match(session["revision"]))
    assert response.status_code == 200, response.text
    note = response.json()
    assert note["data"]["text"] == text and note["data"]["note_type"] == kind
    assert note["data"]["publication"] == "private" and note["data"]["authorship"] == "owner"
    assert note["derived"]["interpretation"] == "user_authored_not_verified"
    assert note["derived"]["counts_as_work_evidence"] is False
    assert note["derived"]["source_check"] == "passed"
    assert note["session_revision"] == session["revision"] + 1
    loaded = client.get(url, headers=_as(1)).json()
    assert loaded["derived"]["notes"][0]["data"] == note["data"]
    assert loaded["revision"] == note["session_revision"]
    assert workspace_store.list_records(1, "evidence") == []


def test_note_preconditions_owner_and_atomic_revision_invalidation(client):
    session = _session(client, publication="public")
    url = f"/api/workspace/sessions/{session['id']}"
    body = {"text": "A note"}
    assert client.post(f"{url}/notes", json=body, headers=_as(2)).status_code == 404
    assert client.post(f"{url}/notes", json=body, headers=_as(1)).status_code == 428
    assert client.post(f"{url}/notes", json=body, headers=_match(99)).status_code == 412
    first = client.post(f"{url}/notes", json=body, headers=_match(session["revision"]))
    assert first.status_code == 200, first.text
    assert client.post(f"{url}/notes", json=body, headers=_match(session["revision"])).status_code == 412
    assert len(workspace_store.list_records(1, "session_note")) == 1
    assert client.get(f"{url}/export", headers=_match(session["revision"])).status_code == 412
    assert client.get(f"{url}/export", headers=_match(first.json()["session_revision"])).status_code == 200


@pytest.mark.parametrize("change", [
    {"note_type": "bookmark"}, {"note_type": "glossary"}, {"text": "  "},
    {"text": "private key AKIAABCDEFGHIJKLMNOP"}, {"title": "a\x00b"},
    {"citation": {"start": True}}, {"note_type": "generated_fact"},
])
def test_invalid_note_never_creates_partial_records(client, change):
    session = _session(client)
    response = client.post(f"/api/workspace/sessions/{session['id']}/notes",
                           json={"text": "x", **change}, headers=_match(session["revision"]))
    assert response.status_code == 422, response.text
    assert workspace_store.list_records(1, "session_note") == []
    assert workspace_store.get(1, "session", session["id"])["revision"] == session["revision"]


@pytest.mark.parametrize("change", [{"source_id": "foreign"}, {"sha256": "wrong"}, {"session_version": 2},
                                      {"start": 999}, {"quote": "not in source"}])
def test_note_citation_rejects_wrong_identity_and_quote(client, change):
    session = _session(client)
    response = client.post(f"/api/workspace/sessions/{session['id']}/notes", json={
        "text": "A bookmark", "note_type": "bookmark", "citation": {**citation(session), **change}},
        headers=_match(session["revision"]))
    assert response.status_code in (409, 422), response.text
    assert workspace_store.list_records(1, "session_note") == []


def test_notes_survive_source_changes_but_old_public_annotations_are_not_exported(client):
    session = _session(client, publication="public")
    url = f"/api/workspace/sessions/{session['id']}"
    created = client.post(f"{url}/notes", json={"text": "OLD-PUBLIC-ANNOTATION", "note_type": "correction",
                                               "publication": "public", "citation": citation(session)},
                          headers=_match(session["revision"])).json()
    note_data = created["data"]
    assert "OLD-PUBLIC-ANNOTATION" in client.get(f"{url}/export", headers=_as(1)).text
    second = client.post(f"{url}/versions", json={"text": TRANSCRIPT + "\nChanged.", "code": CODE},
                         headers=_match(created["session_revision"]))
    assert second.status_code == 200, second.text
    preserved = second.json()["derived"]["notes"][0]
    assert preserved["data"] == note_data
    assert preserved["derived"]["stale"] is True and preserved["derived"]["needs_review"] is True
    assert "OLD-PUBLIC-ANNOTATION" not in client.get(f"{url}/export", headers=_as(1)).text
    assert workspace_store.history(1, "session_note", created["id"])[0]["data"] == note_data
    old_citation = client.post(f"{url}/notes", json={"text": "do not rebind", "citation": citation(session)},
                               headers=_match(second.json()["revision"]))
    assert old_citation.status_code == 409


def test_revoked_annotation_keeps_personal_text_but_withholds_cited_quote(client):
    session = _session(client, publication="public")
    url = f"/api/workspace/sessions/{session['id']}"
    note = client.post(f"{url}/notes", json={"text": "My personal correction", "note_type": "correction",
                                            "citation": citation(session)},
                       headers=_match(session["revision"])).json()
    session = client.get(url, headers=_as(1)).json()
    source_id = note["data"]["span"]["source_id"]
    revoked = _revoke(client, session, path=f"sources/{source_id}/revoke")
    assert revoked.status_code == 200, revoked.text
    visible = revoked.json()["derived"]["notes"][0]
    assert visible["data"]["text"] == "My personal correction"
    assert visible["data"]["span"]["quotes"][0]["quote"] is None
    assert visible["derived"]["invalidated"] is True
    assert visible["derived"]["source_check"] == "withheld_source_revoked"
    assert workspace_store.get(1, "session_note", note["id"])["data"] == note["data"]
    assert client.get(f"{url}/export", headers=_as(1)).status_code == 403


def test_annotation_write_rolls_back_if_session_revision_commit_fails(client, monkeypatch):
    session = _session(client)
    original = workspace_store.mutate
    def fail_session(owner, kind, *args, **kwargs):
        if kind == "session":
            raise workspace_store.DomainError(409, "simulated commit failure")
        return original(owner, kind, *args, **kwargs)
    monkeypatch.setattr(workspace_store, "mutate", fail_session)
    response = client.post(f"/api/workspace/sessions/{session['id']}/notes", json={"text": "must rollback"},
                           headers=_match(session["revision"]))
    assert response.status_code == 409
    assert workspace_store.list_records(1, "session_note") == []
    assert workspace_store.get(1, "session", session["id"])["revision"] == session["revision"]


def test_legacy_plain_note_remains_readable_and_private(client):
    session = _session(client)
    old = workspace_store.create(1, "session_note", {"session_id": session["id"], "session_version": 1,
                                                      "text": "Exact old note $&", "publication": "private",
                                                      "label": "user_note"})
    loaded = client.get(f"/api/workspace/sessions/{session['id']}", headers=_as(1)).json()
    assert loaded["derived"]["notes"][0]["data"] == old["data"]
    assert loaded["derived"]["notes"][0]["derived"]["source_check"] == "not_applicable"


def test_unknown_legacy_note_version_is_not_rebound_or_exported(client):
    session = _session(client, publication="public")
    old = workspace_store.create(1, "session_note", {"session_id": session["id"],
                                 "text": "UNVERIFIED-LEGACY", "publication": "public"})
    url = f"/api/workspace/sessions/{session['id']}"
    loaded = client.get(url, headers=_as(1)).json()["derived"]["notes"][0]
    assert loaded["data"] == old["data"]
    assert loaded["derived"]["needs_review"] is True
    assert "version unavailable" in loaded["derived"]["source_check"]
    assert "UNVERIFIED-LEGACY" not in client.get(f"{url}/export", headers=_as(1)).text
