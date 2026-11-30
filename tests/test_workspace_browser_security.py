"""Offline browser egress-defense header checks (technical design 11.5, PRD OP-08).

These assert served headers and HTML text only. They do not load a browser and
are not evidence that the UI makes zero third-party requests.
"""
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.staticfiles import StaticFiles

from forge_resume import main, workspace_career, workspace_render
from forge_resume.config import settings

ROOT = Path(__file__).resolve().parents[1]
LEGACY_WEB = ROOT / "src" / "forge_resume" / "web"
EXTERNAL = re.compile(r"(?:https?:)?//[a-z0-9.-]+\.[a-z]{2,}", re.IGNORECASE)
REQUIRED = {
    "default-src": ["'self'"],
    "script-src": ["'self'"],
    "connect-src": ["'self'"],
    "object-src": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'none'"],
}
LOCAL_SOURCES = {"'self'", "'none'", "'unsafe-inline'", "data:"}


def _directives(policy: str) -> dict[str, list[str]]:
    parsed = {}
    for part in policy.split(";"):
        tokens = part.split()
        if tokens:
            parsed[tokens[0].lower()] = tokens[1:]
    return parsed


def _assert_self_only_html(response):
    assert response.headers["content-type"].startswith("text/html")
    policy = _directives(response.headers["content-security-policy"])
    for name, sources in REQUIRED.items():
        assert policy[name] == sources, name
    for name, sources in policy.items():
        assert set(sources) <= LOCAL_SOURCES, (name, sources)
        if name != "style-src":
            assert "'unsafe-inline'" not in sources, name
    assert "'unsafe-eval'" not in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
    assert response.headers["x-frame-options"] == "DENY"


def _assert_private_api(response, content_type="application/json"):
    assert response.headers["content-type"].startswith(content_type)
    assert "content-security-policy" not in response.headers
    assert "x-frame-options" not in response.headers
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


@pytest.fixture
def temporary_routes():
    added = []

    def add(path, endpoint):
        main.app.add_api_route(path, endpoint, methods=["GET"])
        route = main.app.router.routes.pop()
        main.app.router.routes.insert(0, route)
        added.append(route)

    yield add
    for route in added:
        main.app.router.routes.remove(route)


def test_legacy_and_react_entry_html_have_no_third_party_references():
    for path in (LEGACY_WEB / "index.html", ROOT / "frontend" / "index.html"):
        text = path.read_text(encoding="utf-8")
        assert not EXTERNAL.search(text), path
        assert "fonts.googleapis.com" not in text and "fonts.gstatic.com" not in text
    css = (LEGACY_WEB / "style.css").read_text(encoding="utf-8")
    assert "@import" not in css and not EXTERNAL.search(css)


def test_served_html_has_self_only_csp():
    client = TestClient(main.app)
    for path in ("/", "/index.html"):
        response = client.get(path)
        assert response.status_code == 200
        _assert_self_only_html(response)
        if main._web_root.name == "web":
            assert not EXTERNAL.search(response.text)


