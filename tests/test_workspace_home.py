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


# --- UC-09 S1.9: Today as a decision queue, and pilot numbers ------------------------------------

import pytest
from forge_resume import llm
from forge_resume import workspace_store as store
from forge_resume.config import settings
from test_workspace_fit import (CHANGED, MASTER, W, H, _fact, _job_client, _patch_line, _release, _role)

QUEUE_ORDER = ["release_stale", "fact_blocks_release", "draft_needs_decisions", "role_needs_confirmation",
               "fit_not_assessed", "pdf_needs_approval", "release_not_applied", "facts_to_review"]


def _draft_for(client, title, requirement="Run incident reviews"):
    opp = _role(client, [{"text": requirement, "kind": "must"}])
    master = store.create(1, "master_resume", {"name": "PM", "sections": MASTER})
    draft = client.post(f"{W}/resumes/from-master", headers=H(),
                        json={"opportunity_id": opp["id"], "master_id": master["id"], "title": title}).json()
    return opp, draft


def _revoke(client, fact):
    current = client.get(f"{W}/evidence/{fact['id']}", headers=H()).json()
    out = client.post(f"{W}/evidence/{fact['id']}/decision", headers=H(current["revision"]), json={"decision": "revoke"})
    assert out.status_code == 200, out.text


def _queue(client):
    return client.get(f"{W}/summary", headers=H()).json()["queue"]


def test_queue_order_is_fixed(monkeypatch):
    client = _job_client(monkeypatch)
    # 1 release_stale: released with a fact that is then revoked
    a = _fact(client, "Led incident reviews across four engineering teams for the platform")
    _, d1 = _draft_for(client, "D1")
    _release(client, _patch_line(client, d1, CHANGED, [a["id"]]))
    _revoke(client, a)
    # 7 release_not_applied: released, no application
    b = _fact(client, "Ran incident reviews across four engineering teams every week")
    _, d7 = _draft_for(client, "D7")
    _release(client, _patch_line(client, d7, CHANGED, [b["id"]]))
    # 6 pdf_needs_approval: a validated candidate, no release
    _, d6 = _draft_for(client, "D6")
    assert client.post(f"{W}/resumes/{d6['id']}/candidate", headers=H(d6["revision"]), json={}).status_code == 201
    # 2 fact_blocks_release (O1 on) and 8 facts_to_review: a changed line cites a staged fact
    monkeypatch.setattr(settings, "require_confirmed_facts_for_release", True)
    s = _fact(client, "Reviewed incidents across four engineering teams", decision=None)
    _, d2 = _draft_for(client, "D2")
    _patch_line(client, d2, CHANGED, [s["id"]])
    # 3 draft_needs_decisions: a hand-pasted draft starts undecided
    opp3 = _role(client, [{"text": "Write updates", "kind": "nice"}])
    made = client.post(f"{W}/resumes", headers=H(), json={"opportunity_id": opp3["id"], "title": "D3", "sections": [
        {"id": "s-1", "heading": "Summary", "original_text": "Program manager for platform teams."}]})
    assert made.status_code == 201, made.text
    # 4 role_needs_confirmation and 5 fit_not_assessed
    client.post(f"{W}/opportunities", headers=H(), json={"title": "Unconfirmed", "company": "N", "jd": "Lead programs.",
                                                         "lens": "technical-program-manager"})
    _role(client, [{"text": "Lead programs", "kind": "must"}])
    kinds = [item["kind"] for item in _queue(client)]
    assert list(dict.fromkeys(kinds)) == QUEUE_ORDER
    assert kinds == sorted(kinds, key=QUEUE_ORDER.index)


def test_stale_release_leads_the_queue(monkeypatch):
    client = _job_client(monkeypatch)
    a = _fact(client, "Led incident reviews across four engineering teams for the platform")
    opp, d = _draft_for(client, "D1")
    _release(client, _patch_line(client, d, CHANGED, [a["id"]]))
    _revoke(client, a)
    first = _queue(client)[0]
    assert first["kind"] == "release_stale" and opp["id"] in first["href"] and first["href"].endswith("/apply")
    assert first["reason"].endswith("evidence now revoked")        # the first stale reason, in full


