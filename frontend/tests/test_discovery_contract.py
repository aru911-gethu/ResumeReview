"""Discovery UI request bodies, produced by the real frontend builders, are accepted by the discovery router.

All inputs are synthetic fixtures from discovery-forms.ts; none is a real posting.
"""
import json
import shutil
import socket
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from forge_resume import auth
from forge_resume import workspace_discovery as wd
from forge_resume import workspace_store as store
from forge_resume.config import settings

FRONTEND = Path(__file__).resolve().parents[1]
API = "/api/workspace/discovery"
T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)


def _user(x_test_user: int = Header(default=1)):
    return auth.User(id=x_test_user, username=f"user{x_test_user}")


@pytest.fixture(scope="module")
def bodies():
    runner = shutil.which("bun") or shutil.which("node")
    if not runner or not _is_bun(runner):
        pytest.skip("bun is needed to execute the TypeScript form builders")
    out = subprocess.run([runner, "run", "tests/discovery-contract.ts"], cwd=FRONTEND, capture_output=True, text=True,
                         timeout=60, check=True)
    return json.loads(out.stdout)


def _is_bun(runner):
    try:
        probe = subprocess.run([runner, "-e", "console.log(typeof Bun)"], capture_output=True, text=True, timeout=10)
        return probe.stdout.strip() == "object"
    except (OSError, subprocess.SubprocessError):
        return False


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(wd, "now", lambda: T0)
    monkeypatch.setattr(store, "now", lambda: T0.isoformat())
    app = FastAPI()
    app.include_router(wd.build_router(_user))
    return TestClient(app)


def test_builders_report_no_problems_for_valid_forms_and_block_ambiguous_ones(bodies):
    problems = bodies["problems"]
    assert problems["manual_source"] == problems["succeeded_run"] == problems["failed_run"] == problems["intent"] == []
    assert problems["failed_without_code"] and problems["intent_unknowns_unset"]


def test_network_source_is_never_sent_enabled(bodies, client):
    body = bodies["network_source"]
    assert body["enabled"] is False
    created = client.post(f"{API}/sources", json=body)
    assert created.status_code == 201, created.text
    entry = client.get(f"{API}/coverage").json()["sources"][0]
    assert entry["is_gap"] and entry["open_listings_last_known"] is None


def test_manual_runs_and_intent_round_trip(bodies, client):
    source = client.post(f"{API}/sources", json=bodies["manual_source"])
    assert source.status_code == 201, source.text
    sid = source.json()["id"]
    ok = client.post(f"{API}/sources/{sid}/runs", json=bodies["succeeded_run"])
    assert ok.status_code == 201, ok.text
    assert ok.json()["data"]["status"] == "succeeded"
    replay = client.post(f"{API}/sources/{sid}/runs", json=bodies["succeeded_run"])
    assert replay.json()["replayed"] is True
    groups = client.get(f"{API}/groups").json()
    assert len(groups) == 2
    failed = client.post(f"{API}/sources/{sid}/runs", json=bodies["failed_run"])
    assert failed.status_code == 201, failed.text
    assert failed.json()["data"]["status"] == "failed" and failed.json()["data"]["counts"]["closed_count"] == 0
    entry = next(s for s in client.get(f"{API}/coverage").json()["sources"] if s["name"] == "FIXTURE manual source")
    assert entry["state"] == "failed" and entry["is_gap"] and entry["last_error"] == "site_unavailable"

    assert bodies["intent_roundtrip"] == bodies["intent"]
    intent = client.post(f"{API}/intents", json=bodies["intent"])
    assert intent.status_code == 201, intent.text
    record = intent.json()
    updated = client.put(f"{API}/intents/{record['id']}", json=bodies["intent_roundtrip"],
                         headers={"If-Match": f'"{record["revision"]}"'})
    assert updated.status_code == 200, updated.text
    assert client.get(f"{API}/intents/{record['id']}/results").status_code == 200