def test_react_bundle_html_gets_same_policy(tmp_path):
    (tmp_path / "index.html").write_text('<div id="root"></div><script type="module" src="/assets/a.js"></script>',
                                         encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.js").write_text("export {}", encoding="utf-8")
    bundle = Starlette()
    bundle.mount("/", StaticFiles(directory=tmp_path, html=True))
    client = TestClient(main.BrowserSecurityHeaders(bundle))
    _assert_self_only_html(client.get("/"))
    script = client.get("/assets/a.js")
    assert "javascript" in script.headers["content-type"]
    assert "content-security-policy" not in script.headers
    assert script.headers["x-content-type-options"] == "nosniff"


def test_static_assets_keep_content_types_and_get_nosniff():
    if main._web_root.name != "web":
        pytest.skip("legacy fallback not mounted on this test snapshot")
    client = TestClient(main.app)
    script = client.get("/app.js")
    style = client.get("/style.css")
    assert "javascript" in script.headers["content-type"]
    assert style.headers["content-type"].startswith("text/css")
    for response in (script, style):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "content-security-policy" not in response.headers
    missing = client.get("/missing-asset.js")
    assert missing.status_code == 404
    assert missing.headers["x-content-type-options"] == "nosniff"


def test_api_success_and_error_are_private_and_not_html_policies():
    client = TestClient(main.app)
    listed = client.get("/api/jobs")
    assert listed.status_code == 200 and listed.json() == []
    _assert_private_api(listed)
    missing = client.get("/api/jobs/999")
    assert missing.status_code == 404 and missing.json() == {"detail": "job not found"}
    _assert_private_api(missing)
    invalid = client.post("/api/jobs", json={})
    assert invalid.status_code == 422
    _assert_private_api(invalid)
    health = client.get("/health")
    assert health.json() == {"status": "ok", "app": "forge_resume"}
    assert "content-security-policy" not in health.headers and "cache-control" not in health.headers


@pytest.mark.no_auth_override
def test_middleware_rejections_also_get_headers():
    client = TestClient(main.app)
    unauthenticated = client.get("/api/auth/me")
    assert unauthenticated.status_code == 401
    _assert_private_api(unauthenticated)
    untrusted = client.get("/api/jobs", headers={"Host": "evil.example"})
    assert untrusted.status_code == 403 and untrusted.json() == {"detail": "untrusted host"}
    _assert_private_api(untrusted)


def test_pdf_sandbox_csp_and_cache_policy_are_not_overwritten(temporary_routes):
    def pdf():
        return workspace_career._pdf_response(b"%PDF-1.4\n", True, {"X-Forge-Artifact-State": "validated"})

    temporary_routes("/api/__browser_security_test/pdf", pdf)
    response = TestClient(main.app).get("/api/__browser_security_test/pdf")
    expected = workspace_render.inline_headers(True)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-security-policy"] == expected["Content-Security-Policy"]
    assert response.headers["content-disposition"] == expected["Content-Disposition"]
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "x-frame-options" not in response.headers
    assert response.headers.get_list("content-security-policy") == [expected["Content-Security-Policy"]]


def test_route_supplied_html_csp_is_preserved(temporary_routes):
    def page():
        return HTMLResponse("<p>x</p>", headers={"Content-Security-Policy": "sandbox; default-src 'none'",
                                                 "Cache-Control": "private, max-age=5"})

    temporary_routes("/api/__browser_security_test/html", page)
    response = TestClient(main.app).get("/api/__browser_security_test/html")
    assert response.headers.get_list("content-security-policy") == ["sandbox; default-src 'none'"]
    assert response.headers["cache-control"] == "private, max-age=5"
    assert "x-frame-options" not in response.headers


def test_mounted_prefix_applies_same_policies():
    parent = FastAPI()
    parent.mount("/forge", main.app)
    client = TestClient(parent)
    _assert_self_only_html(client.get("/forge/"))
    listed = client.get("/forge/api/jobs")
    assert listed.status_code == 200
    _assert_private_api(listed)
    missing = client.get("/forge/api/jobs/999")
    assert missing.status_code == 404
    _assert_private_api(missing)


def test_strict_readiness_failure_is_plain_text_with_nosniff(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "require_workspace_ui", True)
    monkeypatch.setattr(main, "_workspace_index", lambda: tmp_path / "missing" / "index.html")
    response = TestClient(main.app).get("/")
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in response.headers


def test_page_referrer_policy_keeps_same_origin_writes_working():
    # Referrer-Policy: no-referrer on the page would make browsers send Origin: null.
    client = TestClient(main.app)
    assert client.get("/").headers["referrer-policy"] == "same-origin"
    assert client.post("/api/profile", json={}, headers={"Origin": "null"}).status_code == 403
    assert client.post("/api/profile", json={}, headers={"Origin": "http://testserver"}).status_code == 200
