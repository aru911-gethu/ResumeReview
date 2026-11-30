"""Learning workspace: source spans, honest provenance, practice validity and learning-only bridge."""

import hashlib
import re

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from forge_resume import auth, workspace_store
from forge_resume.config import settings
from forge_resume.workspace_learning import build_router

TRANSCRIPT = "\n".join([
    "[00:01:00] Teacher: Today we make the consumer safe to retry.",
    "[00:02:00] Teacher: Idempotency keys stop duplicate side effects.",
    "[00:03:00] Teacher: Here we add a retry.",
    "[00:04:00] Teacher: Now see what happens on screen.",
    "[00:05:00] Teacher: The dispatch function sends the batch.",
    "[00:06:00] Teacher: Look at this dispatch helper.",
])
CODE = "\n".join([
    "def retry_with_backoff(call):",
    "    return call()",
    "",
    "def retry_once(call):",
    "    return call()",
    "",
    "def dispatch(batch):",
    "    return batch",
])


def _current_user(x_user: int = Header(default=1)):
    return auth.User(id=x_user, username=f"u{x_user}", role="user")


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(build_router(_current_user))
    return TestClient(app)


def _as(user):
    return {"x-user": str(user)}


def _match(revision, user=1):
    return {**_as(user), "If-Match": f'"{revision}"'}


def _session(client, user=1, **extra):
    body = {"title": "Retries", "text": TRANSCRIPT, "code": CODE, "publication": "private", **extra}
    resp = client.post("/api/workspace/sessions", json=body, headers=_as(user))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _concept(client, session_id, user=1, start=2, end=2, quote="Idempotency keys stop duplicate side effects."):
    resp = client.post("/api/workspace/concepts", headers=_as(user), json={
        "name": "idempotency", "skill_id": "skill-idempotency", "session_id": session_id,
        "source_start": start, "source_end": end, "quote": quote})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _practice(client, concept_id, user=1, **extra):
    body = {"concept_id": concept_id, "mode": "concept", "prompt": "Why use idempotency keys?",
            "expected_points": ["they stop duplicate side effects"], "source_start": 2, "source_end": 2,
            "quotes": ["duplicate side effects"], **extra}
    return client.post("/api/workspace/practice", json=body, headers=_as(user))


def _ready_item(client):
    session = _session(client)
    concept = _concept(client, session["id"])
    item = _practice(client, concept["id"]).json()
    reviewed = client.post(f"/api/workspace/practice/{item['id']}/rubric-review",
                           json={"decision": "confirm"}, headers=_match(item["revision"]))
    assert reviewed.status_code == 200, reviewed.text
    return session, concept, reviewed.json()


def _attempt(client, item_id, **body):
    resp = client.post(f"/api/workspace/practice/{item_id}/attempts",
                       json={"answer": "Keys make a repeated request a no-op.", **body}, headers=_as(1))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _review(client, item_id, attempt_id, verdict="meets", points=(0,)):
    resp = client.post(f"/api/workspace/practice/{item_id}/attempts/{attempt_id}/review",
                       json={"verdict": verdict, "points_met": list(points)}, headers=_as(1))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _stage(client, concept_id):
    return client.get(f"/api/workspace/concepts/{concept_id}", headers=_as(1)).json()["derived"]["assessment"]


