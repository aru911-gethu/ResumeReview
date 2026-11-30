"""UC-07 acceptance: safe fetcher, official job APIs and job-alert import. Offline: every response is a
synthetic fixture shaped like the public APIs; no real posting or network access.

Oracle for docs/product/usecases/UC-07-india-discovery.md.
"""
import json
import socket
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from forge_resume import auth, discovery_adapters as da, discovery_fetch as df
from forge_resume import workspace_discovery as wd, workspace_store as store
from forge_resume.config import settings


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


GREENHOUSE = {"jobs": [
    {"id": 101, "title": "Technical Program Manager", "location": {"name": "Bengaluru, India"},
     "absolute_url": "https://boards.greenhouse.io/fixtureco/jobs/101", "updated_at": "2026-11-20T10:00:00-05:00",
     "content": "&lt;p&gt;Lead &lt;b&gt;launches&lt;/b&gt;.&lt;/p&gt;"},
    {"id": 102, "title": "Product Manager", "location": {"name": "Remote - US"},
     "absolute_url": "https://boards.greenhouse.io/fixtureco/jobs/102", "updated_at": "2026-11-21T10:00:00Z",
     "content": "Own roadmap."}]}
LEVER = [{"id": "abc-1", "text": "Program Manager", "categories": {"location": "Mumbai", "commitment": "Full-time"},
          "hostedUrl": "https://jobs.lever.co/fixture/abc-1", "createdAt": 1764000000000, "descriptionPlain": "Run programs."}]
ASHBY = {"jobs": [{"id": "z9", "title": "Product Manager", "location": "Hyderabad", "jobUrl": "https://jobs.ashbyhq.com/fixture/z9",
                   "publishedAt": "2026-11-25T00:00:00.000+00:00", "descriptionPlain": "Ship things."}]}
FREEHIRE = {"data": [{"title": "Program Manager", "company": {"name": "Fixture Labs"}, "external_id": "fh-7",
                      "apply_url": "https://freehire.me/jobs/fh-7", "location": "Pune, Maharashtra, India",
                      "posted_at": "2026-11-28", "description": "Coordinate teams."}], "meta": {"total": 1}}
ADZUNA = {"results": [
    {"id": "555", "title": "Senior Program Manager", "company": {"display_name": "Fixture Retail"},
     "location": {"display_name": "Chennai, Tamil Nadu"}, "redirect_url": "https://www.adzuna.in/details/555",
     "created": "2026-11-27T08:00:00Z", "description": "Deliver programs.", "salary_min": 2000000, "salary_max": 3000000,
     "salary_is_predicted": "1"},
    {"id": "556", "title": "Program Lead", "company": {"display_name": "Fixture Bank"},
     "location": {"display_name": "Gurugram, Haryana"}, "redirect_url": "https://www.adzuna.in/details/556",
     "created": "2026-11-26T08:00:00Z", "description": "Lead.", "salary_min": 2500000, "salary_max": 3500000,
     "salary_is_predicted": "0"}]}


def fake_get(responses, seen):
    def get(url, *, allowed_hosts, params=None, **kwargs):
        seen.append((url, dict(params or {}), set(allowed_hosts)))
        host = urlparse(url).hostname
        assert host in allowed_hosts
        return json.dumps(responses[host]).encode("utf-8")
    return get


# --- safe fetcher ----------------------------------------------------------------------------

def test_safe_get_refuses_unsafe_targets(monkeypatch):
    with pytest.raises(df.FetchError) as err:
        df.safe_get("http://api.lever.co/v0/postings/x", allowed_hosts={"api.lever.co"})
    assert err.value.code == "scheme_not_allowed"
    with pytest.raises(df.FetchError) as err:
        df.safe_get("https://evil.example/x", allowed_hosts={"api.lever.co"})
    assert err.value.code == "host_not_allowed"
    for address in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "100.64.0.1", "::1"):
        monkeypatch.setattr(df, "_resolve", lambda host, a=address: [a])
        monkeypatch.setattr(df, "_open", lambda *a, **k: (_ for _ in ()).throw(AssertionError("opened")))
        with pytest.raises(df.FetchError) as err:
            df.safe_get("https://api.lever.co/v0/postings/x", allowed_hosts={"api.lever.co"})
        assert err.value.code == "private_address", address


class _Resp:
    def __init__(self, status=200, body=b"{}", location=None):
        self.status, self._body, self.headers = status, body, {"Location": location} if location else {}

    def read(self, n=-1):
        return self._body if n < 0 else self._body[:n]

    def close(self):
        pass


