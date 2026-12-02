"""Owner-scoped resume revision history and explicit restore-as-new-revision (offline)."""
import pytest

from forge_resume import workspace_career as career, workspace_store as store
from test_workspace_career import (H, candidate, client, evidence, opportunity, patch, ready_resume,
                                   release, renderer, resume)

LITERAL = "Led  $& rollout — naïve 测试 $1 \\1  \n "
ENTRY_KEYS = {"revision", "created_at", "change", "restored_from_revision", "is_current", "restorable",
              "restore_blocked_reason", "title", "sections"}
SECTION_KEYS = {"id", "heading", "original_text", "selected_text", "fact_ids", "decision"}


def history(client, record, user=1, **params):
    return client.get(f"/api/workspace/resumes/{record['id']}/history", params=params, headers=H(user=user))


def restore(client, record, target, revision="current", user=1):
    headers = H(record["revision"] if revision == "current" else revision, user)
    return client.post(f"/api/workspace/resumes/{record['id']}/restore", json={"target_revision": target},
                       headers=headers)


def stored(record_id, user=1):
    return store.get(user, career.RESUME, record_id)


def test_history_is_owner_scoped_and_leaks_no_pointers(client):
    draft = resume(client, opportunity(client))
    edited = patch(client, draft, LITERAL, "edit").json()

    assert history(client, edited, user=2).status_code == 404
    assert restore(client, edited, 1, user=2).status_code == 404
    assert stored(edited["id"])["revision"] == 2

    body = history(client, edited).json()
    assert body["order"] == "newest_first" and body["current_revision"] == 2 and body["total"] == 2
    assert [entry["revision"] for entry in body["revisions"]] == [2, 1]
    for entry in body["revisions"]:
        assert set(entry) == ENTRY_KEYS
        assert all(set(section) == SECTION_KEYS for section in entry["sections"])
    assert body["revisions"][0]["is_current"] and not body["revisions"][0]["restorable"]
    assert body["revisions"][1]["change"] == "created" and body["revisions"][1]["restorable"]


def test_restore_requires_exact_current_precondition(client):
    draft = resume(client, opportunity(client))
    edited = patch(client, draft, "Changed", "edit").json()
    url = f"/api/workspace/resumes/{edited['id']}/restore"

    assert client.post(url, json={"target_revision": 1}, headers=H()).status_code == 428
    assert client.post(url, json={"target_revision": 1}, headers={**H(), "If-Match": "W/\"2\""}).status_code == 400
    stale = restore(client, edited, 1, revision=1)
    assert stale.status_code == 412 and "current revision is 2" in stale.json()["detail"]
    assert stored(edited["id"])["revision"] == 2
    assert stored(edited["id"])["data"]["sections"][0]["selected_text"] == "Changed"


def test_two_tabs_restoring_from_same_revision_second_is_stale(client):
    draft = resume(client, opportunity(client))
    tab = patch(client, draft, "Second", "edit").json()
    tab = patch(client, tab, "Third", "edit").json()

    first = restore(client, tab, 2)
    assert first.status_code == 200 and first.json()["revision"] == 4
    second = restore(client, tab, 1)
    assert second.status_code == 412 and "current revision is 4" in second.json()["detail"]
    assert stored(tab["id"])["data"]["sections"][0]["selected_text"] == "Second"