def test_stale_release_item_clears_when_application_closed(monkeypatch):
    client = _job_client(monkeypatch)
    a = _fact(client, "Led incident reviews across four engineering teams for the platform")
    opp, d = _draft_for(client, "D1")
    rel = _release(client, _patch_line(client, d, CHANGED, [a["id"]]))
    app_rec = client.post(f"{W}/applications", headers=H(), json={
        "opportunity_id": opp["id"], "resume_id": d["id"], "release_id": rel["id"], "stage": "prepared"}).json()
    _revoke(client, a)
    assert any(i["kind"] == "release_stale" for i in _queue(client))
    out = client.patch(f"{W}/applications/{app_rec['id']}", headers=H(app_rec["revision"]), json={"stage": "withdrawn"})
    assert out.status_code == 200, out.text
    assert not any(i["kind"] == "release_stale" for i in _queue(client))


def test_queue_items_link_to_records_not_lists(monkeypatch):
    test_queue_order_is_fixed(monkeypatch)
    client = _job_client(monkeypatch)
    for item in _queue(client):
        assert item["href"].startswith("#/")
        if item["kind"] == "facts_to_review":
            assert item["href"] == "#/evidence" and item["count"] >= 1
            continue
        assert item["record_id"] and (item["record_id"] in item["href"] or "#/opportunities/" in item["href"]), item
        segments = item["href"][2:].split("/")
        if item["kind"] in ("release_stale", "release_not_applied"):
            # The record is the draft; the link opens the apply tab of the draft's role.
            role_id = store.get(1, "resume", item["record_id"])["data"]["opportunity"]["id"]
            assert segments == ["opportunities", role_id, "apply"], item
        else:
            assert item["record_id"] in segments, item


def test_summary_keeps_existing_keys(monkeypatch):
    client = _job_client(monkeypatch)
    _fact(client, "A staged fact", decision=None)
    opp = _role(client, [{"text": "Write updates", "kind": "nice"}])
    client.post(f"{W}/resumes", headers=H(), json={"opportunity_id": opp["id"], "title": "D", "sections": [
        {"id": "s-1", "heading": "Summary", "original_text": "One."}, {"id": "s-2", "heading": "Skills", "original_text": "Two."}]})
    s = client.get(f"{W}/summary", headers=H()).json()
    assert s["pending_approvals"] == 1 and s["pending_evidence_review"] == 1
    assert s["undecided_sections"] == 2 and s["sections_needing_resolution"] == 0
    assert s["pending_role_confirmations"] == 0
    assert [a["label"] for a in s["next_actions"]] == ["Review 1 staged career facts", "Decide 2 sections across 1 draft"]
    assert s["queue_truncated"] is False


def test_pilot_metrics_count_line_decisions(monkeypatch):
    client = _job_client(monkeypatch)
    a = _fact(client, "Led incident reviews across four engineering teams for the platform")
    _, d = _draft_for(client, "D1")
    monkeypatch.setattr(llm, "call_json", lambda system, user, schema, *, purpose=None: schema(
        proposals=[{"section_id": "m-2", "text": CHANGED, "fact_ids": [a["id"]]}]))
    assert client.post(f"{W}/resumes/{d['id']}/tailor", headers=H()).status_code == 200
    draft = client.get(f"{W}/resumes/{d['id']}", headers=H()).json()
    sections = [{"id": x["id"], "heading": x["heading"], "original_text": x["original_text"],
                 "selected_text": CHANGED if x["id"] == "m-2" else x["original_text"],
                 "fact_ids": [a["id"]] if x["id"] == "m-2" else [],
                 "decision": "accept" if x["id"] == "m-2" else "keep"} for x in draft["data"]["sections"]]
    draft = client.patch(f"{W}/resumes/{d['id']}", headers=H(draft["revision"]), json={"sections": sections}).json()
    _release(client, draft)
    out = client.get(f"{W}/metrics/pilot", headers=H())
    assert out.status_code == 200, out.text
    m = out.json()
    assert m["definition"] == "pilot-metrics-1"
    [row] = m["released_drafts"]
    assert row["lines"] == {"total": 2, "kept": 1, "ai_accepted": 1, "edited": 0, "rejected": 0}
    assert row["ai_runs"] == 1 and row["ai_proposed"] == 1 and row["ai_accepted_share"] == 1.0
    assert isinstance(row["minutes_to_first_release"], int) and row["minutes_to_first_release"] >= 0
    assert row["unconfirmed_facts_at_release"] == 0
    assert m["totals"]["released_drafts"] == 1 and m["totals"]["applications_recorded"] == 0
    assert m["totals"]["median_minutes_to_first_release"] == row["minutes_to_first_release"]