def test_safe_get_limits_redirects_size_and_ignores_proxies(monkeypatch):
    monkeypatch.setattr(df, "_resolve", lambda host: ["93.184.216.34"])
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    seen = []

    def opener(url, headers, timeout):
        seen.append((url, headers))
        return _Resp(body=b"x" * 50)

    monkeypatch.setattr(df, "_open", opener)
    assert df.safe_get("https://api.lever.co/a", allowed_hosts={"api.lever.co"}, params={"q": "pm"}) == b"x" * 50
    assert seen[0][0] == "https://api.lever.co/a?q=pm"
    assert "forge-resume" in seen[0][1]["User-Agent"] and "Cookie" not in seen[0][1]
    assert df.uses_proxies() is False
    with pytest.raises(df.FetchError) as err:
        df.safe_get("https://api.lever.co/a", allowed_hosts={"api.lever.co"}, max_bytes=10)
    assert err.value.code == "too_large"
    monkeypatch.setattr(df, "_open", lambda url, headers, timeout: _Resp(302, location="https://evil.example/x"))
    with pytest.raises(df.FetchError) as err:
        df.safe_get("https://api.lever.co/a", allowed_hosts={"api.lever.co"})
    assert err.value.code == "host_not_allowed"
    monkeypatch.setattr(df, "_open", lambda url, headers, timeout: _Resp(302, location="https://api.lever.co/again"))
    with pytest.raises(df.FetchError) as err:
        df.safe_get("https://api.lever.co/a", allowed_hosts={"api.lever.co"})
    assert err.value.code == "too_many_redirects"
    monkeypatch.setattr(df, "_open", lambda url, headers, timeout: _Resp(503))
    with pytest.raises(df.FetchError) as err:
        df.safe_get("https://api.lever.co/a", allowed_hosts={"api.lever.co"})
    assert err.value.code == "http_503"


# --- adapters --------------------------------------------------------------------------------

def test_board_adapters_map_postings_and_india():
    seen = []
    get = fake_get({"boards-api.greenhouse.io": GREENHOUSE, "api.lever.co": LEVER, "api.ashbyhq.com": ASHBY}, seen)
    gh = da.fetch_listings({"capability": "greenhouse", "board_id": "fixtureco", "employer": "FixtureCo"}, get=get)
    assert gh["complete_snapshot"] is True and len(gh["listings"]) == 2
    first = gh["listings"][0]
    assert first["employer"] == "FixtureCo" and first["title"] == "Technical Program Manager"
    assert first["requisition_id"] == "101" and first["apply_url"].startswith("https://boards.greenhouse.io/")
    assert first["locations"] == [{"label": "Bengaluru, India", "country": "IN"}]
    assert gh["listings"][1]["locations"] == [{"label": "Remote - US", "country": None}]
    assert "Lead launches." in first["raw"] and "<" not in first["raw"]
    assert first["posted_at_basis"] is None and first["updated_at_basis"] == "source_field"
    assert seen[0][0] == "https://boards-api.greenhouse.io/v1/boards/fixtureco/jobs" and seen[0][1] == {"content": "true"}
    lv = da.fetch_listings({"capability": "lever", "board_id": "fixture", "employer": None}, get=get)
    assert lv["listings"][0]["employer"] == "fixture" and lv["listings"][0]["locations"][0]["country"] == "IN"
    assert lv["listings"][0]["posted_at"].startswith("2025-") and lv["listings"][0]["posted_at_basis"] == "source_field"
    ab = da.fetch_listings({"capability": "ashby", "board_id": "fixture", "employer": "Fixture"}, get=get)
    assert ab["listings"][0]["requisition_id"] == "z9" and ab["listings"][0]["locations"][0]["country"] == "IN"


def test_search_adapters_freehire_and_adzuna(monkeypatch):
    seen = []
    get = fake_get({"freehire.me": FREEHIRE, "api.adzuna.com": ADZUNA}, seen)
    fh = da.fetch_listings({"capability": "freehire", "query": "program manager", "country": "in", "employer": None}, get=get)
    assert fh["complete_snapshot"] is False
    assert fh["listings"][0]["employer"] == "Fixture Labs" and fh["listings"][0]["locations"][0]["country"] == "IN"
    assert seen[0][1]["q"] == "program manager" and seen[0][1]["countries"] == "in"
    monkeypatch.setattr(settings, "adzuna_app_id", "", raising=False)
    monkeypatch.setattr(settings, "adzuna_app_key", "", raising=False)
    with pytest.raises(df.FetchError) as err:
        da.fetch_listings({"capability": "adzuna", "query": "program manager", "country": "in", "employer": None}, get=get)
    assert err.value.code == "adzuna_key_missing" and len(seen) == 1
    monkeypatch.setattr(settings, "adzuna_app_id", "id-1")
    monkeypatch.setattr(settings, "adzuna_app_key", "key-1")
    az = da.fetch_listings({"capability": "adzuna", "query": "program manager", "country": "in", "employer": None}, get=get)
    url, params, _ = seen[-1]
    assert url == "https://api.adzuna.com/v1/api/jobs/in/search/1" and params["app_id"] == "id-1" and params["what"] == "program manager"
    predicted, real = az["listings"]
    assert predicted.get("salary") is None
    assert real["salary"] == {"min": 2500000, "max": 3500000, "currency": "INR", "pay_period": "year"}


