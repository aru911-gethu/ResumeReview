"""Internal PDF renderer: structured plain-text resume in, PDF bytes plus layout report out.

Runs on loopback in local mode, or on the isolated internal network in container mode.
It accepts no HTML, URLs or assets:
the document is validated, escaped into the fixed template and printed by Chromium
with every network request aborted. A fresh browser context is used for each job.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from importlib.metadata import version

from playwright.sync_api import sync_playwright

import template

PLAYWRIGHT_VERSION = version("playwright")
MAX_BODY = 1024 * 1024
MAX_SECTIONS = 60
MAX_TEXT = 60_000
TIMEOUT_MS = 20_000
MAX_FONT_BYTES = 2 * 1024 * 1024
# A4 content width at 96 CSS px/inch, after the template's 0.5in side margins.
PRINT_WIDTH_PX = round((210 - 2 * 12.7) * 96 / 25.4)
# Font sets, first complete one wins: Times New Roman (Windows/macOS system files) or Liberation Serif
# (metric-compatible, SIL OFL; installed in the Playwright Docker image).
FONT_SETS = {
    "times": {"regular": "times.ttf", "bold": "timesbd.ttf", "italic": "timesi.ttf", "bolditalic": "timesbi.ttf"},
    "liberation": {"regular": "LiberationSerif-Regular.ttf", "bold": "LiberationSerif-Bold.ttf",
                   "italic": "LiberationSerif-Italic.ttf", "bolditalic": "LiberationSerif-BoldItalic.ttf"},
}
FONT_FILES = [Path("/usr/share/fonts/truetype/liberation") / name for name in FONT_SETS["liberation"].values()]
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

# Runs in Playwright's evaluation world against the already-laid-out print media page.
_MEASURE = """() => {
  const overflow = [], hidden = [];
  let minPx = Infinity;
  const width = document.documentElement.clientWidth;
  for (const el of document.body.querySelectorAll('h1, h2, p, li, td, .entry span')) {
    const text = (el.textContent || '').trim();
    if (!text) continue;
    const st = getComputedStyle(el), r = el.getBoundingClientRect();
    const block = (el.closest('[data-block]') || el).getAttribute('data-block') || el.tagName;
    if (st.display === 'none' || st.visibility !== 'visible' || parseFloat(st.opacity) < 1 ||
        r.width === 0 || r.height === 0 || st.color === 'rgba(0, 0, 0, 0)') hidden.push(block);
    if (el.scrollWidth > el.clientWidth + 1 || r.right > width + 1 || r.left < -1) overflow.push(block);
    minPx = Math.min(minPx, parseFloat(st.fontSize));
  }
  return {overflow: [...new Set(overflow)], hidden: [...new Set(hidden)],
          min_font_px: Number.isFinite(minPx) ? minPx : 0};
}"""


def _font_hashes(fonts: dict[str, bytes]) -> list[dict]:
    return [{"file": role, "sha256": hashlib.sha256(data).hexdigest()} for role, data in fonts.items()]


def load_fonts(folder: Path) -> dict[str, bytes]:
    """Return {role: bytes} for the first complete font set in `folder` (see FONT_SETS)."""
    for files in FONT_SETS.values():
        if not all((folder / name).is_file() for name in files.values()):
            continue
        fonts = {}
        for role, name in files.items():
            with (folder / name).open("rb") as file:
                data = file.read(MAX_FONT_BYTES + 1)
            if not 12 <= len(data) <= MAX_FONT_BYTES or data[:4] != b"\x00\x01\x00\x00":
                raise ValueError(f"invalid TrueType font: {name}")
            fonts[role] = data
        return fonts
    raise ValueError("no complete font set (Times New Roman or Liberation Serif) in the font folder")


def validate_document(doc) -> dict:
    if not isinstance(doc, dict) or set(doc) != {"title", "sections"}:
        raise ValueError("document must have exactly title and sections")
    title, sections = doc["title"], doc["sections"]
    if not isinstance(title, str) or not title.strip() or not isinstance(sections, list):
        raise ValueError("invalid title or sections")
    if not 1 <= len(sections) <= MAX_SECTIONS:
        raise ValueError("section count out of range")
    total = len(title)
    clean = []
    for s in sections:
        if not isinstance(s, dict) or set(s) != {"id", "heading", "selected_text"}:
            raise ValueError("section must have exactly id, heading and selected_text")
        if not isinstance(s["id"], str) or not _ID.fullmatch(s["id"]):
            raise ValueError("invalid section id")
        for key in ("heading", "selected_text"):
            if not isinstance(s[key], str) or _CONTROL.search(s[key]):
                raise ValueError("invalid section text")
            total += len(s[key])
        clean.append(dict(s))
    if _CONTROL.search(title) or total > MAX_TEXT:
        raise ValueError("document text invalid or too long")
    return {"title": title, "sections": clean}


class Renderer:
    def __init__(self, fonts: dict[str, bytes] | None = None, chromium_exe: Path | None = None):
        self._fonts = fonts
        self._font_report = _font_hashes(fonts) if fonts is not None else [
            {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in FONT_FILES if path.is_file()]
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(
                executable_path=chromium_exe, chromium_sandbox=fonts is not None,
                args=["--disable-dev-shm-usage", "--disable-gpu"], timeout=TIMEOUT_MS)
        except BaseException:
            self._pw.stop()
            raise
        if fonts is not None:
            # A browser process can launch even though it cannot create a sandboxed page.
            # Do not advertise readiness until a synthetic document has actually rendered.
            try:
                self.render({"title": "Resume", "sections": [
                    {"id": "probe", "heading": "Experience", "selected_text": "Renderer self-check."}]})
            except BaseException:
                self.close()
                raise

    def close(self) -> None:
        try:
            self._browser.close()
        finally:
            self._pw.stop()

    def health(self) -> dict:
        return {"status": "ok" if self._browser.is_connected() else "unavailable",
                "chromium_version": self._browser.version,
                "playwright_version": PLAYWRIGHT_VERSION,
                "template": {"id": template.TEMPLATE_ID, "version": template.TEMPLATE_VERSION},
                "fonts": self._font_report}

    def _page(self, javascript: bool):
        context = self._browser.new_context(java_script_enabled=javascript, offline=True,
                                            accept_downloads=False, service_workers="block",
                                            viewport={"width": PRINT_WIDTH_PX, "height": 1000})
        try:
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_default_timeout(TIMEOUT_MS)
            return context, page
        except BaseException:
            context.close()
            raise

    def render(self, doc: dict) -> dict:
        html = template.build_html(doc, self._fonts)
        context, page = self._page(javascript=False)
        try:
            page.set_content(html, wait_until="load")
            pdf = page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
        finally:
            context.close()
        # Document scripts stay disabled; only the measuring expression runs here.
        context, page = self._page(javascript=True)
        try:
            page.emulate_media(media="print")
            page.set_content(html, wait_until="load")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            layout = page.evaluate(_MEASURE)
        finally:
            context.close()
        return {"pdf_base64": base64.b64encode(pdf).decode("ascii"), "layout": layout,
                "chromium_version": self._browser.version, "playwright_version": PLAYWRIGHT_VERSION,
                "template": {"id": template.TEMPLATE_ID, "version": template.TEMPLATE_VERSION},
                "fonts": self._font_report}


class Handler(BaseHTTPRequestHandler):
    renderer: Renderer
    timeout = 5  # a local client cannot hold the single renderer open with an idle body
    local_port: int | None = None

    def _local_request(self) -> bool:
        if self.local_port is None:
            return True
        # The loopback service is used by the backend, not by web pages.
        if (self.headers.get("Host") != f"127.0.0.1:{self.local_port}" or
                self.headers.get("Origin") is not None or self.headers.get("Sec-Fetch-Site") is not None):
            self._send(403, {"error": "local_renderer_only"})
            return False
        return True

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # never log request content
        pass

    def do_GET(self):
        if not self._local_request():
            return
        if self.path != "/health":
            return self._send(404, {"error": "not_found"})
        self._send(200, self.renderer.health())

    def do_POST(self):
        if not self._local_request():
            return
        if self.path != "/render":
            return self._send(404, {"error": "not_found"})
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self._send(415, {"error": "json_required"})
        lengths = self.headers.get_all("Content-Length", [])
        if (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0])
                or self.headers.get("Transfer-Encoding") is not None):
            return self._send(400, {"error": "invalid_content_length"})
        length = int(lengths[0])
        if not 0 < length <= MAX_BODY:
            return self._send(413, {"error": "body_size"})
        try:
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict) or set(body) != {"document"}:
                raise ValueError("body must contain only document")
            doc = validate_document(body["document"])
        except ValueError:
            return self._send(400, {"error": "invalid_document"})
        try:
            self._send(200, self.renderer.render(doc))
        except Exception as exc:
            self._send(500, {"error": "render_failed", "type": type(exc).__name__})


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Forge resume PDFs with installed Chromium.")
    parser.add_argument("--local", action="store_true", help="bind exclusively to IPv4 loopback")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--chromium-exe", type=Path, help="optional installed Chromium or Chrome executable for local mode")
    parser.add_argument("--font-dir", type=Path, help="directory containing Times New Roman (times*.ttf) or Liberation Serif TTFs")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or args.local != (args.font_dir is not None):
        parser.error("use --local together with --font-dir and choose a port between 1 and 65535")
    if args.chromium_exe is not None and (not args.local or not args.chromium_exe.is_file()):
        parser.error("--chromium-exe needs an existing file in local mode")
    try:
        fonts = load_fonts(args.font_dir) if args.local else None
    except (OSError, ValueError) as error:
        parser.error(str(error))
    host = "127.0.0.1" if args.local else "0.0.0.0"
    with HTTPServer((host, args.port), Handler) as http:
        Handler.local_port = http.server_port if args.local else None
        Handler.renderer = Renderer(fonts, args.chromium_exe)
        try:
            print(f"PDF renderer ready on http://{host}:{http.server_port}", flush=True)
            http.serve_forever()
        finally:
            Handler.renderer.close()


if __name__ == "__main__":
    main()
