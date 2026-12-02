"""Offline discovery slice (OD-01/02/04-09; A11.1, A11.2, A12, A28, A29).

Every listing below is a synthetic test fixture typed in this file; none is a real posting.
"""
import socket
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

from forge_resume import auth
from forge_resume import workspace_discovery as wd
from forge_resume import workspace_store as store

T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)


def _user(x_test_user: int = Header(default=1)):
    return auth.User(id=x_test_user, username=f"user{x_test_user}")


class Clock:
    def __init__(self):
        self.moment = T0

    def advance(self, **delta):
        self.moment += timedelta(**delta)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(wd, "now", lambda: c.moment)
    monkeypatch.setattr(store, "now", lambda: c.moment.isoformat())
    return c


@pytest.fixture
def client(clock):
    app = FastAPI()
    app.include_router(wd.build_router(_user))
    return TestClient(app)


def listing(title="Technical Program Manager", employer="Fixture Co", req=None, url=None, country="IN",
            mode="onsite", **extra):
    body = {"raw": f"FIXTURE ONLY: {employer} / {title} / {req} / {country}", "employer": employer, "title": title,
            "requisition_id": req, "apply_url": url, "remote": {"mode": mode, "countries": extra.pop("remote_countries", [])},
            "locations": [{"label": f"City-{country}", "country": country}] if country else []}
    body.update(extra)
    return body


_keys = iter(range(10_000))