# --- sources, terms and fetch ----------------------------------------------------------------

def make(client, **body):
    return client.post("/api/workspace/discovery/sources", json=body)


def test_terms_acknowledgment_required_and_required_fields(client):
    assert make(client, name="GH", capability="greenhouse").status_code == 422          # board_id missing
    assert make(client, name="FH", capability="freehire").status_code == 422            # query missing
    refused = make(client, name="GH", capability="greenhouse", board_id="fixtureco", enabled=True)
    assert refused.status_code == 409 and refused.json()["detail"] == wd.CONNECTOR_BLOCK
    ok = make(client, name="GH", capability="greenhouse", board_id="fixtureco", enabled=True, acknowledge_terms=True)
    assert ok.status_code == 201
    data = ok.json()["data"]
    assert data["enabled"] is True and data["terms_review"] == "acknowledged" and data["terms_acknowledged_at"]
    fh = make(client, name="FH", capability="freehire", query="program manager").json()
    assert fh["data"]["country"] == "in" and fh["data"]["terms_review"] == "not_reviewed"
    patched = client.patch(f"/api/workspace/discovery/sources/{fh['id']}", json={"enabled": True, "acknowledge_terms": True},
                           headers={"If-Match": f'"{fh["revision"]}"'})
    assert patched.status_code == 200 and patched.json()["data"]["enabled"] is True
    crawler = make(client, name="C", capability="crawler", enabled=True, acknowledge_terms=True)
    assert crawler.status_code == 409 and crawler.json()["detail"] == wd.CONNECTOR_BLOCK
    caps = client.get("/api/workspace/discovery/capabilities").json()
    assert set(caps["fetchable_sources"]) == {"greenhouse", "lever", "ashby", "freehire", "adzuna"}
    assert caps["alert_email_import"] is True and caps["terms_acknowledgment_required"] is True
    assert caps["ff_crawler"] is False and caps["automatic_apply"] is False


def test_fetch_records_runs_and_outage_closes_nothing(client, monkeypatch):
    seen = []
    monkeypatch.setattr(da, "safe_get", fake_get({"boards-api.greenhouse.io": GREENHOUSE}, seen))
    src = make(client, name="GH", capability="greenhouse", board_id="fixtureco", employer="FixtureCo",
               enabled=True, acknowledge_terms=True).json()
    r = client.post(f"/api/workspace/discovery/sources/{src['id']}/fetch")
    assert r.status_code == 201, r.text
    run = r.json()["data"]
    assert run["method"] == "network_fetch" and run["network_requests"] == 1 and run["status"] == "succeeded"
    assert run["counts"]["new"] == 2 and run["complete_snapshot"] is True
    open_before = [x for x in store.list_records(1, wd.RAW) if x["data"]["state"] == "open"]
    assert len(open_before) == 2

    def down(url, **kw):
        raise df.FetchError("http_503")
    monkeypatch.setattr(da, "safe_get", down)
    failed = client.post(f"/api/workspace/discovery/sources/{src['id']}/fetch").json()["data"]
    assert failed["status"] == "failed" and failed["error_code"] == "http_503"
    assert len([x for x in store.list_records(1, wd.RAW) if x["data"]["state"] == "open"]) == 2
    entry = client.get("/api/workspace/discovery/coverage").json()["sources"][0]
    assert entry["state"] == "failed" and entry["is_gap"] is True


def test_large_board_fits_the_run_caps(client, monkeypatch):
    # Found live: a real Lever board (~200 postings with descriptions) exceeded 2 MB.
    big = [{"id": f"id-{i}", "text": f"Role {i}", "categories": {"location": "Bengaluru"},
            "hostedUrl": f"https://jobs.lever.co/fixture/id-{i}", "descriptionPlain": "x" * 19_000} for i in range(300)]
    seen = []
    monkeypatch.setattr(da, "safe_get", fake_get({"api.lever.co": big}, seen))
    src = make(client, name="LV", capability="lever", board_id="fixture", enabled=True, acknowledge_terms=True).json()
    run = client.post(f"/api/workspace/discovery/sources/{src['id']}/fetch").json()["data"]
    assert run["status"] == "succeeded" and run["counts"]["new"] == 300
    total = sum(len(r["data"]["raw"].encode("utf-8")) for r in store.list_records(1, wd.RAW))
    assert total <= wd.MAX_RUN_RAW_BYTES


