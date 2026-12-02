"""UC-11 S2.1-S2.5: check all due sources, triage and the inbox, overlap and AI opinion, prepare. Offline."""
import json
import socket
from datetime import timedelta
from urllib.parse import urlparse

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from forge_resume import auth, discovery_adapters as da, discovery_fetch as df
from forge_resume import workspace_discovery as wd, workspace_store as store
from forge_resume.config import settings
from test_discovery_connectors import GREENHOUSE, LEVER

W = "/api/workspace/discovery"


def _user(x_test_user: int = Header(default=1)):
    return auth.User(id=x_test_user, username=f"user{x_test_user}")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(wd.build_router(_user))
    return TestClient(app)


@pytest.fixture
def net(monkeypatch):
    seen = []
    failing = set()

    def get(url, *, allowed_hosts, params=None, **kwargs):
        host = urlparse(url).hostname
        seen.append(host)
        if host in failing:
            raise df.FetchError("http_503")
        return json.dumps({"boards-api.greenhouse.io": GREENHOUSE, "api.lever.co": LEVER}[host]).encode("utf-8")

    monkeypatch.setattr(da, "safe_get", get)
    return seen, failing


def _source(client, **body):
    out = client.post(f"{W}/sources", json=body)
    assert out.status_code == 201, out.text
    return out.json()


def _gh(client):
    return _source(client, name="GH", capability="greenhouse", board_id="fixtureco", enabled=True, acknowledge_terms=True)


def _lv(client):
    return _source(client, name="LV", capability="lever", board_id="fixture", enabled=True, acknowledge_terms=True)


def _check(client, force=False):
    out = client.post(f"{W}/check", json={"force": force})
    assert out.status_code == 201, out.text
    return out.json()


def test_check_skips_recent_sources_without_a_request(client, net):
    seen, _ = net
    gh = _gh(client)
    first = _check(client)
    assert seen == ["boards-api.greenhouse.io"] and first["data"]["network_requests"] == 1
    second = _check(client)
    assert len(seen) == 1 and second["data"]["network_requests"] == 0
    [entry] = second["data"]["results"]
    assert entry["source_id"] == gh["id"] and entry["reason"] == "checked_recently" and entry["next_due_at"]


def test_force_still_respects_the_floor(client, net, monkeypatch):
    seen, _ = net
    _gh(client)
    _check(client)
    assert _check(client, force=True)["data"]["network_requests"] == 0
    later = wd.now() + timedelta(minutes=wd.FORCE_FLOOR_MINUTES + 1)
    monkeypatch.setattr(wd, "now", lambda: later)
    assert _check(client, force=True)["data"]["network_requests"] == 1 and len(seen) == 2


def test_check_never_fetches_unacknowledged_or_manual_sources(client, net):
    seen, _ = net
    fh = _source(client, name="FH", capability="freehire", query="program manager")
    manual = _source(client, name="Pasted", capability="manual_import")
    off = _source(client, name="GH off", capability="greenhouse", board_id="other", acknowledge_terms=True)
    out = _check(client)
    assert seen == [] and out["data"]["network_requests"] == 0
    reasons = {r["source_id"]: r["reason"] for r in out["data"]["results"]}
    assert reasons == {fh["id"]: "source_disabled", manual["id"]: "manual_source", off["id"]: "source_disabled"}


def test_check_records_one_summary(client, net):
    _gh(client)
    out = _check(client)
    checks = store.list_records(1, wd.CHECK)
    assert [c["id"] for c in checks] == [out["id"]]
    data = out["data"]
    assert data["trigger"] == "manual" and data["force"] is False and data["new"] == 2 and data["new_version"] == 0
    assert data["started_at"] <= data["finished_at"]
    assert [c["id"] for c in client.get(f"{W}/checks", params={"limit": 10}).json()] == [out["id"]]


def test_one_failing_source_does_not_stop_the_others(client, net):
    seen, failing = net
    failing.add("api.lever.co")
    lv, gh = _lv(client), _gh(client)
    out = _check(client)
    by = {r["source_id"]: r for r in out["data"]["results"]}
    assert by[lv["id"]]["outcome"] == "failed" and by[lv["id"]]["error_code"] == "http_503"
    assert by[gh["id"]]["outcome"] == "succeeded" and out["data"]["network_requests"] == 2
    again = _check(client)
    assert {r["reason"] for r in again["data"]["results"]} == {"checked_recently"} and len(seen) == 2


# --- S2.2 triage and the inbox -------------------------------------------------------------------

from forge_resume import workspace_career as career
from forge_resume import workspace_fit as fit


