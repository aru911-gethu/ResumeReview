"""UI wiring: app.js must call the built-but-hidden API routes. Offline, reads the static file as text."""

from pathlib import Path

APP_JS = Path(__file__).parents[1] / "src" / "forge_resume" / "web" / "app.js"
INDEX_HTML = Path(__file__).parents[1] / "src" / "forge_resume" / "web" / "index.html"


def test_app_js_references_endpoints():
    text = APP_JS.read_text(encoding="utf-8")
    for fragment in ("/finalize", "/echo", "/interview", "/upskill", "/companies"):
        assert fragment in text, fragment


def test_index_html_has_upskill_link():
    text = INDEX_HTML.read_text(encoding="utf-8")
    assert "#upskill" in text


def test_app_js_references_workgraph():
    text = APP_JS.read_text(encoding="utf-8")
    for fragment in ("/api/workgraph/questions", "/api/workgraph/answer", "wg-questions"):
        assert fragment in text, fragment


def test_index_html_has_workgraph_link():
    assert "#workgraph" in INDEX_HTML.read_text(encoding="utf-8")
