"""Shared test setup: every test gets a temp data_dir so none reads the real data dir."""

import pytest

from fastapi.testclient import TestClient
from forge_resume.config import settings

# HTTPX TestClient defaults to testserver and omits browser Origin. Give each
# offline client the explicit same-origin request header; production stays strict.
_original_testclient_init = TestClient.__init__

def _local_client(self, *args, **kwargs):
    _original_testclient_init(self, *args, **kwargs)
    self.headers["X-Forge-Request"] = "same-origin"

TestClient.__init__ = _local_client

@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    # HTTPX TestClient defaults to http://testserver; keep that test-only host
    # out of the production allowlist while exercising the real Host boundary.
    monkeypatch.setattr(settings, "allowed_origins", "http://testserver")


@pytest.fixture(autouse=True)
def _auth_override(request):
    """Route tests act as a logged-in admin (user id 1, which matches the storage defaults),
    so each one doesn't have to sign up first. test_auth.py opts out to exercise the real
    login / 401 path, and any test can opt out with @pytest.mark.no_auth_override."""
    if "test_auth" in request.node.nodeid or request.node.get_closest_marker("no_auth_override"):
        yield
        return
    from forge_resume import auth
    from forge_resume.main import app, current_user

    app.dependency_overrides[current_user] = lambda: auth.User(id=1, username="tester", role="admin")
    yield
    app.dependency_overrides.pop(current_user, None)


@pytest.fixture(autouse=True)
def _no_real_model(monkeypatch):
    """Tests never call a real model (build spec 10.2): constructing the SDK client fails loudly.
    Tests that exercise the gateway replace llm._client or llm.call_json themselves."""
    import anthropic

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to construct a real Anthropic client")

    monkeypatch.setattr(anthropic, "Anthropic", refuse)