def _intent(client):
    out = client.post(f"{W}/intents", json={"name": "TPM", "include_unknowns": True})
    assert out.status_code == 201, out.text
    return out.json()


def _inbox(client, intent_id, **params):
    out = client.get(f"{W}/inbox", params={"intent_id": intent_id, **params})
    assert out.status_code == 200, out.text
    return out.json()


def _triage(client, group_id, state, user=1, revision=None):
    if revision is None:
        revision = client.get(f"{W}/groups/{group_id}", headers={"X-Test-User": str(user)}).json()["revision"]
    return client.post(f"{W}/groups/{group_id}/triage", json={"state": state},
                       headers={"If-Match": f'"{revision}"', "X-Test-User": str(user)})


def test_untriaged_group_reads_as_new(client, net):
    _gh(client)
    _check(client)
    intent = _intent(client)
    items = _inbox(client, intent["id"])["items"]
    assert len(items) == 2 and {i["triage"] for i in items} == {"new"}
    assert client.get(f"{W}/groups/{items[0]['group_id']}").json()["triage"]["state"] == "new"


def test_triage_needs_if_match_and_is_owner_scoped(client, net):
    _gh(client)
    _check(client)
    gid = _inbox(client, _intent(client)["id"])["items"][0]["group_id"]
    assert client.post(f"{W}/groups/{gid}/triage", json={"state": "saved"}).status_code == 428
    assert _triage(client, gid, "saved", user=2, revision=1).status_code == 404
    out = _triage(client, gid, "saved")
    assert out.status_code == 200 and out.json()["triage"]["state"] == "saved" and out.headers["ETag"]
    assert client.post(f"{W}/groups/{gid}/triage", json={"state": "nope"}, headers={"If-Match": '"9"'}).status_code == 422


def test_inbox_keeps_rank_order_and_adds_salary_fit(client, net):
    _gh(client)
    _check(client)
    intent = _intent(client)
    inbox = _inbox(client, intent["id"])
    ranked = client.get(f"{W}/intents/{intent['id']}/results").json()
    assert [i["group_id"] for i in inbox["items"]] == [r["group_id"] for r in ranked["ranked"]]
    for item in inbox["items"]:
        assert item["salary_fit"]["state"] == "unknown" and item["is_new"] is False
        assert set(item["freshness"]) == {"posted_at", "posted_at_basis", "last_checked_at", "recheck_required"}
        assert item["opportunity_id"] is None
    assert inbox["counts"] == {"new": 2, "saved": 0, "selected": 0, "dismissed": 0}
    assert inbox["last_check"]["id"] == store.list_records(1, wd.CHECK)[0]["id"]
    assert inbox["excluded_count"] == len(ranked["excluded"]) and "coverage" in inbox and inbox["ranking_version"]


def test_salary_fit_uses_the_listing_pay_without_conversion():
    listing = {"min": 3000000, "max": 3600000, "currency": "INR", "pay_period": "year"}
    target = {"salary": {"min": 3300000, "currency": "INR", "pay_period": "year"}}
    assert wd._listing_salary_fit(listing, target)["state"] == "meets"
    assert wd._listing_salary_fit({**listing, "currency": "USD"}, target)["state"] == "not_comparable"
    assert wd._listing_salary_fit(listing, target)["basis"] == "employer_listed"
    assert wd._listing_salary_fit(None, target)["state"] == "unknown"


def test_inbox_hides_dismissed_by_default(client, net):
    _gh(client)
    _check(client)
    intent = _intent(client)
    gid = _inbox(client, intent["id"])["items"][0]["group_id"]
    assert _triage(client, gid, "dismissed").status_code == 200
    shown = _inbox(client, intent["id"])
    assert gid not in [i["group_id"] for i in shown["items"]] and shown["counts"]["dismissed"] == 1
    assert gid in [i["group_id"] for i in _inbox(client, intent["id"], include_dismissed="true")["items"]]


def test_inbox_links_groups_that_already_have_a_role(client, net):
    _gh(client)
    _check(client)
    intent = _intent(client)
    item = _inbox(client, intent["id"])["items"][0]
    raw = store.get(1, wd.RAW, item["evaluable_variant_id"])
    data = raw["data"]
    role = career._create_opportunity(1, career.OpportunityIn(
        title=data["fields"]["title"], company=data["fields"]["employer"], jd=data["raw"],
        url=data["fields"]["apply_url"], lens="technical-program-manager", discovery_raw_listing_id=raw["id"],
        discovery_version=data["version"], discovery_sha256=store.content_hash(data["raw"])))
    linked = {i["group_id"]: i["opportunity_id"] for i in _inbox(client, intent["id"])["items"]}
    assert linked[item["group_id"]] == role["id"]
