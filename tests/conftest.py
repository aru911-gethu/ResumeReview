"""Shared test setup: every test gets a temp data_dir so none reads the real data dir."""

import pytest

from forge_resume.config import settings


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)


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