def test_fetch_requires_enabled_acknowledged_network_source(client):
    off = make(client, name="GH", capability="greenhouse", board_id="fixtureco").json()
    assert client.post(f"/api/workspace/discovery/sources/{off['id']}/fetch").status_code == 409
    manual = make(client, name="Paste", capability="manual_import", enabled=True).json()
    assert client.post(f"/api/workspace/discovery/sources/{manual['id']}/fetch").status_code == 409
    entry = {e["source_id"]: e for e in client.get("/api/workspace/discovery/coverage").json()["sources"]}[off["id"]]
    assert entry["state"] == "disabled_pending_terms_review"


# --- job-alert email import ------------------------------------------------------------------

NAUKRI_HTML = """<html><body>
<a href="https://click.naukri.com/track?u=https%3A%2F%2Fwww.naukri.com%2Fjob-listings-senior-program-manager-fixture-tech-bengaluru-8-to-12-years-281125001234%3Fsrc%3Dalert">Senior Program Manager</a>
<div>Fixture Tech</div>
<a href="https://www.naukri.com/job-listings-product-manager-fixture-soft-pune-5-to-9-years-281125005678">Product Manager</a>
<div>Fixture Soft</div>
<a href="https://www.naukri.com/job-listings-senior-program-manager-fixture-tech-bengaluru-8-to-12-years-281125001234">Senior Program Manager</a>
<a href="https://www.naukri.com/mnjuser/profile">Update profile</a>
</body></html>"""

LINKEDIN_TEXT = """Your job alert for program manager in India

Technical Program Manager
Fixture Cloud
Bengaluru, Karnataka, India
View job: https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=abc

Program Manager, AI
Fixture AI
Hyderabad
https://www.linkedin.com/jobs/view/4087654321
"""

IIMJOBS_EML = """From: alerts@iimjobs.com
To: someone@example.com
Subject: New jobs for you
MIME-Version: 1.0
Content-Type: text/html; charset=utf-8
Content-Transfer-Encoding: quoted-printable

<a href=3D"https://www.iimjobs.com/j/fixture-bank-program-manager-digital-6-10-yrs-1499999">Program=
 Manager - Digital</a><p>Fixture Bank</p>
"""


def test_parse_alert_naukri_html_with_tracking_and_dedupe():
    parsed = da.parse_alert(NAUKRI_HTML)
    ids = [l["requisition_id"] for l in parsed["listings"]]
    assert ids == ["naukri:281125001234", "naukri:281125005678"]
    first = parsed["listings"][0]
    assert first["title"] == "Senior Program Manager" and first["employer"] == "Fixture Tech"
    assert first["apply_url"] == "https://www.naukri.com/job-listings-senior-program-manager-fixture-tech-bengaluru-8-to-12-years-281125001234"
    assert parsed["links_seen"] >= 3


def test_parse_alert_linkedin_text_and_iimjobs_eml():
    li = da.parse_alert(LINKEDIN_TEXT)["listings"]
    assert [(l["requisition_id"], l["title"], l["employer"]) for l in li] == [
        ("linkedin:4012345678", "Technical Program Manager", "Fixture Cloud"),
        ("linkedin:4087654321", "Program Manager, AI", "Fixture AI")]
    assert li[0]["apply_url"] == "https://www.linkedin.com/jobs/view/4012345678"
    iim = da.parse_alert(IIMJOBS_EML)["listings"]
    assert [(l["requisition_id"], l["title"], l["employer"]) for l in iim] == [
        ("iimjobs:1499999", "Program Manager - Digital", "Fixture Bank")]


def test_alert_import_route_records_replayable_run(client):
    manual = make(client, name="Alerts", capability="manual_import", enabled=True).json()
    r = client.post(f"/api/workspace/discovery/sources/{manual['id']}/alerts", json={"text": LINKEDIN_TEXT})
    assert r.status_code == 201, r.text
    run = r.json()["data"]
    assert run["method"] == "alert_email" and run["counts"]["new"] == 2 and run["complete_snapshot"] is False
    again = client.post(f"/api/workspace/discovery/sources/{manual['id']}/alerts", json={"text": LINKEDIN_TEXT})
    assert again.json()["replayed"] is True
    assert len(store.list_records(1, wd.RAW)) == 2
    network = make(client, name="GH", capability="greenhouse", board_id="x").json()
    assert client.post(f"/api/workspace/discovery/sources/{network['id']}/alerts", json={"text": LINKEDIN_TEXT}).status_code == 409