def source(client, name="Manual A", user=1, **extra):
    response = client.post("/api/workspace/discovery/sources", headers={"X-Test-User": str(user)},
                           json={"name": name, "capability": "manual_import", "enabled": True, **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def run(client, source_id, listings=(), outcome="succeeded", complete=False, user=1, key=None, **extra):
    body = {"run_key": key or f"run-key-{next(_keys):05d}", "outcome": outcome, "complete_snapshot": complete,
            "listings": list(listings), **extra}
    return client.post(f"/api/workspace/discovery/sources/{source_id}/runs", json=body,
                       headers={"X-Test-User": str(user)})


def groups(client, user=1):
    return client.get("/api/workspace/discovery/groups", headers={"X-Test-User": str(user)}).json()


def intent(client, include_unknowns=False, **body):
    response = client.post("/api/workspace/discovery/intents",
                           json={"name": "TPM India", "include_unknowns": include_unknowns, **body})
    assert response.status_code == 201, response.text
    return response.json()


def results(client, intent_id):
    response = client.get(f"/api/workspace/discovery/intents/{intent_id}/results")
    assert response.status_code == 200, response.text
    return response.json()


def test_connectors_stay_disabled_and_are_coverage_gaps(client):
    caps = client.get("/api/workspace/discovery/capabilities").json()
    assert caps["ats_adapters"] is caps["ff_crawler"] is caps["other_boards"] is caps["automatic_apply"] is False
    assert caps["coverage_scope"] == "registered_sources_only" and caps["global_completeness_claimed"] is False
    for capability in ("greenhouse", "lever", "ashby", "career_page", "crawler", "other_board"):
        refused = client.post("/api/workspace/discovery/sources",
                              json={"name": capability, "capability": capability, "enabled": True})
        assert refused.status_code == 409 and refused.json()["detail"] == wd.CONNECTOR_BLOCK
    board = client.post("/api/workspace/discovery/sources",
                        json={"name": "GH board", "capability": "greenhouse", "board_id": "fixture-board"}).json()
    patched = client.patch(f"/api/workspace/discovery/sources/{board['id']}", json={"enabled": True},
                           headers={"If-Match": '"1"'})
    assert patched.status_code == 409
    assert run(client, board["id"], [listing(req="R-1")]).status_code == 409
    entry = client.get("/api/workspace/discovery/coverage").json()["sources"][0]
    assert entry["state"] == "disabled_pending_terms_review" and entry["terms_review"] == "not_reviewed"
    assert entry["open_listings_last_known"] is None and entry["is_gap"] and entry["paste_fallback_offered"]


def test_a11_1_requisition_merge_distinct_requisitions_and_unmerge(client):
    a, b = source(client, "A"), source(client, "B")
    assert run(client, a, [listing(req="R-1042", url="https://jobs.example.test/a/1042?utm_source=x")]).status_code == 201
    run(client, b, [listing(req="R-1042", url="https://other.example.test/p/1042")])
    run(client, a, [listing(title="Program Manager", req="R-2001", country="IN"),
                    listing(title="Program Manager", req="R-2002", country="US")])
    found = groups(client)
    merged = [g for g in found if len(g["lineage_ids"]) == 2]
    assert len(found) == 3 and len(merged) == 1
    assert merged[0]["apply_links"] == ["https://jobs.example.test/a/1042", "https://other.example.test/p/1042"]
    assert {v["merge_basis"] for v in merged[0]["variants"]} == {"seed", "requisition"}
    response = client.post(f"/api/workspace/discovery/groups/{merged[0]['id']}/unmerge",
                           json={"raw_listing_ids": [merged[0]["lineage_ids"][1]]},
                           headers={"If-Match": f'"{merged[0]["revision"]}"'})
    assert response.status_code == 200, response.text
    assert len(groups(client)) == 4


def test_a11_2_outage_keeps_jobs_open_and_reports_failed(client):
    a = source(client)
    run(client, a, [listing(req=f"R-{i}") for i in range(20)], complete=True)
    failed = run(client, a, outcome="failed", error_code="http_503", complete=True)
    assert failed.status_code == 201
    assert failed.json()["data"]["status"] == "failed" and failed.json()["data"]["counts"]["closed_count"] == 0
    assert all(g["status"] == "open" for g in groups(client)) and len(groups(client)) == 20
    entry = client.get("/api/workspace/discovery/coverage").json()["sources"][0]
    assert entry["state"] == "failed" and entry["last_error"] == "http_503"
    assert entry["open_listings_last_known"] == 20 and entry["is_gap"]


def test_closure_needs_repeated_complete_checks_or_explicit_signal(client):
    a = source(client)
    run(client, a, [listing(req="R-1"), listing(req="R-2"), listing(req="R-3")], complete=True)
    for _ in range(5):
        run(client, a, [listing(req="R-1")], complete=False)
    assert all(g["status"] == "open" for g in groups(client))
    for expected_closed in (0, 0, 1):
        counts = run(client, a, [listing(req="R-1"), listing(req="R-3", closed_signal=expected_closed == 1)],
                     complete=True).json()["data"]["counts"]
    assert counts["closed_count"] == 2
    by_req = {g["variants"][0]["requisition_id"]: g for g in groups(client)}
    assert by_req["R-1"]["status"] == "open"
    assert by_req["R-2"]["closure_basis"][0]["basis"] == "repeated_successful_checks_absent"
    assert by_req["R-2"]["closure_basis"][0]["successful_checks_absent"] == 3
    assert by_req["R-3"]["closure_basis"][0]["basis"] == "source_explicit_signal"


def test_run_key_replay_does_not_reapply(client):
    a = source(client)
    b = source(client, "B")
    first = run(client, a, [listing(req="R-1")], key="same-run-key")
    again = run(client, a, [listing(req="R-1")], key="same-run-key")
    assert again.json()["replayed"] is True and again.json()["id"] == first.json()["id"]
    changed = run(client, a, [listing(req="R-1"), listing(req="R-2")], key="same-run-key")
    assert changed.status_code == 409
    assert run(client, a, outcome="failed", error_code="http_503", key="same-run-key").status_code == 409
    assert run(client, b, [listing(req="R-1")], key="same-run-key").status_code == 409
    assert len(groups(client)) == 1 and len(store.list_records(1, wd.RUN)) == 1


def test_a29_1_one_requisition_three_locations_shows_matching_variant(client):
    a = source(client)
    run(client, a, [listing(req="R-7", country=c) for c in ("IN", "US", "DE")])
    [group] = groups(client)
    assert len(group["variants"]) == 3
    ranked = results(client, intent(client, hard={"eligible_countries": ["IN"]})["id"])["ranked"]
    india = next(v["raw_listing_id"] for v in group["variants"] if v["locations"][0]["country"] == "IN")
    assert ranked[0]["matching_variant_ids"] == [india]


def test_a29_2_canonical_url_change_same_requisition_keeps_earliest_first_seen(client, clock):
    a, b = source(client, "A"), source(client, "B")
    run(client, a, [listing(req="R-9", url="https://jobs.example.test/old")])
    clock.advance(days=2)
    run(client, a, [listing(req="R-9", url="https://jobs.example.test/new")])
    clock.advance(days=1)
    run(client, b, [listing(req="R-9", url="https://mirror.example.test/9")])
    [group] = groups(client)
    assert group["first_seen_at"] == T0.isoformat()
    first = next(v for v in group["variants"] if v["source_id"] == a)
    assert first["version"] == 2 and first["apply_url"] == "https://jobs.example.test/new"
    history = store.history(1, wd.RAW, first["raw_listing_id"])
    assert "old" in history[0]["data"]["fields"]["apply_url"] and len(history) == 2


def test_a29_3_unmerged_similarity_pair_is_not_remerged(client):
    a, b, c = source(client, "A"), source(client, "B"), source(client, "C")
    run(client, a, [listing(title="Senior TPM")])
    run(client, b, [listing(title="senior  TPM!")])
    [group] = groups(client)
    assert [v["merge_basis"] for v in group["variants"]] == ["seed", "similarity"]
    split = client.post(f"/api/workspace/discovery/groups/{group['id']}/unmerge",
                        json={"raw_listing_ids": [group["lineage_ids"][1]]}, headers={"If-Match": '"2"'})
    assert split.status_code == 200 and len(groups(client)) == 2
    run(client, a, [listing(title="Senior TPM")])
    run(client, b, [listing(title="senior  TPM!")])
    assert len(groups(client)) == 2
    run(client, c, [listing(title="Senior TPM")])
    found = groups(client)
    third = next(g for g in found if g["variants"][0]["source_id"] == c)
    assert len(found) == 3 and len(third["possible_duplicate_of"]) == 2


def test_unmerge_requires_exact_if_match_and_owner(client):
    a = source(client)
    run(client, a, [listing(req="R-1"), listing(req="R-1", country="US")])
    [group] = groups(client)
    path = f"/api/workspace/discovery/groups/{group['id']}/unmerge"
    body = {"raw_listing_ids": [group["lineage_ids"][0]]}
    assert client.post(path, json=body).status_code == 428
    assert client.post(path, json=body, headers={"If-Match": '"1"'}).status_code == 412
    assert client.post(path, json=body, headers={"If-Match": '"2"', "X-Test-User": "2"}).status_code == 404
    assert client.post(path, json={"raw_listing_ids": group["lineage_ids"]},
                       headers={"If-Match": '"2"'}).status_code == 422
    assert groups(client, user=2) == []
    assert run(client, a, [listing(req="R-5")], user=2).status_code == 404


def test_a12_1_hard_location_before_rank_and_unknown_policy(client):
    a = source(client)
    run(client, a, [listing(req="IN-1", country="IN"), listing(title="Technical Program Manager TPM remote", req="US-1", country="US"),
                    listing(req="UNK-1", country=None, mode="unknown")])
    by_req = {g["variants"][0]["requisition_id"]: g["id"] for g in groups(client)}
    strict = intent(client, hard={"eligible_countries": ["IN"]},
                    soft={"title_synonyms": ["technical program manager", "tpm"], "keywords": ["remote"]})
    out = results(client, strict["id"])
    assert [r["group_id"] for r in out["ranked"]] == [by_req["IN-1"]]
    reasons = {e["group_id"]: e["reasons"] for e in out["excluded"]}
    assert reasons[by_req["US-1"]] == ["hard_constraint_location"]
    assert reasons[by_req["UNK-1"]] == ["unknown_excluded_by_user:location"]
    assert by_req["US-1"] not in out["model_eligible_ids"] and out["model_calls"] == 0
    loose = results(client, intent(client, include_unknowns=True, hard={"eligible_countries": ["IN"]})["id"])
    kept = {r["group_id"]: r for r in loose["ranked"]}
    assert set(kept) == {by_req["IN-1"], by_req["UNK-1"]}
    assert kept[by_req["UNK-1"]]["unknown_fields"] == ["location"]
    assert kept[by_req["UNK-1"]]["unmet_must_haves"] == ["unknown:location"]


def test_remote_scope_and_other_hard_constraints(client):
    a = source(client)
    run(client, a, [listing(req="R-ANY", country=None, mode="remote", remote_countries=["*"]),
                    listing(req="R-US", country=None, mode="remote", remote_countries=["US"]),
                    listing(req="R-BAN", employer="Excluded Co"),
                    listing(req="R-CON", employment_type="contract"),
                    listing(req="R-VISA", sponsorship="not_available")])
    by_req = {g["variants"][0]["requisition_id"]: g["id"] for g in groups(client)}
    out = results(client, intent(client, include_unknowns=True, hard={
        "eligible_countries": ["IN"], "excluded_employers": ["excluded co"],
        "employment_types": ["full_time"], "requires_sponsorship": True})["id"])
    reasons = {e["group_id"]: e["reasons"] for e in out["excluded"]}
    assert reasons[by_req["R-US"]] == ["hard_constraint_location"]
    assert reasons[by_req["R-BAN"]] == ["hard_constraint_employer"]
    assert reasons[by_req["R-CON"]] == ["hard_constraint_employment_type"]
    assert reasons[by_req["R-VISA"]] == ["hard_constraint_work_authorization"]
    [kept] = out["ranked"]
    assert kept["group_id"] == by_req["R-ANY"]
    assert kept["unknown_fields"] == ["employment_type", "work_authorization"]


def test_salary_is_never_annualised_by_guess(client):
    a = source(client)
    run(client, a, [listing(req="NO-PERIOD", salary={"min": 100, "max": 200, "currency": "inr"}),
                    listing(req="LOW", salary={"min": 10, "max": 20, "currency": "INR", "pay_period": "year"}),
                    listing(req="OTHER-CCY", salary={"min": 999, "currency": "USD", "pay_period": "year"}),
                    listing(req="OK", salary={"min": 50, "max": 90, "currency": "INR", "pay_period": "year"})])
    by_req = {g["variants"][0]["requisition_id"]: g for g in groups(client)}
    stored = by_req["NO-PERIOD"]["variants"][0]["salary"]
    assert stored == {"min": 100.0, "max": 200.0, "currency": "INR", "pay_period": None}
    floor = {"min_salary": {"amount": 60, "currency": "INR", "pay_period": "year"}}
    out = results(client, intent(client, hard=floor)["id"])
    reasons = {e["group_id"]: e["reasons"] for e in out["excluded"]}
    assert reasons[by_req["LOW"]["id"]] == ["hard_constraint_salary"]
    assert reasons[by_req["NO-PERIOD"]["id"]] == ["unknown_excluded_by_user:salary"]
    assert reasons[by_req["OTHER-CCY"]["id"]] == ["unknown_excluded_by_user:salary"]
    assert [r["group_id"] for r in out["ranked"]] == [by_req["OK"]["id"]]


def test_a12_2_reasons_and_date_basis_honesty(client):
    a = source(client)
    run(client, a, [listing(req="R-1", url="https://jobs.example.test/1"),
                    listing(req="R-2", posted_at="2026-10-30", posted_at_basis="source_field")])
    out = results(client, intent(client, soft={"title_synonyms": ["program manager"]})["id"])
    by_req = {r["title"] + str(r["posted_at"]): r for r in out["ranked"]}
    undated = next(r for r in out["ranked"] if r["posted_at"] is None)
    assert undated["first_seen_at"] == T0.isoformat() and undated["posted_at_basis"] is None
    assert any(r["posted_at"] == "2026-10-30" and r["posted_at_basis"] == "source_field" for r in by_req.values())
    for reason in undated["reasons"]:
        assert reason["source_url"] == "https://jobs.example.test/1" and reason["last_checked_at"]
        assert "fact_id" in reason
    assert undated["evidenced_fit"] is None and undated["evidenced_fit_reason"] == "not_assessed_offline"
    bad = run(client, a, [listing(req="R-3", posted_at="2026-10-30")])
    assert bad.status_code == 422
    assert run(client, a, [listing(req="R-4", url="javascript:alert(1)")]).status_code == 422


def test_a28_1_ranking_is_deterministic_with_documented_ties(client):
    a = source(client)
    fixtures = [listing(title="Technical Program Manager" if i % 2 else "Analyst", req=f"R-{i:02d}",
                        posted_at=f"2026-10-{(i % 9) + 1:02d}", posted_at_basis="source_field") for i in range(40)]
    run(client, a, fixtures)
    created = intent(client, soft={"title_synonyms": ["technical program manager"]}, weights={"title": 3})
    orders = [[r["group_id"] for r in results(client, created["id"])["ranked"]] for _ in range(3)]
    assert orders[0] == orders[1] == orders[2] and len(orders[0]) == 40
    ranked = results(client, created["id"])["ranked"]
    for left, right in zip(ranked, ranked[1:]):
        assert (-left["score"], [-ord(c) for c in left["posted_at"]], left["group_id"]) <= \
               (-right["score"], [-ord(c) for c in right["posted_at"]], right["group_id"])
    first = results(client, created["id"])
    changed = client.put(f"/api/workspace/discovery/intents/{created['id']}", headers={"If-Match": '"1"'},
                         json={"name": "TPM India", "include_unknowns": False,
                               "soft": {"title_synonyms": ["technical program manager"]}, "weights": {"title": 5}})
    assert changed.status_code == 200
    assert results(client, created["id"])["ranking_version"] != first["ranking_version"]
    assert first["ranking_mode"] == "deterministic_only" and first["model_rank"]["state"] == "disabled"
    assert len(first["model_eligible_ids"]) == wd.MODEL_SHORTLIST_LIMIT


def test_recheck_required_when_last_check_is_stale(client, clock):
    a = source(client)
    run(client, a, [listing(req="R-1")])
    assert groups(client)[0]["recheck_required"] is False
    clock.advance(hours=wd.RECHECK_AFTER_HOURS + 1)
    assert groups(client)[0]["recheck_required"] is True


def test_od_09_missed_runs_are_bounded_and_deduplicated(client, clock):
    a = source(client, schedule={"interval_hours": 24})
    source(client, "Paused", enabled=False, schedule={"interval_hours": 1})
    run(client, a, [listing(req="R-1")])
    clock.advance(days=7, minutes=1)
    status = {s["source_id"]: s for s in client.get("/api/workspace/discovery/schedule").json()}
    assert status[a]["missed_runs"] == 7 and status[a]["catch_up_planned"] == 1
    paused = next(s for s in status.values() if s["source_id"] != a)
    assert paused["active"] is False and paused["catch_up_planned"] == 0
    first = client.post("/api/workspace/discovery/catch-up").json()
    again = client.post("/api/workspace/discovery/catch-up").json()
    assert len(first["created"]) == 1 and first["created"][0]["data"]["channel"] == "in_app"
    assert again["created"] == [] and [r["id"] for r in again["reused"]] == [first["created"][0]["id"]]
    assert first["fetches_started"] == first["applications_started"] == 0
    listed = client.get("/api/workspace/discovery/reminders").json()
    assert [r["id"] for r in listed] == [first["created"][0]["id"]]
    assert listed[0]["data"]["source_id"] == a
    assert client.get("/api/workspace/discovery/reminders", headers={"X-Test-User": "2"}).json() == []
    clock.advance(days=5000)
    far = next(s for s in client.get("/api/workspace/discovery/schedule").json() if s["source_id"] == a)
    assert far["missed_runs"] == wd.DISPLAY_MISSED_CAP and far["missed_runs_capped"] is True
    assert far["catch_up_planned"] == 1
    assert len(client.post("/api/workspace/discovery/catch-up").json()["reused"]) == 1


def test_reminders_are_historical_after_a_new_source_check(client, clock):
    a = source(client, schedule={"interval_hours": 24})
    assert run(client, a, [listing(req="R-1")]).status_code == 201
    clock.advance(days=2, minutes=1)
    first = client.post("/api/workspace/discovery/catch-up").json()["created"]
    assert len(first) == 1
    assert run(client, a, [listing(req="R-1")]).status_code == 201
    current = next(s for s in client.get("/api/workspace/discovery/schedule").json() if s["source_id"] == a)
    assert current["missed_runs"] == 0
    historical = client.get("/api/workspace/discovery/reminders").json()
    assert [r["id"] for r in historical] == [first[0]["id"]]
    assert client.post("/api/workspace/discovery/catch-up").json()["created"] == []
    clock.advance(days=2, minutes=1)
    later = client.post("/api/workspace/discovery/catch-up").json()["created"]
    assert len(later) == 1 and later[0]["data"]["dedupe_key"] != first[0]["data"]["dedupe_key"]
    assert {r["id"] for r in client.get("/api/workspace/discovery/reminders").json()} == {
        first[0]["id"], later[0]["id"]}


def test_evaluate_snapshot_is_owner_scoped_and_never_creates_role(client):
    a = source(client)
    text = "FIXTURE ONLY: Technical Program Manager\nDetailed job responsibilities."
    assert run(client, a, [{**listing(req="R-1"), "raw": text}]).status_code == 201
    raw_id = groups(client)[0]["variants"][0]["raw_listing_id"]
    route = f"/api/workspace/discovery/listings/{raw_id}/evaluate"
    snapshot = client.get(route)
    assert snapshot.status_code == 200
    data = snapshot.json()
    assert data["raw"] == text and data["version"] == 1 and data["raw_listing_id"] == raw_id
    assert data["sha256"] == store.content_hash(text)
    assert data["status"] == "open" and data["recheck_required"] is False
    assert client.get(route, headers={"X-Test-User": "2"}).status_code == 404
    assert store.list_records(1, "opportunity") == []


def test_raw_listing_text_is_preserved_verbatim(client):
    a = source(client)
    raw = "FIXTURE ONLY\n  <b>Pay: 10-20</b>\t unicode ✓"
    run(client, a, [{**listing(req="R-1"), "raw": raw}])
    [record] = store.list_records(1, wd.RAW)
    assert record["data"]["raw"] == raw and record["data"]["fields"]["salary"] is None


def test_run_body_is_bounded_after_auth_and_before_parse(client, monkeypatch):
    a = source(client)
    path = f"/api/workspace/discovery/sources/{a}/runs"
    monkeypatch.setattr(wd, "MAX_RUN_BODY_BYTES", 4096)
    declared = client.post(path, content=b"{}", headers={"Content-Length": "999999999", "Content-Type": "application/json"})
    assert declared.status_code == 413
    streamed = client.post(path, content=(b"x" * 1024 for _ in range(8)), headers={"Content-Type": "application/json"})
    assert streamed.status_code == 413
    assert run(client, a, [listing(req="R-1")]).status_code == 201
    assert client.post(path, content=b"not json", headers={"Content-Type": "application/json"}).status_code == 422
    assert len(store.list_records(1, wd.RUN)) == 1


def test_run_aggregate_raw_text_is_capped(client, monkeypatch):
    a = source(client)
    monkeypatch.setattr(wd, "MAX_RUN_RAW_BYTES", 100)
    many = [{**listing(req=f"R-{i}"), "raw": "y" * 60} for i in range(2)]
    assert run(client, a, many).status_code == 422
    assert run(client, a, many[:1]).status_code == 201


def test_unauthenticated_run_is_refused_before_body_read(clock):
    def deny():
        raise HTTPException(401, "login required")
    app = FastAPI()
    app.include_router(wd.build_router(deny))
    response = TestClient(app).post("/api/workspace/discovery/sources/x/runs", content=b"x" * (wd.MAX_RUN_BODY_BYTES + 1),
                                    headers={"Content-Type": "application/json"})
    assert response.status_code == 401


def test_ranked_handoff_selects_best_variant_not_first_group_member(client):
    first, second = source(client, 'First'), source(client, 'Second')
    assert run(client, first, [listing(req='RANK-1', title='Program Manager')]).status_code == 201
    assert run(client, second, [listing(req='RANK-1', title='Technical Program Manager')]).status_code == 201
    ranked = results(client, intent(client, soft={'title_synonyms': ['Technical Program Manager']})['id'])['ranked']
    [group] = groups(client)
    assert len(group['variants']) == 2
    expected = next(v['raw_listing_id'] for v in group['variants'] if v['title'] == 'Technical Program Manager')
    assert ranked[0]['best_variant_id'] == expected
    assert expected in ranked[0]['matching_variant_ids']
    snapshot = client.get(f'/api/workspace/discovery/listings/{expected}/evaluate').json()
    assert snapshot['title'] == ranked[0]['title']


def test_ranked_freshness_is_for_the_selected_copy_not_another_copy(client, clock):
    older, newer = source(client, 'Older'), source(client, 'Newer')
    run(client, older, [listing(req='RANK-2', title='Technical Program Manager')])
    clock.advance(days=4)
    run(client, newer, [listing(req='RANK-2', title='Program Manager')])
    [group] = groups(client)
    assert group['recheck_required'] is False
    assert {v['recheck_required'] for v in group['variants']} == {True, False}
    ranked = results(client, intent(client, soft={'title_synonyms': ['Technical Program Manager']})['id'])['ranked']
    assert len(ranked) == 1
    assert ranked[0]['recheck_required'] is True
    assert ranked[0]['last_checked_at'] == T0.isoformat()
    assert ranked[0]['evaluable_variant_id'] != ranked[0]['best_variant_id']
    current = client.get(f"/api/workspace/discovery/listings/{ranked[0]['evaluable_variant_id']}/evaluate").json()
    assert current['evaluation_block'] is None
    selected = client.get(f"/api/workspace/discovery/listings/{ranked[0]['best_variant_id']}/evaluate").json()
    assert selected['evaluation_block'] and 'stale' in selected['evaluation_block']


def test_closed_group_cannot_be_split_to_reopen_its_copies(client):
    sid = source(client)
    assert run(client, sid, [listing(req="CLOSE-1", country=c) for c in ("IN", "US")]).status_code == 201
    [group] = groups(client)
    close = client.post(f"/api/workspace/discovery/groups/{group['id']}/close", json={},
                        headers={"If-Match": f"\"{group['revision']}\""})
    assert close.status_code == 200
    body = {"raw_listing_ids": [group["lineage_ids"][0]]}
    path = f"/api/workspace/discovery/groups/{group['id']}/unmerge"
    assert client.post(path, json=body).status_code == 428
    assert client.post(path, json=body, headers={"If-Match": f"\"{group['revision']}\""}).status_code == 412
    denied = client.post(path, json=body, headers={"If-Match": f"\"{close.json()['revision']}\""})
    assert denied.status_code == 409 and "closed group" in denied.json()["detail"]
    assert len(groups(client)) == 1 and groups(client)[0]["status"] == "closed"
    for raw_id in group["lineage_ids"]:
        assert client.get(f"/api/workspace/discovery/listings/{raw_id}/evaluate").json()["evaluation_block"]


def test_explicitly_closed_copy_is_not_an_evaluable_match(client):
    sid = source(client)
    run(client, sid, [listing(req="CLOSE-2", country="IN", closed_signal=True),
                      listing(req="CLOSE-2", country="US")])
    [group] = groups(client)
    assert group["status"] == "open"
    closed = next(v for v in group["variants"] if v["state"] == "closed")
    assert "closed" in client.get(f"/api/workspace/discovery/listings/{closed['raw_listing_id']}/evaluate").json()["evaluation_block"]
    ranked = results(client, intent(client, include_unknowns=True)["id"])["ranked"]
    assert len(ranked) == 1 and closed["raw_listing_id"] not in ranked[0]["matching_variant_ids"]
    assert ranked[0]["evaluable_variant_id"] == ranked[0]["best_variant_id"]


def test_network_discovery_flag_follows_enabled_acknowledged_sources(client):
    from forge_resume import workspace_home

    home = FastAPI()
    home.include_router(workspace_home.build_router(_user))
    home_client = TestClient(home)
    assert home_client.get("/api/workspace/capabilities").json()["features"]["network_discovery"] is False
    caps = client.get("/api/workspace/discovery/capabilities").json()
    assert caps["network_sources_active"] is False and caps["network_requests"] == 0
    board = client.post("/api/workspace/discovery/sources",
                        json={"name": "GH board", "capability": "greenhouse", "board_id": "fixture-board"}).json()
    assert home_client.get("/api/workspace/capabilities").json()["features"]["network_discovery"] is False
    patched = client.patch(f"/api/workspace/discovery/sources/{board['id']}",
                           json={"enabled": True, "acknowledge_terms": True}, headers={"If-Match": '"1"'})
    assert patched.status_code == 200, patched.text
    assert home_client.get("/api/workspace/capabilities").json()["features"]["network_discovery"] is True
    assert client.get("/api/workspace/discovery/capabilities").json()["network_sources_active"] is True


def test_discovery_network_request_count_is_todays_runs(client, clock):
    store.create(1, wd.RUN, {"recorded_at": clock.moment.isoformat(), "network_requests": 1, "source_id": "s"})
    store.create(1, wd.RUN, {"recorded_at": (clock.moment - timedelta(days=2)).isoformat(), "network_requests": 1,
                             "source_id": "s"})
    assert client.get("/api/workspace/discovery/capabilities").json()["network_requests"] == 1
