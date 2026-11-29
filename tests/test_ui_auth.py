"""UI auth screen wiring. Offline, reads the static files as text."""

from pathlib import Path

APP_JS = Path(__file__).parents[1] / "src" / "forge_resume" / "web" / "app.js"
INDEX_HTML = Path(__file__).parents[1] / "src" / "forge_resume" / "web" / "index.html"


def test_index_html_has_auth_ids():
    text = INDEX_HTML.read_text(encoding="utf-8")
    for fragment in (
        "auth-screen",
        "auth-username",
        "auth-password",
        "auth-submit",
        "auth-toggle",
        "logout-btn",
        'id="nav"',
        'id="app"',
    ):
        assert fragment in text, fragment


def test_app_js_calls_auth_endpoints():
    text = APP_JS.read_text(encoding="utf-8")
    for fragment in ("/api/auth/me", "/api/auth/login", "/api/auth/signup", "/api/auth/logout"):
        assert fragment in text, fragment


def test_index_html_has_settings_nav():
    text = INDEX_HTML.read_text(encoding="utf-8")
    for fragment in ("nav-settings", "#settings"):
        assert fragment in text, fragment


def test_app_js_has_settings_view():
    text = APP_JS.read_text(encoding="utf-8")
    for fragment in (
        "settings-view",
        "settings-backend",
        "settings-key",
        "settings-save",
        "/api/settings",
        "subscription",
        "admin",
    ):
        assert fragment in text, fragment
