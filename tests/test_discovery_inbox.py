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