def test_pilot_metrics_count_an_accepted_answer_alternative(monkeypatch):
    client = _job_client(monkeypatch)
    _, d = _draft_for(client, "D1")
    answered = "Program manager who runs incident reviews for the warehouse platform teams."
    monkeypatch.setattr(llm, "call_json", lambda system, user, schema, *, purpose=None: schema(
        versions=[answered], fact_ids=[]))
    out = client.post(f"{W}/resumes/{d['id']}/sections/m-2/suggest", headers=H(),
                      json={"mode": "answer", "answer": "I run incident reviews for the warehouse platform."})
    assert out.status_code == 200, out.text
    draft = client.get(f"{W}/resumes/{d['id']}", headers=H()).json()
    [alt] = [a for a in draft["data"]["sections"][1]["alternatives"] if a["text"] == answered]
    assert alt["origin"] == "ai_answer" and alt["fact_ids"]
    sections = [{"id": x["id"], "heading": x["heading"], "original_text": x["original_text"],
                 "selected_text": answered if x["id"] == "m-2" else x["original_text"],
                 "fact_ids": alt["fact_ids"] if x["id"] == "m-2" else [],
                 "decision": "accept" if x["id"] == "m-2" else "keep"} for x in draft["data"]["sections"]]
    draft = client.patch(f"{W}/resumes/{d['id']}", headers=H(draft["revision"]), json={"sections": sections}).json()
    _release(client, draft)
    [row] = client.get(f"{W}/metrics/pilot", headers=H()).json()["released_drafts"]
    assert row["lines"] == {"total": 2, "kept": 1, "ai_accepted": 1, "edited": 0, "rejected": 0}
    assert row["ai_proposed"] == 1 and row["ai_accepted_share"] == 1.0


def test_ai_accepted_share_is_withheld_when_runs_were_trimmed(monkeypatch):
    from forge_resume import workspace_tailor as tailor
    client = _job_client(monkeypatch)
    a = _fact(client, "Led incident reviews across four engineering teams for the platform")
    opp = _role(client, [{"text": "Run incident reviews", "kind": "must"}])
    master = store.create(1, "master_resume", {"name": "PM", "sections": [
        *MASTER, {"heading": "Experience", "original_text": "Ran weekly incident reviews for the warehouse platform."}]})
    d = client.post(f"{W}/resumes/from-master", headers=H(),
                    json={"opportunity_id": opp["id"], "master_id": master["id"], "title": "D1"}).json()
    picked = {"m-2": CHANGED, "m-3": "Runs weekly incident reviews across the warehouse platform teams."}
    for section_id, text in picked.items():
        monkeypatch.setattr(llm, "call_json", lambda system, user, schema, *, purpose=None, text=text: schema(
            versions=[text], fact_ids=[]))
        out = client.post(f"{W}/resumes/{d['id']}/sections/{section_id}/suggest", headers=H(), json={"mode": "more"})
        assert out.status_code == 200, out.text
    for _ in range(tailor.MAX_RUNS_KEPT - 1):            # the run that proposed the m-2 line is trimmed away
        tailor._append(1, d["id"], {}, tailor._run("suggest", [], 0, "m-3"))
    draft = client.get(f"{W}/resumes/{d['id']}", headers=H()).json()
    sections = [{"id": x["id"], "heading": x["heading"], "original_text": x["original_text"],
                 "selected_text": picked.get(x["id"], x["original_text"]),
                 "fact_ids": [a["id"]] if x["id"] in picked else [],
                 "decision": "accept" if x["id"] in picked else "keep"} for x in draft["data"]["sections"]]
    draft = client.patch(f"{W}/resumes/{d['id']}", headers=H(draft["revision"]), json={"sections": sections}).json()
    _release(client, draft)
    [row] = client.get(f"{W}/metrics/pilot", headers=H()).json()["released_drafts"]
    assert row["lines"]["ai_accepted"] == 2 and row["ai_runs"] == tailor.MAX_RUNS_KEPT and row["ai_proposed"] == 1
    assert row["ai_accepted_share"] is None
    assert row["ai_accepted_share_note"] == "older AI runs are no longer stored for at least one draft"


