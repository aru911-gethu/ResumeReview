"""Bound API write bodies before parsing or domain writes.

The 32 MiB ceiling accommodates accepted escaped text in both learning and resume
edits. Discovery run imports use a separate, smaller bound inside their route, after
authentication. Domain modules still enforce their own stricter parsed limits.
"""
from __future__ import annotations

import json

from starlette._utils import get_route_path
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Two 2 MiB fields may expand to six JSON bytes per source byte when a client
# escapes ordinary ASCII as \uXXXX. Keep this bound above that accepted worst case.
LEARNING_INTAKE_BODY_BYTES = 32 * 1024 * 1024
API_WRITE_BODY_BYTES = LEARNING_INTAKE_BODY_BYTES


def _learning_intake(scope: Scope) -> bool:
    if scope.get("method") != "POST":
        return False
    # Match the path seen by Starlette routing, including deployments under root_path.
    path = get_route_path(scope)
    if path == "/api/workspace/sessions":
        return True
    bits = path.split("/")
    return len(bits) == 6 and bits[:4] == ["", "api", "workspace", "sessions"] and bits[5] == "versions" and bool(bits[4])


def _bounded_api_write(scope: Scope) -> bool:
    if scope.get("method") not in {"POST", "PUT", "PATCH", "DELETE"}:
        return False
    path = get_route_path(scope)
    if not path.startswith("/api/"):
        return False
    bits = path.split("/")
    # Discovery checks its smaller 16 MiB body in the authenticated route, before JSON parsing.
    if (scope["method"] == "POST" and len(bits) == 7
            and bits[:5] == ["", "api", "workspace", "discovery", "sources"]
            and bool(bits[5]) and bits[6] == "runs"):
        return False
    return True


class LearningIntakeBodyLimit:
    """Pre-read at most limit+one bytes for API writes, before JSON parsing."""

    def __init__(self, app: ASGIApp, limit: int = LEARNING_INTAKE_BODY_BYTES):
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not _bounded_api_write(scope):
            await self.app(scope, receive, send)
            return

        async def reject(status: int, detail: str) -> None:
            body = json.dumps({"detail": detail}).encode("utf-8")
            await send({"type": "http.response.start", "status": status, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode("ascii"))]})
            await send({"type": "http.response.body", "body": body})

        too_large = ("learning intake request body too large" if _learning_intake(scope)
                     else "API request body too large")
        for key, value in scope.get("headers", []):
            if key.lower() == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = 0  # Let the HTTP parser handle malformed length.
                if declared > self.limit:
                    await reject(413, too_large)
                    return

        chunks: list[Message] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                # A disconnected or malformed stream must not silently fall through:
                # the outer HTTP middleware would turn that into a 500 traceback.
                await reject(400, "incomplete API request body")
                return
            total += len(message.get("body", b""))
            if total > self.limit:
                await reject(413, too_large)
                return
            chunks.append(message)
            if not message.get("more_body", False):
                break

        position = 0

        async def replay() -> Message:
            nonlocal position
            if position < len(chunks):
                result = chunks[position]
                position += 1
                return result
            return await receive()

        await self.app(scope, replay, send)