def test_restore_is_new_revision_with_literal_text_and_history_unchanged(client):
    draft = resume(client, opportunity(client), title="Resume")
    literal = patch(client, draft, LITERAL, "edit").json()
    body = {"title": "CV", "sections": [{**literal["data"]["sections"][0], "selected_text": "Later", "decision": "edit"}]}
    body["sections"][0] = {key: body["sections"][0][key] for key in SECTION_KEYS}
    later = client.patch(f"/api/workspace/resumes/{draft['id']}", json=body, headers=H(literal["revision"])).json()
    before = store.history(1, career.RESUME, draft["id"])

    restored = restore(client, later, 2)
    assert restored.status_code == 200, restored.text
    data = restored.json()
    assert restored.headers["ETag"] == '"4"' and data["revision"] == 4
    assert data["data"]["title"] == "Resume"
    assert data["data"]["sections"][0]["selected_text"] == LITERAL
    assert data["data"]["sections"][0]["selected_text"].encode() == LITERAL.encode()
    assert data["data"]["quality"] == "unevaluated"
    assert data["data"]["restorations"][-1]["from_revision"] == 2
    assert data["data"]["restorations"][-1]["to_revision"] == 4

    after = store.history(1, career.RESUME, draft["id"])
    assert after[:3] == before and len(after) == 4
    page = history(client, data).json()["revisions"]
    assert page[0]["change"] == "restored" and page[0]["restored_from_revision"] == 2
    assert page[2]["sections"][0]["selected_text"] == LITERAL and page[2]["change"] == "edited"
    assert page[2]["restore_blocked_reason"] == "matches the current draft" and not page[2]["restorable"]


def test_restoring_creation_revision_keeps_null_decision_undecided(client):
    draft = resume(client, opportunity(client), original="Kept original ")
    edited = patch(client, draft, "Edited", "edit").json()

    data = restore(client, edited, 1).json()
    section = data["data"]["sections"][0]
    assert section["decision"] is None
    assert section["selected_text"] == "Kept original "
    assert data["data"]["gate"]["ready"] is False
    assert any(reason["code"] == "undecided" for reason in data["data"]["gate"]["reasons"])


def test_restore_preserves_releases_binding_and_creates_no_candidate_or_release(client, renderer):
    wording = "Led rollout for $& teams"
    fact, opp, ready = ready_resume(client, wording)
    cand = candidate(client, ready).json()
    rel = release(client, ready, cand["id"])
    assert rel.status_code == 201, rel.text
    released = client.get(f"/api/workspace/resumes/{ready['id']}", headers=H()).json()
    pointer, releases = released["data"]["release"], released["data"]["releases"]
    release_record = store.get(1, career.RELEASE, rel.json()["id"])
    edited = patch(client, released, "Led rollout for 40 teams", "edit", [fact["id"]]).json()
    assert edited["data"]["gate"]["ready"] is False
    calls = renderer.calls
    counts = (len(store.list_records(1, career.CANDIDATE)), len(store.list_records(1, career.RELEASE)))

    response = restore(client, edited, ready["revision"])
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["sections"][0]["selected_text"] == wording and data["sections"][0]["decision"] == "accept"
    assert data["release"] == pointer and data["releases"] == [{**releases[0], "stale_reasons": []}]
    assert data["opportunity"] == released["data"]["opportunity"]
    assert data["quality"] == "unevaluated"
    assert data["gate"] == {"ready": True, "reasons": [], "unconfirmed_fact_ids": []}
    assert {c["id"]: c["status"] for c in data["candidates"]}[cand["id"]] == "released"
    assert renderer.calls == calls
    assert (len(store.list_records(1, career.CANDIDATE)), len(store.list_records(1, career.RELEASE))) == counts
    assert store.get(1, career.RELEASE, rel.json()["id"]) == release_record
    download = client.get(f"/api/workspace/resumes/{ready['id']}/download", headers=H())
    assert download.status_code == 200 and download.headers["X-Forge-Release-Id"] == rel.json()["id"]

    page = history(client, response.json()).json()["revisions"]
    linked = next(entry for entry in page if entry["revision"] == released["revision"])
    assert linked["change"] == "release_recorded"


@pytest.mark.parametrize("target", [0, -1, "1", 1.0, True, None])
def test_restore_rejects_malformed_target(client, target):
    edited = patch(client, resume(client, opportunity(client)), "Changed", "edit").json()
    response = client.post(f"/api/workspace/resumes/{edited['id']}/restore", json={"target_revision": target},
                           headers=H(edited["revision"]))
    assert response.status_code == 422
    assert stored(edited["id"])["revision"] == 2


