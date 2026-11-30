"""Strict workspace deployment must never silently present the legacy browser UI."""
import pytest
from fastapi.testclient import TestClient

from forge_resume.config import settings
from forge_resume import main


@pytest.mark.no_auth_override
def test_strict_workspace_ui_missing_fails_readiness_and_legacy_shell(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "require_workspace_ui", True)
    monkeypatch.setattr(main, "_workspace_index", lambda: tmp_path / "missing" / "index.html")
    client = TestClient(main.app)
    assert client.get("/health").status_code == 503
    shell = client.get("/")
    assert shell.status_code == 503
    assert "id=\"app\"" not in shell.text
    assert client.get("/app.js").status_code == 503
    assert client.get("/api/auth/me").status_code == 401
    with pytest.raises(RuntimeError, match="workspace_ui_missing"):
        with TestClient(main.app):
            pass


def test_strict_workspace_ui_rejects_bundle_created_after_legacy_mount(monkeypatch, tmp_path):
    if main._web_root.name != "web":
        pytest.skip("legacy fallback not mounted on this test snapshot")
    index = tmp_path / "web_dist" / "index.html"
    index.parent.mkdir()
    index.write_text("<div id=\"root\"></div>", encoding="utf-8")
    monkeypatch.setattr(main, "_workspace_index", lambda: index)
    monkeypatch.setattr(settings, "require_workspace_ui", True)
    client = TestClient(main.app)
    assert client.get("/health").status_code == 503
    assert client.get("/").status_code == 503


def test_strict_workspace_ui_present_keeps_readiness(monkeypatch):
    if main._web_root.name != "web_dist":
        pytest.skip("React bundle unavailable locally; production image build must create it")
    index = main._web_root / "index.html"
    if not index.is_file():
        pytest.skip("React bundle unavailable locally; production image build must create it")
    monkeypatch.setattr(settings, "require_workspace_ui", True)
    with TestClient(main.app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert "id=\"root\"" in client.get("/").text