def test_pilot_metrics_are_owner_scoped_and_read_only(monkeypatch):
    client = _job_client(monkeypatch)
    a = _fact(client, "Led incident reviews across four engineering teams for the platform")
    _, d = _draft_for(client, "D1")
    _release(client, _patch_line(client, d, CHANGED, [a["id"]]))
    before = [(r["id"], r["revision"]) for r in store.list_records(1, "resume")]
    assert len(client.get(f"{W}/metrics/pilot", headers=H()).json()["released_drafts"]) == 1
    assert [(r["id"], r["revision"]) for r in store.list_records(1, "resume")] == before
    other = client.get(f"{W}/metrics/pilot", headers={"X-Test-User": "2"}).json()
    assert other["released_drafts"] == [] and other["totals"]["median_minutes_to_first_release"] is None


# --- UC-11 S2.6: new inbox roles on Today ----------------------------------------------------------


def test_today_counts_new_inbox_roles_after_the_uc09_kinds(monkeypatch):
    import json
    import socket
    from datetime import timedelta

    from forge_resume import discovery_adapters as da, workspace_discovery as wd
    from test_discovery_connectors import GREENHOUSE

    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(da, "safe_get", lambda url, **kwargs: json.dumps(GREENHOUSE).encode("utf-8"))
    client = _job_client(monkeypatch)
    _fact(client, "A staged fact", decision=None)
    client.post(f"{W}/opportunities", headers=H(), json={"title": "Unconfirmed", "company": "N", "jd": "Lead programs.",
                                                         "lens": "technical-program-manager"})

    def paste(run_key, title):
        source = wd.create_source(1, wd.SourceIn(name=title, capability="manual_import", enabled=True))
        wd.record_run(1, source["id"], wd.RunIn(run_key=run_key, outcome="succeeded", listings=[
            wd.ListingIn(raw="Own roadmaps.", employer="Fixture Co", title=title)]))

    def inbox_new():
        return [i for i in _queue(client) if i["kind"] == "inbox_new"]

    paste("paste-run-0001", "Program Manager, Data")
    assert inbox_new() == []
    wd.check_sources(1)
    later = wd.now() + timedelta(minutes=1)
    monkeypatch.setattr(wd, "now", lambda: later)
    paste("paste-run-0002", "Program Lead")
    assert inbox_new() == []
    wd.create_source(1, wd.SourceIn(name="GH", capability="greenhouse", board_id="fixtureco", enabled=True,
                                    acknowledge_terms=True))
    assert wd.check_sources(1)["data"]["new"] == 2
    kinds = [i["kind"] for i in _queue(client)]
    [item] = inbox_new()
    assert item["count"] == 3 and item["href"] == "#/opportunities/inbox"
    assert {"facts_to_review", "role_needs_confirmation"} <= set(kinds)
    assert kinds.index("inbox_new") > max(n for n, kind in enumerate(kinds) if kind in QUEUE_ORDER)
    by_title = {store.get(1, wd.RAW, g["data"]["members"][0]["raw_listing_id"])["data"]["fields"]["title"]: g
                for g in store.list_records(1, wd.GROUP)}
    tpm, pm = by_title["Technical Program Manager"], by_title["Product Manager"]
    wd.set_triage(1, 1, tpm["id"], tpm["revision"], "dismissed")
    wd.close_group(1, pm["id"], pm["revision"], wd.CloseIn())
    [item] = inbox_new()
    assert item["count"] == 1