def test_restore_rejects_current_future_noop_and_extra_fields(client):
    draft = resume(client, opportunity(client))
    edited = patch(client, draft, "Changed", "edit").json()
    same = patch(client, edited, "Changed", "edit").json()
    url = f"/api/workspace/resumes/{same['id']}/restore"

    assert restore(client, same, 3).status_code == 422
    assert restore(client, same, 9).status_code == 422
    noop = restore(client, same, 2)
    assert noop.status_code == 409 and "matches the current draft" in noop.json()["detail"]
    extra = client.post(url, json={"target_revision": 1, "release": None}, headers=H(same["revision"]))
    assert extra.status_code == 422
    assert stored(same["id"])["revision"] == 3


def test_restorable_reuses_patch_validation_and_owner_bound_facts(client):
    draft = resume(client, opportunity(client), original="Original")
    current = stored(draft["id"])["data"]
    foreign = evidence(client, user=2)
    base = {"title": "Resume", "sections": [{**current["sections"][0], "selected_text": "Other", "decision": "edit"}]}

    def problem(**section):
        return career._restorable(1, current, {**base, "sections": [{**base["sections"][0], **section}]})[1]

    assert problem() is None
    assert "not available" in problem(fact_ids=[foreign["id"]])
    assert "immutable" in problem(original_text="Rewritten")
    assert "must select the original" in problem(decision="keep")
    assert "format" in problem(decision="approved")
    assert "format" in problem(release={"release_id": "x"})
    assert "ids and order" in problem(id="other")
    assert career._restorable(1, current, {**base, "title": ""})[1] == "historical title is not a valid document title"
    assert career._restorable(1, current, {**base, "sections": []})[1] == "historical revision has no sections"


def test_history_is_bounded_and_limit_validated(client):
    record = resume(client, opportunity(client))
    for index in range(career.HISTORY_LIMIT + 1):
        record = patch(client, record, f"Draft {index}", "edit").json()

    full = history(client, record).json()
    assert full["total"] == career.HISTORY_LIMIT + 2 and full["truncated"] is True
    assert len(full["revisions"]) == career.HISTORY_LIMIT
    assert full["revisions"][0]["revision"] == record["revision"]
    small = history(client, record, limit=2).json()
    assert [entry["revision"] for entry in small["revisions"]] == [record["revision"], record["revision"] - 1]
    assert history(client, record, limit=0).status_code == 422
    assert history(client, record, limit=career.HISTORY_LIMIT + 1).status_code == 422
    assert restore(client, record, 1).status_code == 200


def test_restore_ignores_fact_link_key(client):
    evidence(client, text="Led the payments API rollout across four regional teams")
    draft = resume(client, opportunity(client))
    line = "Led the payments API rollout across regional teams"
    edited = patch(client, draft, line, "accept").json()
    assert edited["data"]["sections"][0]["fact_link"] == "auto"
    kept = patch(client, edited, draft["data"]["sections"][0]["original_text"], "keep").json()
    response = restore(client, kept, edited["revision"])
    assert response.status_code == 200, response.text
    assert response.json()["data"]["sections"][0]["selected_text"] == line


def test_restore_keeps_an_automatic_fact_link_automatic(client):
    fact = evidence(client, text="Led the payments API rollout across four regional teams")
    draft = resume(client, opportunity(client))
    line = "Led the payments API rollout across regional teams"
    linked = patch(client, draft, line, "accept").json()
    assert linked["data"]["sections"][0]["fact_link"] == "auto"
    edited = patch(client, linked, "Wrote the quarterly newsletter", "edit").json()
    assert "fact_link" not in edited["data"]["sections"][0] and edited["data"]["review_notes"] == []

    response = restore(client, edited, linked["revision"])
    assert response.status_code == 200, response.text
    section = response.json()["data"]["sections"][0]
    assert section["selected_text"] == line and section["fact_ids"] == [fact["id"]]
    assert section["fact_link"] == "auto"
    assert stored(draft["id"])["data"]["sections"][0]["fact_link"] == "auto"
    notes = response.json()["data"]["review_notes"]
    assert [(note["code"], note["section_id"], note["fact_ids"]) for note in notes] == [
        ("auto_linked_fact", "exp-1", [fact["id"]])]
