"""Opt-in Chromium PDF smoke. The default suite never starts or installs a browser."""
import hashlib
import os
from urllib.parse import urlsplit

import pytest

from forge_resume import workspace_render as wr
from forge_resume.config import settings
from test_workspace_career import H, candidate, client, ready_resume, release


def test_real_candidate_preview_and_release_are_the_same_pdf(client, monkeypatch):
    url = os.environ.get("FORGE_TEST_NATIVE_RENDERER_URL")
    if not url:
        pytest.skip("set FORGE_TEST_NATIVE_RENDERER_URL to a running loopback renderer")
    assert urlsplit(url).hostname == "127.0.0.1"
    monkeypatch.setattr(settings, "renderer_url", url)
    health = wr.renderer_status()
    assert health["state"] == "reachable", health
    assert len(health["renderer"]["fonts"]) == 4      # Times regular, bold, italic, bold italic (owner, 2026-12-03)

    _, _, draft = ready_resume(client, "Led a fictional rollout for $& teams. Café résumé.")
    base = f"/api/workspace/resumes/{draft['id']}"
    assert client.get(f"{base}/download", headers=H()).status_code == 409
    created = candidate(client, draft)
    assert created.status_code == 201, created.text
    record = created.json()
    manifest = record["data"]["manifest"]
    preview_url = f"{base}/candidate/{record['id']}"
    preview = client.get(preview_url, headers=H())
    assert preview.status_code == 200 and preview.headers["content-type"] == "application/pdf"
    assert preview.headers["X-Forge-Artifact-Label"] == "Candidate, not approved"
    assert client.get(preview_url, headers=H(user=2)).status_code == 404
    copy_url = f"{preview_url}?download=true"
    copy = client.get(copy_url, headers=H())
    assert copy.status_code == 200 and copy.content == preview.content
    assert copy.headers["Content-Disposition"] == 'attachment; filename="candidate-not-approved.pdf"'
    assert copy.headers["Content-Security-Policy"].startswith("sandbox;")
    assert copy.headers["Cache-Control"] == "no-store"
    assert copy.headers["X-Forge-Artifact-Label"] == "Candidate, not approved"
    assert client.get(copy_url, headers=H(user=2)).status_code == 404
    assert hashlib.sha256(preview.content).hexdigest() == manifest["pdf_sha256"]
    assert manifest["validation"]["state"] == "passed"
    assert manifest["validation"]["text_parity"] == "exact_non_whitespace_order"
    assert manifest["pages"] == 1
    checks = {entry["name"]: entry for entry in client.get(base, headers=H()).json()["data"]["candidates"][0]["manifest"]["checks"]}
    assert checks["text_parity"]["passed"] is True
    assert checks["font_licence"]["passed"] is None
    assert checks["max_pages"]["passed"] is None
    assert client.get(f"{base}/download", headers=H()).status_code == 409

    # Approving uses the stored artifact and does not require a second render.
    monkeypatch.setattr(settings, "renderer_url", "")
    approved = release(client, draft, record["id"])
    assert approved.status_code == 201, approved.text
    downloaded = client.get(f"{base}/download", headers=H())
    assert downloaded.status_code == 200 and downloaded.content == preview.content
    assert downloaded.headers["X-Forge-Pdf-Sha256"] == manifest["pdf_sha256"]
