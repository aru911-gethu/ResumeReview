"""Transport bounds are enforced before parsing or domain writes, including chunked bodies."""
import asyncio
import json

from fastapi.testclient import TestClient

from forge_resume.main import app
from forge_resume.workspace_body_limit import LearningIntakeBodyLimit, _bounded_api_write, _learning_intake


def _exercise(path, chunks, limit=5, headers=None):
    messages = [{"type": "http.request", "body": part, "more_body": index < len(chunks) - 1}
                for index, part in enumerate(chunks)]
    seen, sent = [], []

    async def inner(scope, receive, send):
        while True:
            msg = await receive()
            seen.append(msg)
            if not msg.get("more_body", False):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"accepted"})

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(msg):
        sent.append(msg)

    middleware = LearningIntakeBodyLimit(inner, limit=limit)
    scope = {"type": "http", "path": path, "method": "POST", "headers": headers or []}
    asyncio.run(middleware(scope, receive, send))
    return seen, sent, messages


def test_learning_intake_path_is_exact():
    for path in ("/api/workspace/sessions", "/api/workspace/sessions/123/versions"):
        assert _learning_intake({"method": "POST", "path": path})
    for path in ("/api/workspace/sessions/123", "/api/workspace/sessions/123/versions/extra",
                 "/api/workspace/sessions/versions", "/api/workspace/other"):
        assert not _learning_intake({"method": "POST", "path": path})
    assert not _learning_intake({"method": "GET", "path": "/api/workspace/sessions"})


def test_chunked_overage_fails_before_application_or_full_body_read():
    seen, sent, unread = _exercise("/api/workspace/sessions", [b"123", b"456", b"unread"])
    assert seen == []
    assert sent[0]["status"] == 413
    assert json.loads(sent[1]["body"])["detail"] == "learning intake request body too large"
    assert len(unread) == 1


def test_oversize_declared_length_rejected_without_reading():
    seen, sent, unread = _exercise("/api/workspace/sessions/a/versions", [b"123"],
                                  headers=[(b"content-length", b"6")])
    assert seen == [] and sent[0]["status"] == 413 and len(unread) == 1


def test_exact_limit_replays_chunks_without_rewriting_data():
    seen, sent, unread = _exercise("/api/workspace/sessions", [b"12", b"345"])
    assert [part["body"] for part in seen] == [b"12", b"345"]
    assert sent[0]["status"] == 200 and unread == []


def test_real_mounted_session_intake_still_parses_valid_json():
    response = TestClient(app).post("/api/workspace/sessions", json={"title": "Sample", "text": "First source line"})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["title"] == "Sample"


def test_root_path_matches_actual_route_and_rejects_oversize():
    scope = {"method": "POST", "path": "/prefix/api/workspace/sessions/a/versions", "root_path": "/prefix"}
    assert _learning_intake(scope)
    assert _learning_intake({**scope, "path": "/api/workspace/sessions/a/versions"})
    assert not _learning_intake({**scope, "path": "/prefix/api/workspace/sessions/a/notes"})

    async def exercise():
        responses = []
        async def inner(scope, receive, send):
            raise AssertionError("oversized body reached route")
        async def receive():
            return {"type": "http.request", "body": b"123456", "more_body": False}
        async def send(message):
            responses.append(message)
        await LearningIntakeBodyLimit(inner, limit=5)({**scope, "type": "http", "headers": []}, receive, send)
        return responses
    assert asyncio.run(exercise())[0]["status"] == 413


def test_disconnect_and_unexpected_message_have_response_in_mounted_app():
    async def exercise(terminal):
        responses = []
        messages = [{"type": "http.request", "body": b'{"ti', "more_body": True}, terminal]
        async def receive():
            return messages.pop(0) if messages else {"type": "http.disconnect"}
        async def send(message):
            responses.append(message)
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": "POST", "scheme": "http", "path": "/api/workspace/sessions",
                 "raw_path": b"/api/workspace/sessions", "root_path": "", "query_string": b"",
                 "headers": [(b"host", b"testserver"), (b"x-forge-request", b"same-origin"),
                             (b"content-type", b"application/json")],
                 "client": ("127.0.0.1", 1), "server": ("testserver", 80)}
        await app(scope, receive, send)
        return [message["status"] for message in responses if message["type"] == "http.response.start"]
    assert asyncio.run(exercise({"type": "http.disconnect"})) == [400]
    assert asyncio.run(exercise({"type": "unexpected.message"})) == [400]


def test_mounted_declared_oversize_returns_413_before_json_parse():
    for route in ("/api/workspace/sessions", "/api/workspace/sessions/example/versions"):
        response = TestClient(app).post(route, content=b"x" * (32 * 1024 * 1024 + 1),
                                        headers={"X-Forge-Request": "same-origin", "content-type": "application/json"})
        assert response.status_code == 413
        assert response.json()["detail"] == "learning intake request body too large"


def test_global_api_mutation_bound_and_discovery_authenticated_exception():
    for method, path in (("POST", "/api/workspace/sessions/a/notes"),
                         ("PATCH", "/api/workspace/resumes/a"),
                         ("POST", "/api/jobs/a/refine"),
                         ("POST", "/api/auth/login")):
        assert _bounded_api_write({"method": method, "path": path})
    assert not _bounded_api_write({"method": "GET", "path": "/api/workspace/sessions"})
    assert not _bounded_api_write({"method": "POST", "path": "/health"})
    discovery = "/api/workspace/discovery/sources/a/runs"
    assert not _bounded_api_write({"method": "POST", "path": discovery})
    assert not _bounded_api_write({"method": "POST", "path": "/prefix" + discovery, "root_path": "/prefix"})
    assert _bounded_api_write({"method": "POST", "path": discovery + "/extra"})


def test_mounted_other_api_write_overage_has_global_bound_before_domain_parse():
    # Bounded pre-parser reads apply even when the route itself has no domain byte cap.
    for path, method in (("/api/workspace/sessions/a/notes", "post"),
                         ("/api/workspace/resumes/a", "patch"),
                         ("/api/jobs/a/unit", "post")):
        response = getattr(TestClient(app), method)(path, content=b"x" * (32 * 1024 * 1024 + 1),
                                                    headers={"X-Forge-Request": "same-origin",
                                                             "content-type": "application/json"})
        assert response.status_code == 413, path
        assert response.json()["detail"] == "API request body too large"


def test_non_http_scope_passes_through_unchanged():
    async def exercise():
        seen = []
        async def inner(scope, receive, send):
            seen.append(scope)
        scope = {"type": "websocket", "path": "/api/workspace/sessions", "method": "POST"}
        await LearningIntakeBodyLimit(inner, limit=1)(scope, lambda: None, lambda _: None)
        return seen
    assert asyncio.run(exercise()) == [{"type": "websocket", "path": "/api/workspace/sessions", "method": "POST"}]