def test_session_stores_exact_immutable_source_with_hash_and_lines(client):
    text = "line one\r\nline two\r\n"
    session = _session(client, text=text, code=None)
    transcript = session["derived"]["sources"][0]
    assert transcript["sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert transcript["text"] == text and transcript["line_count"] == 2
    assert session["data"]["executed"] is False and session["data"]["model_calls"] == 0
    assert session["derived"]["analysis"]["generated_walkthrough"]["status"] == "not_configured"


def test_code_version_requires_supplied_code_on_create_and_new_version(client):
    before = workspace_store.list_records(1, "session_source")
    rejected = client.post("/api/workspace/sessions", json={
        "title": "No code", "text": TRANSCRIPT, "code_version": "commit-1"}, headers=_as(1))
    assert rejected.status_code == 422 and "code_version requires" in rejected.json()["detail"]
    assert workspace_store.list_records(1, "session_source") == before

    session = _session(client, code=None)
    version = client.post(f"/api/workspace/sessions/{session['id']}/versions",
                          json={"text": TRANSCRIPT + "\nChanged", "code_version": "commit-2"},
                          headers=_match(session["revision"]))
    assert version.status_code == 422 and "code_version requires" in version.json()["detail"]
    unchanged = client.get(f"/api/workspace/sessions/{session['id']}", headers=_as(1)).json()
    assert unchanged["revision"] == session["revision"]
    assert unchanged["data"]["current_version"] == 1

    with_code = client.post(f"/api/workspace/sessions/{session['id']}/versions",
                            json={"text": TRANSCRIPT + "\nChanged", "code": CODE,
                                  "code_version": "commit-3"}, headers=_match(session["revision"]))
    assert with_code.status_code == 200, with_code.text
    assert with_code.json()["data"]["versions"][-1]["code_version"] == "commit-3"


def test_new_version_keeps_old_source_and_flags_dependents_stale(client):
    session = _session(client)
    concept = _concept(client, session["id"])
    old_source = concept["data"]["span"]["source_id"]
    resp = client.post(f"/api/workspace/sessions/{session['id']}/versions",
                       json={"text": TRANSCRIPT + "\nExtra line.", "code": CODE}, headers=_match(session["revision"]))
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["current_version"] == 2
    assert workspace_store.get(1, "session_source", old_source)["revision"] == 1
    assert client.get(f"/api/workspace/concepts/{concept['id']}", headers=_as(1)).json()["derived"]["stale"] is True
    assert _practice(client, concept["id"]).status_code == 409


def test_exact_historical_source_read_and_revocation_scope(client):
    session = _session(client)
    sid = session["id"]
    original = session["data"]["versions"][0]["transcript"]["source_id"]
    second = client.post(f"/api/workspace/sessions/{sid}/versions",
                         json={"text": "A different first line\nSecond", "code": CODE},
                         headers=_match(session["revision"]))
    assert second.status_code == 200, second.text
    latest = second.json()
    current = latest["data"]["versions"][1]["transcript"]["source_id"]
    path = f"/api/workspace/sessions/{sid}/sources/{original}"
    historical = client.get(path, headers=_as(1))
    assert historical.status_code == 200, historical.text
    assert historical.json()["data"]["text"] == TRANSCRIPT
    assert historical.json()["session_version"] == 1
    assert historical.json()["current_version"] == 2
    assert historical.json()["data"]["sha256"] == hashlib.sha256(TRANSCRIPT.encode("utf-8")).hexdigest()
    assert client.get(path, headers=_as(2)).status_code == 404
    other = _session(client)
    assert client.get(f"/api/workspace/sessions/{other['id']}/sources/{original}", headers=_as(1)).status_code == 404
    revoked = client.post(f"/api/workspace/sessions/{sid}/sources/{original}/revoke",
                          json={"reason": "remove this old source", "confirm": True},
                          headers=_match(latest["revision"]))
    assert revoked.status_code == 200, revoked.text
    denied = client.get(path, headers=_as(1))
    assert denied.status_code == 403 and "source_revoked" in denied.json()["detail"]
    still_current = client.get(f"/api/workspace/sessions/{sid}/sources/{current}", headers=_as(1))
    assert still_current.status_code == 200 and still_current.json()["session_version"] == 2
    whole = client.post(f"/api/workspace/sessions/{sid}/revoke",
                        json={"reason": "remove session", "confirm": True},
                        headers=_match(revoked.json()["revision"]))
    assert whole.status_code == 200, whole.text
    assert client.get(f"/api/workspace/sessions/{sid}/sources/{current}", headers=_as(1)).status_code == 403


def test_concept_span_is_mechanically_quote_checked(client):
    session = _session(client)
    concept = _concept(client, session["id"])
    span = concept["data"]["span"]
    assert span["lines"] == [2, 2] and span["label"] == "stated"
    assert span["sha256"] == hashlib.sha256(TRANSCRIPT.encode("utf-8")).hexdigest()
    assert span["quotes"][0]["quote_check"] == "exact_match"
    assert "not_verified" in span["interpretation"]
    base = {"name": "x", "session_id": session["id"], "source_start": 2, "source_end": 2}
    bad_quote = client.post("/api/workspace/concepts", headers=_as(1), json={**base, "quote": "retries three times"})
    assert bad_quote.status_code == 422 and "quote_not_in_span" in bad_quote.json()["detail"]
    out_of_range = client.post("/api/workspace/concepts", headers=_as(1),
                               json={**base, "source_end": 99, "quote": "Idempotency"})
    assert out_of_range.status_code == 422
    code_concept = client.post("/api/workspace/concepts", headers=_as(1), json={
        "name": "dispatch", "session_id": session["id"], "source": "code", "source_start": 7, "source_end": 8,
        "quote": "def dispatch(batch):"}).json()
    assert code_concept["data"]["span"]["label"] == "observed_in_source"
    assert code_concept["data"]["span"]["static_analysis_only"] is True


def test_exposure_is_distinct_from_assessment_and_work_use(client):
    concept = _concept(client, _session(client)["id"])
    derived = concept["derived"]
    assert derived["exposure"]["count"] == 1
    assert derived["assessment"]["stage"] == "introduced"
    assert derived["assessment"]["independent_valid_attempt_ids"] == []
    assert derived["work_use"]["status"] == "not_tracked_by_learning"


def test_references_unresolved_ambiguous_and_supported(client):
    refs = {r["line"]: r for r in _session(client)["derived"]["analysis"]["references"]}
    assert refs[3]["state"] == "ambiguous" and refs[3]["chosen"] is None
    assert {c["symbol"] for c in refs[3]["candidates"]} >= {"retry_with_backoff", "retry_once"}
    assert all(c["label"] == "inferred" for c in refs[3]["candidates"])
    assert refs[4]["state"] == "unresolved" and "on-screen" in refs[4]["reason"]
    assert refs[6]["state"] == "supported" and refs[6]["chosen"]["symbol"] == "dispatch"


def test_screen_reference_without_code_stays_unresolved_and_unknowns_are_listed(client):
    analysis = _session(client, code=None, text="Teacher: see what happens on screen")["derived"]["analysis"]
    assert [r["state"] for r in analysis["references"]] == ["unresolved"]
    assert analysis["references"][0]["candidates"] == []
    assert any(u.startswith("timestamps: unknown") for u in analysis["unknowns"])
    assert any(u.startswith("runtime behaviour: not observed") for u in analysis["unknowns"])
    with_code = _session(client)["derived"]["analysis"]
    assert with_code["code_mapping_confidence"] == "low"
    assert all(s["label"] == "stated" for s in with_code["transcript_segments"])
    assert all(s["label"] == "observed_in_source" for s in with_code["code_symbols"])


def test_inferred_or_unresolved_content_cannot_be_quizzed_as_fact(client):
    session = _session(client)
    concept = _concept(client, session["id"])
    wrong = _practice(client, concept["id"], quotes=["the teacher observed three retries"])
    assert wrong.status_code == 422 and "quote_not_in_span" in wrong.json()["detail"]
    missing = _practice(client, concept["id"], quotes=[])
    assert missing.status_code == 422 and "quotes required" in missing.json()["detail"]
    unresolved = _practice(client, concept["id"], source_start=3, source_end=4, quotes=["Here we add a retry."])
    assert unresolved.status_code == 422 and "unresolved teacher reference" in unresolved.json()["detail"]
    hypothetical = _practice(client, concept["id"], source_start=3, source_end=4, quotes=[], basis="hypothetical")
    assert hypothetical.status_code == 200
    item = hypothetical.json()
    assert item["data"]["label"] == "hypothetical scenario"
    assert "hypothetical item is practice-only" in item["derived"]["eligibility_issues"]
    confirm = client.post(f"/api/workspace/practice/{item['id']}/rubric-review",
                          json={"decision": "confirm"}, headers=_match(item["revision"]))
    assert confirm.status_code == 409


def test_unreviewed_rubric_gives_no_mastery_even_with_meets(client):
    session = _session(client)
    concept = _concept(client, session["id"])
    item = _practice(client, concept["id"]).json()
    attempt = _attempt(client, item["id"])
    assert attempt["data"]["grading"] == "not_graded"
    _review(client, item["id"], attempt["id"])
    assessment = _stage(client, concept["id"])
    assert assessment["stage"] == "introduced" and assessment["insufficient_evidence"] is True
    assert "rubric not reviewed" in assessment["excluded_attempts"][0]["reasons"]


def test_valid_first_attempt_can_explain_but_reveal_repeat_hint_cannot(client):
    _, concept, item = _ready_item(client)
    revealed = _attempt(client, item["id"], revealed=True)
    assert revealed["derived"]["revealed_points"] == ["they stop duplicate side effects"]
    repeat = _attempt(client, item["id"])
    assert repeat["data"]["after_reveal"] is True and repeat["data"]["independent"] is False
    _review(client, item["id"], revealed["id"])
    _review(client, item["id"], repeat["id"])
    assessment = _stage(client, concept["id"])
    assert assessment["stage"] == "introduced" and assessment["independent_valid_attempt_ids"] == []
    reasons = {e["attempt_id"]: e["reasons"] for e in assessment["excluded_attempts"]}
    assert "answer revealed" in reasons[revealed["id"]]
    assert "repeat after the answer was revealed" in reasons[repeat["id"]]

    second = _practice(client, concept["id"]).json()
    second = client.post(f"/api/workspace/practice/{second['id']}/rubric-review", json={"decision": "confirm"},
                         headers=_match(second["revision"])).json()
    hinted = _attempt(client, second["id"], hinted=True)
    _review(client, second["id"], hinted["id"])
    assert _stage(client, concept["id"])["stage"] == "introduced"

    third = _practice(client, concept["id"]).json()
    third = client.post(f"/api/workspace/practice/{third['id']}/rubric-review", json={"decision": "confirm"},
                        headers=_match(third["revision"])).json()
    clean = _attempt(client, third["id"])
    _review(client, third["id"], clean["id"])
    assessment = _stage(client, concept["id"])
    assert assessment["stage"] == "can_explain" and assessment["independent_valid_attempt_ids"] == [clean["id"]]
    assert assessment["provisional"] is True


def test_dispute_excludes_until_resolved_and_history_is_kept(client):
    _, concept, item = _ready_item(client)
    attempt = _attempt(client, item["id"])
    _review(client, item["id"], attempt["id"])
    assert _stage(client, concept["id"])["stage"] == "can_explain"
    challenge = client.post(f"/api/workspace/practice/{item['id']}/challenge",
                            json={"reason": "rubric point too narrow", "attempt_id": attempt["id"]}, headers=_as(1)).json()
    assert _stage(client, concept["id"])["stage"] == "introduced"
    url = f"/api/workspace/practice/{item['id']}/challenges/{challenge['id']}/resolve"
    assert client.post(url, json={"outcome": "changed"}, headers=_as(1)).status_code == 428
    assert client.post(url, json={"outcome": "changed"}, headers=_match(challenge["revision"])).status_code == 200
    assessment = _stage(client, concept["id"])
    assert assessment["stage"] == "introduced"
    assert "review superseded by a dispute; needs a new review" in assessment["excluded_attempts"][0]["reasons"]
    _review(client, item["id"], attempt["id"], verdict="partial", points=())
    view = client.get(f"/api/workspace/practice/{item['id']}", headers=_as(1)).json()["derived"]
    assert len(view["attempts"]) == 1 and len(view["reviews"]) == 2 and len(view["challenges"]) == 1
    assert view["challenges"][0]["data"]["status"] == "resolved"
    assert _stage(client, concept["id"])["stage"] == "introduced"


def test_dont_know_and_blank_attempts(client):
    _, _, item = _ready_item(client)
    blank = client.post(f"/api/workspace/practice/{item['id']}/attempts", json={"answer": "  "}, headers=_as(1))
    assert blank.status_code == 422
    unknown = _attempt(client, item["id"], answer="", dont_know=True)
    meets = client.post(f"/api/workspace/practice/{item['id']}/attempts/{unknown['id']}/review",
                        json={"verdict": "meets", "points_met": [0]}, headers=_as(1))
    assert meets.status_code == 422


def test_owner_isolation_returns_404(client):
    session, concept, item = _ready_item(client)
    attempt = _attempt(client, item["id"])
    bridge = client.post("/api/workspace/bridge", headers=_as(1), json={
        "concept_id": concept["id"], "wording": "Studied idempotency keys", "destination": "learning-note"}).json()
    for path in (f"/sessions/{session['id']}", f"/concepts/{concept['id']}", f"/practice/{item['id']}",
                 f"/bridge/{bridge['id']}", f"/sessions/{session['id']}/export"):
        assert client.get("/api/workspace" + path, headers=_as(2)).status_code == 404
    for kind in ("sessions", "concepts", "practice", "bridge"):
        assert client.get(f"/api/workspace/{kind}", headers=_as(2)).json() == []
    assert client.post("/api/workspace/concepts", headers=_as(2), json={
        "name": "x", "session_id": session["id"], "source_start": 2, "source_end": 2,
        "quote": "Idempotency"}).status_code == 404
    assert client.post(f"/api/workspace/practice/{item['id']}/attempts", json={"answer": "x"},
                       headers=_as(2)).status_code == 404
    assert client.post(f"/api/workspace/practice/{item['id']}/attempts/{attempt['id']}/review",
                       json={"verdict": "meets", "points_met": [0]}, headers=_as(2)).status_code == 404
    assert client.post(f"/api/workspace/sessions/{session['id']}/notes", json={"text": "x"},
                       headers=_as(2)).status_code == 404
    assert client.post(f"/api/workspace/bridge/{bridge['id']}/decision", json={"decision": "accept"},
                       headers=_match(bridge["revision"], user=2)).status_code == 404


def test_bridge_is_learning_only_and_never_mutates_career(client):
    _, concept, item = _ready_item(client)
    graph_file = settings.data_dir / "work_graph.json"
    url = "/api/workspace/bridge"
    base = {"concept_id": concept["id"], "destination": "learning-note"}
    for wording in ("Built a production retry service", "Studied retries for 3 years",
                    "Idempotency expert", "Assessed in practice: idempotency keys"):
        assert client.post(url, json={**base, "wording": wording}, headers=_as(1)).status_code == 422
    assert client.post(url, json={**base, "destination": "resume"}, headers=_as(1)).status_code == 422
    attempt = _attempt(client, item["id"])
    _review(client, item["id"], attempt["id"])
    proposal = client.post(url, json={**base, "wording": "Assessed in practice: idempotency keys"}, headers=_as(1)).json()
    assert proposal["data"]["status"] == "proposed" and proposal["data"]["career_effect"] == "none"
    decision = f"{url}/{proposal['id']}/decision"
    assert client.post(decision, json={"decision": "accept"}, headers=_as(1)).status_code == 428
    assert client.post(decision, json={"decision": "accept"}, headers=_match(99)).status_code == 412
    accepted = client.post(decision, json={"decision": "accept"}, headers=_match(proposal["revision"])).json()
    assert accepted["data"]["note"] == {"kind": "learning", "text": "Assessed in practice: idempotency keys",
                                        "publication": "private", "counts_as_work_evidence": False}
    assert [h["status"] for h in accepted["data"]["history"]] == ["proposed", "accepted"]
    assert client.post(decision, json={"decision": "reject"}, headers=_match(accepted["revision"])).status_code == 409
    assert not graph_file.exists()
    for kind in ("evidence", "opportunity", "resume", "application", "fact", "claim"):
        assert workspace_store.list_records(1, kind) == []
    learning_kinds = {"session", "session_source", "session_note", "concept", "practice", "practice_attempt",
                      "practice_review", "practice_challenge", "bridge"}
    assert {e["kind"] for e in workspace_store.events(1)} <= learning_kinds


def test_bridge_goes_stale_when_source_changes(client):
    session = _session(client)
    concept = _concept(client, session["id"])
    proposal = client.post("/api/workspace/bridge", headers=_as(1), json={
        "concept_id": concept["id"], "wording": "Self-study: idempotency keys", "destination": "learning-note"}).json()
    client.post(f"/api/workspace/sessions/{session['id']}/versions", json={"text": "changed"},
                headers=_match(session["revision"]))
    assert client.get(f"/api/workspace/bridge/{proposal['id']}", headers=_as(1)).json()["derived"]["stale"] is True
    assert client.post(f"/api/workspace/bridge/{proposal['id']}/decision", json={"decision": "accept"},
                       headers=_match(proposal["revision"])).status_code == 409


def test_export_requires_public_session_and_excludes_private_notes(client):
    session = _session(client)
    _concept(client, session["id"])
    url = f"/api/workspace/sessions/{session['id']}"
    private = client.post(f"{url}/notes", json={"text": "PRIV-0001 private work example"}, headers=_match(session["revision"]))
    assert private.status_code == 200, private.text
    public = client.post(f"{url}/notes", json={"text": "Shareable revision prompt", "publication": "public"},
                         headers=_match(private.json()["session_revision"]))
    assert public.status_code == 200, public.text
    session = client.get(url, headers=_as(1)).json()
    blocked = client.get(f"{url}/export", headers=_as(1))
    assert blocked.status_code == 403 and "private" in blocked.json()["detail"]
    assert client.post(f"{url}/publication", json={"publication": "public"}, headers=_as(1)).status_code == 428
    assert client.post(f"{url}/publication", json={"publication": "public"},
                       headers=_match(session["revision"])).status_code == 200
    exported = client.get(f"{url}/export", headers=_as(1))
    assert exported.status_code == 200 and exported.headers["content-type"].startswith("text/markdown")
    text = exported.text
    assert hashlib.sha256(TRANSCRIPT.encode("utf-8")).hexdigest() in text
    assert "Shareable revision prompt" in text and "PRIV-0001" not in text
    assert "Idempotency keys stop duplicate side effects." in text
    assert "unresolved" in text
    assert not re.search(r"iq|aptitude|intelligence|fatigue", text, re.IGNORECASE)



def test_export_if_match_rejects_stale_revision_and_revoked_source(client):
    session = _session(client, publication="public")
    url = f"/api/workspace/sessions/{session['id']}/export"
    assert client.get(url, headers=_match(session["revision"])).status_code == 200
    updated = client.post(f"/api/workspace/sessions/{session['id']}/publication",
                          json={"publication": "public"}, headers=_match(session["revision"]))
    assert updated.status_code == 200
    assert client.get(url, headers=_match(session["revision"])).status_code == 412
    assert client.get(url, headers={**_as(1), "If-Match": "wrong"}).status_code == 400
    assert client.get(url, headers=_match(updated.json()["revision"])).status_code == 200
    code_id = session["data"]["versions"][0]["code"]["source_id"]
    revoked = _revoke(client, updated.json(), path=f"sources/{code_id}/revoke")
    assert revoked.status_code == 200
    assert client.get(url, headers=_match(revoked.json()["revision"])).status_code == 403
    assert client.get(url, headers=_match(updated.json()["revision"])).status_code == 412


def test_intake_rejects_secrets_binary_and_unknown_fields_without_executing(client, tmp_path):
    marker = tmp_path / "executed.txt"
    code = f"import pathlib\npathlib.Path({str(marker)!r}).write_text('ran')\n"
    stored = _session(client, code=code)
    assert stored["derived"]["sources"][1]["text"] == code and not marker.exists()
    url = "/api/workspace/sessions"
    base = {"title": "t", "text": "hello"}
    assert client.post(url, json={**base, "text": "key AKIAABCDEFGHIJKLMNOP"}, headers=_as(1)).status_code == 422
    assert client.post(url, json={**base, "code": "a\x00b"}, headers=_as(1)).status_code == 422
    assert client.post(url, json={**base, "execute": True}, headers=_as(1)).status_code == 422
    assert client.post(url, json={**base, "text": "  "}, headers=_as(1)).status_code == 422


def _revoke(client, session, user=1, revision=None, path="revoke", **extra):
    headers = _as(user) if revision is False else _match(session["revision"] if revision is None else revision, user)
    return client.post(f"/api/workspace/sessions/{session['id']}/{path}",
                       json={"reason": "permission withdrawn", "confirm": True, **extra}, headers=headers)


def test_revocation_needs_confirm_if_match_owner_and_current_revision(client):
    session = _session(client)
    assert _revoke(client, session, user=2).status_code == 404
    assert _revoke(client, session, revision=False).status_code == 428
    assert _revoke(client, session, revision=session["revision"] + 1).status_code == 412
    unconfirmed = client.post(f"/api/workspace/sessions/{session['id']}/revoke",
                              json={"reason": "x", "confirm": False}, headers=_match(session["revision"]))
    assert unconfirmed.status_code == 422
    code_id = session["derived"]["sources"][1]["source_id"]
    assert _revoke(client, session, user=2, path=f"sources/{code_id}/revoke").status_code == 404
    assert _revoke(client, session, path="sources/not-a-source/revoke").status_code == 404
    other = _session(client, user=2)
    foreign_source = other["derived"]["sources"][0]["source_id"]
    assert _revoke(client, session, path=f"sources/{foreign_source}/revoke").status_code == 404
    assert client.get(f"/api/workspace/sessions/{session['id']}/dependents", headers=_as(2)).status_code == 404
    assert workspace_store.get(1, "session", session["id"])["revision"] == session["revision"]


def test_session_revocation_fails_closed_and_keeps_audit_bytes(client):
    session = _session(client, publication="public")
    concept = _concept(client, session["id"])
    item = _practice(client, concept["id"]).json()
    item = client.post(f"/api/workspace/practice/{item['id']}/rubric-review", json={"decision": "confirm"},
                       headers=_match(item["revision"])).json()
    attempt = _attempt(client, item["id"])
    _review(client, item["id"], attempt["id"])
    assert _stage(client, concept["id"])["stage"] == "can_explain"
    proposal = client.post("/api/workspace/bridge", headers=_as(1), json={
        "concept_id": concept["id"], "wording": "Studied idempotency keys", "destination": "learning-note"}).json()

    revoked = _revoke(client, session)
    assert revoked.status_code == 200, revoked.text
    body = revoked.json()
    assert body["dependents"]["concept_ids"] == [concept["id"]] and body["dependents"]["practice_ids"] == [item["id"]]
    assert all(s["text"] is None and s["revoked"] for s in body["derived"]["sources"])
    assert body["derived"]["analysis"]["status"] == "withheld_source_revoked"
    assert "transcript_segments" not in body["derived"]["analysis"]
    assert _revoke(client, body).status_code == 409

    url = f"/api/workspace/sessions/{session['id']}"
    export = client.get(f"{url}/export", headers=_as(1))
    assert export.status_code == 403 and "revoked" in export.json()["detail"]
    concept_view = client.get(f"/api/workspace/concepts/{concept['id']}", headers=_as(1)).json()
    assert concept_view["derived"]["revoked"] is True
    assert concept_view["data"]["span"]["quotes"][0]["quote"] is None
    listed = client.get("/api/workspace/practice", headers=_as(1)).json()[0]
    assert listed["data"]["span"]["quotes"][0]["quote"] is None
    assert "duplicate side effects" not in str(client.get(f"/api/workspace/practice/{item['id']}", headers=_as(1)).json()["data"]["span"])
    assessment = concept_view["derived"]["assessment"]
    assert assessment["stage"] == "introduced" and assessment["independent_valid_attempt_ids"] == []
    assert "source revoked" in assessment["excluded_attempts"][0]["reasons"]

    assert client.post("/api/workspace/concepts", headers=_as(1), json={
        "name": "x", "session_id": session["id"], "source_start": 2, "source_end": 2,
        "quote": "Idempotency"}).status_code == 409
    assert client.post(f"/api/workspace/practice/{item['id']}/attempts", json={"answer": "x"},
                       headers=_as(1)).status_code == 409
    assert client.post(f"{url}/notes", json={"text": "x"}, headers=_as(1)).status_code == 409
    current = workspace_store.get(1, "session", session["id"])
    assert client.post(f"{url}/versions", json={"text": "new"}, headers=_match(current["revision"])).status_code == 409

    bridge = client.get(f"/api/workspace/bridge/{proposal['id']}", headers=_as(1)).json()
    assert bridge["derived"]["stale"] is True and bridge["derived"]["source_revoked"] is True
    assert client.post(f"/api/workspace/bridge/{proposal['id']}/decision", json={"decision": "accept"},
                       headers=_match(proposal["revision"])).status_code == 409
    assert client.post("/api/workspace/bridge", headers=_as(1), json={
        "concept_id": concept["id"], "wording": "Self-study: idempotency", "destination": "learning-note"}).status_code == 409

    source_id = body["derived"]["sources"][0]["source_id"]
    kept = workspace_store.get(1, "session_source", source_id)
    assert kept["revision"] == 1 and kept["data"]["text"] == TRANSCRIPT
    assert len(workspace_store.history(1, "session", session["id"])) == session["revision"] + 1
    assert len(client.get(f"/api/workspace/practice/{item['id']}", headers=_as(1)).json()["derived"]["attempts"]) == 1


def test_single_source_revocation_blocks_that_source_and_export(client):
    session = _session(client, publication="public")
    code_id = session["derived"]["sources"][1]["source_id"]
    resp = _revoke(client, session, path=f"sources/{code_id}/revoke")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["derived"]["sources"][0]["revoked"] is False and body["derived"]["sources"][1]["text"] is None
    assert body["derived"]["analysis"]["revoked_source_ids"] == [code_id]
    assert _revoke(client, body, path=f"sources/{code_id}/revoke").status_code == 409
    assert client.post("/api/workspace/concepts", headers=_as(1), json={
        "name": "dispatch", "session_id": session["id"], "source": "code", "source_start": 7, "source_end": 7,
        "quote": "def dispatch(batch):"}).status_code == 409
    assert client.get(f"/api/workspace/sessions/{session['id']}/export", headers=_as(1)).status_code == 403
    replaced = client.post(f"/api/workspace/sessions/{session['id']}/versions", json={"text": TRANSCRIPT},
                           headers=_match(body["revision"]))
    assert replaced.status_code == 200
    assert replaced.json()["derived"]["analysis"]["code_symbols"] == []
    assert client.get(f"/api/workspace/sessions/{session['id']}/export", headers=_as(1)).status_code == 403


def test_intake_limits_are_reported_and_enforced(client, monkeypatch):
    from forge_resume import workspace_learning as learning

    limits = client.get("/api/workspace/learning/limits", headers=_as(1)).json()
    assert limits["max_source_bytes"] == 2 * 1024 * 1024 and limits["sources_per_version"] == ["transcript", "code"]
    assert limits["planning_envelope_not_adopted"]["per_session"] == "50 MiB"
    url = "/api/workspace/sessions"
    multibyte = "\u00e9" * (learning.MAX_SOURCE_BYTES // 2 + 1)
    over = client.post(url, json={"title": "t", "text": multibyte}, headers=_as(1))
    assert over.status_code == 413 and "UTF-8 bytes" in over.json()["detail"]
    too_long = client.post(url, json={"title": "t", "text": "a" * (learning.MAX_SOURCE_BYTES + 1)}, headers=_as(1))
    assert too_long.status_code == 422
    assert client.post(url, json={"title": "t", "text": "ok\x01"}, headers=_as(1)).status_code == 422
    monkeypatch.setattr(learning, "MAX_SOURCE_LINES", 3)
    assert client.post(url, json={"title": "t", "text": "a\nb\nc\nd"}, headers=_as(1)).status_code == 413
    monkeypatch.setattr(learning, "MAX_SOURCE_LINES", 50_000)

    monkeypatch.setattr(learning, "MAX_SESSION_BYTES", 30)
    session = _session(client, text="x" * 10, code=None)
    assert session["derived"]["sources"][0]["bytes"] == 10
    second = client.post(f"{url}/{session['id']}/versions", json={"text": "y" * 10}, headers=_match(session["revision"]))
    assert second.status_code == 200
    third = client.post(f"{url}/{session['id']}/versions", json={"text": "z" * 11}, headers=_match(second.json()["revision"]))
    assert third.status_code == 413 and "across versions" in third.json()["detail"]
    assert workspace_store.get(1, "session", session["id"])["data"]["current_version"] == 2

    monkeypatch.setattr(learning, "MAX_SESSION_BYTES", 16 * 1024 * 1024)
    monkeypatch.setattr(learning, "MAX_VERSIONS", 2)
    current = workspace_store.get(1, "session", session["id"])
    capped = client.post(f"{url}/{session['id']}/versions", json={"text": "w"}, headers=_match(current["revision"]))
    assert capped.status_code == 413 and "versions" in capped.json()["detail"]
    sources_before = len(workspace_store.list_records(1, "session_source"))
    assert sources_before == 2


def test_tampered_citation_fails_recheck_and_blocks_mastery_bridge_export(client):
    _, concept, item = _ready_item(client)
    attempt = _attempt(client, item["id"])
    _review(client, item["id"], attempt["id"])
    assert _stage(client, concept["id"])["stage"] == "can_explain"

    stored = workspace_store.get(1, "practice", item["id"])
    tampered = stored["data"]
    tampered["span"]["quotes"][0]["quote"] = "the teacher observed three retries"
    workspace_store.update(1, "practice", item["id"], stored["revision"], tampered)
    assessment = _stage(client, concept["id"])
    assert assessment["stage"] == "introduced"
    assert "source re-check failed: quote no longer matches the cited lines" in assessment["excluded_attempts"][0]["reasons"]


def test_altered_source_bytes_fail_recheck_everywhere(client):
    session = _session(client, publication="public")
    concept = _concept(client, session["id"])
    assert concept["derived"]["source_check"] == "passed"
    accepted = client.post("/api/workspace/bridge", headers=_as(1), json={
        "concept_id": concept["id"], "wording": "Studied idempotency keys", "destination": "learning-note"}).json()
    accepted = client.post(f"/api/workspace/bridge/{accepted['id']}/decision", json={"decision": "accept"},
                           headers=_match(accepted["revision"])).json()
    assert accepted["derived"]["stale"] is False

    source_id = concept["data"]["span"]["source_id"]
    source = workspace_store.get(1, "session_source", source_id)
    workspace_store.update(1, "session_source", source_id, source["revision"],
                           {**source["data"], "text": TRANSCRIPT.replace("Idempotency", "Caching")})
    view = client.get(f"/api/workspace/concepts/{concept['id']}", headers=_as(1)).json()
    assert view["derived"]["source_check"] == "failed: source hash mismatch"
    assert client.post("/api/workspace/bridge", headers=_as(1), json={
        "concept_id": concept["id"], "wording": "Self-study: idempotency", "destination": "learning-note"}).status_code == 409
    after = client.get(f"/api/workspace/bridge/{accepted['id']}", headers=_as(1)).json()
    assert after["derived"]["stale"] is True and after["data"]["status"] == "accepted"
    exported = client.get(f"/api/workspace/sessions/{session['id']}/export", headers=_as(1)).text
    assert "Idempotency keys stop duplicate side effects." not in exported
    assert "failed re-check" in exported


def test_accepted_bridge_note_is_flagged_after_source_revocation(client):
    session = _session(client)
    concept = _concept(client, session["id"])
    proposal = client.post("/api/workspace/bridge", headers=_as(1), json={
        "concept_id": concept["id"], "wording": "Studied idempotency keys", "destination": "learning-note"}).json()
    accepted = client.post(f"/api/workspace/bridge/{proposal['id']}/decision", json={"decision": "accept"},
                           headers=_match(proposal["revision"])).json()
    assert _revoke(client, session).status_code == 200
    after = client.get(f"/api/workspace/bridge/{accepted['id']}", headers=_as(1)).json()
    assert after["derived"] == {"stale": True, "source_revoked": True, "source_check": "withheld_source_revoked"}
    assert after["data"]["note"]["counts_as_work_evidence"] is False
