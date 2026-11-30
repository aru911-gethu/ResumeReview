"""Candidate rendering and fail-closed PDF validation (offline).

The PDFs here are small synthetic fixtures served by an in-process stand-in on 127.0.0.1. They
exercise the client and validator only; they say nothing about real Chromium output fidelity.
"""
import hashlib
import html as htmllib
import importlib.util
import json
import threading
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from forge_resume import workspace_render as wr
from forge_resume import workspace_store as store
from forge_resume.config import settings
from forge_resume.workspace_store import DomainError

ROOT = Path(__file__).resolve().parents[1]
DOC = {"title": "Arun Example", "sections": [
    {"id": "summary", "heading": "Summary", "selected_text": "Program Manager for search coverage."},
    {"id": "role-1", "heading": "Experience", "selected_text": "Led rollout\nBuilt the 2026 plan"}]}
GOOD_REPORT = {"layout": {"overflow": [], "hidden": [], "min_font_px": 14.0},
               "chromium_version": "131.0.0.0", "playwright_version": "1.49.1",
               "template": dict(wr.TEMPLATE), "fonts": [{"file": "regular", "sha256": "0" * 64}]}


def make_pdf(pages_text, font=b"AAAAAA+TimesNewRomanPSMT", embedded=True, catalog_extra=b"",
             mediabox=b"0 0 594.96 841.92", info=b"<< /Title (Resume) /Producer (Skia/PDF m131) >>"):
    chars = sorted({c for t in pages_text for c in t})
    codes = {c: i + 1 for i, c in enumerate(chars)}
    cmap = b"begincmap\n1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
    cmap += b"%d beginbfchar\n" % len(chars)
    cmap += b"".join(b"<%04X> <%s>\n" % (codes[c], c.encode("utf-16-be").hex().upper().encode()) for c in chars)
    cmap += b"endbfchar\nendcmap"
    objs = {}
    n = len(pages_text)
    kids = b" ".join(b"%d 0 R" % (9 + 2 * i) for i in range(n))
    objs[1] = b"<< /Type /Catalog /Pages 2 0 R " + catalog_extra + b">>"
    objs[2] = b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % n
    objs[3] = b"<< /Type /Font /Subtype /Type0 /BaseFont /" + font + b" /Encoding /Identity-H /DescendantFonts [4 0 R] /ToUnicode 5 0 R >>"
    objs[4] = b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /" + font + b" /FontDescriptor 6 0 R >>"
    comp = zlib.compress(cmap)
    objs[5] = b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(comp) + comp + b"\nendstream"
    objs[6] = b"<< /Type /FontDescriptor /FontName /" + font + (b" /FontFile2 7 0 R" if embedded else b"") + b" >>"
    objs[7] = b"<< /Length 4 >>\nstream\nfont\nendstream"
    objs[8] = info
    for i, text in enumerate(pages_text):
        hexes = "".join("%04X" % codes[c] for c in text)
        content = zlib.compress(b"BT /F1 10.5 Tf 1 0 0 1 50 800 Tm <" + hexes.encode() + b"> Tj ET")
        objs[9 + 2 * i] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [" + mediabox
                           + b"] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (10 + 2 * i))
        objs[10 + 2 * i] = b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(content) + content + b"\nendstream"
    out = b"%PDF-1.4\n"
    for k in sorted(objs):
        out += b"%d 0 obj\n" % k + objs[k] + b"\nendobj\n"
    return out + b"trailer\n<< /Root 1 0 R /Info 8 0 R >>\n%%EOF\n"


def text_of(doc):
    return wr.expected_text(wr.normalise_document(doc))


class _Stub:
    response = None
    status = 200
    headers = {}


def _serve():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _reply(self):
            body = json.dumps(_Stub.response).encode()
            self.send_response(_Stub.status)
            for k, v in _Stub.headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._reply()

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self._reply()

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def renderer(monkeypatch):
    server = _serve()
    monkeypatch.setattr(settings, "renderer_url", f"http://127.0.0.1:{server.server_port}")
    _Stub.status, _Stub.headers = 200, {}

    def respond(pdf, report=GOOD_REPORT):
        import base64
        _Stub.response = {**report, "pdf_base64": base64.b64encode(pdf).decode()}
    yield respond
    server.shutdown()


def _artifacts():
    root = settings.data_dir / "workspace_artifacts"
    return list(root.rglob("*.pdf")) if root.exists() else []


def test_default_renderer_unavailable_blocks_and_writes_nothing():
    assert settings.renderer_url == ""
    assert wr.renderer_status()["state"] == "not_configured"
    assert wr.renderer_status()["fake_pdf"] is False
    with pytest.raises(DomainError) as err:
        wr.render_candidate(1, "res1", 1, DOC)
    assert (err.value.status, err.value.detail) == (503, "renderer_unavailable")
    assert _artifacts() == []


@pytest.mark.parametrize("url", ["https://renderer:8080", "http://example.com", "http://u:p@renderer",
                                 "http://renderer/x", "http://renderer?a=1", "file:///etc/passwd"])
def test_renderer_url_allowlist(monkeypatch, url):
    monkeypatch.setattr(settings, "renderer_url", url)
    assert wr.renderer_status()["state"] == "misconfigured"
    with pytest.raises(DomainError) as err:
        wr.render_candidate(1, "res1", 1, DOC)
    assert err.value.status == 503


def test_validated_candidate_persists_exact_bytes(renderer):
    pdf = make_pdf([text_of(DOC)])
    renderer(pdf)
    manifest = wr.render_candidate(1, "res1", 3, DOC)
    assert manifest["state"] == "validated"
    assert manifest["pdf_sha256"] == hashlib.sha256(pdf).hexdigest()
    assert manifest["pages"] == 1 and manifest["revision"] == 3
    assert manifest["content_sha256"] == wr.canonical_sha256(DOC)
    assert wr.read_artifact(1, manifest["pdf_sha256"]) == pdf
    with pytest.raises(DomainError) as err:
        wr.read_artifact(2, manifest["pdf_sha256"])
    assert err.value.status == 404


def test_tampered_artifact_is_refused(renderer):
    renderer(make_pdf([text_of(DOC)]))
    manifest = wr.render_candidate(1, "res1", 1, DOC)
    (settings.data_dir / "workspace_artifacts" / "1" / f"{manifest['pdf_sha256']}.pdf").write_bytes(b"%PDF-x")
    with pytest.raises(DomainError) as err:
        wr.read_artifact(1, manifest["pdf_sha256"])
    assert err.value.status == 409


@pytest.mark.parametrize("pdf_kwargs, report, code", [
    ({"pages_text": ["Arun Example Summary something else"]}, GOOD_REPORT, "text_parity_failed"),
    ({"pages_text": None, "catalog_extra": b"/OpenAction 3 0 R "}, GOOD_REPORT, "pdf_active_content"),
    ({"pages_text": None, "embedded": False}, GOOD_REPORT, "font_not_embedded"),
    ({"pages_text": None, "font": b"BBBBBB+Arial"}, GOOD_REPORT, "font_not_allowed"),
    ({"pages_text": None, "mediabox": b"0 0 612 792"}, GOOD_REPORT, "page_size_mismatch"),
    ({"pages_text": None, "info": b"<< /Title (Arun private) >>"}, GOOD_REPORT, "pdf_metadata_unexpected"),
    ({"pages_text": None}, {**GOOD_REPORT, "layout": {"overflow": ["role-1"], "hidden": [], "min_font_px": 14}}, "layout_overflow"),
    ({"pages_text": None}, {**GOOD_REPORT, "layout": {"overflow": [], "hidden": ["x"], "min_font_px": 14}}, "hidden_text"),
    ({"pages_text": None}, {**GOOD_REPORT, "layout": {"overflow": [], "hidden": [], "min_font_px": 9}}, "font_below_minimum"),
    ({"pages_text": None}, {k: v for k, v in GOOD_REPORT.items() if k != "layout"}, "renderer_report_incomplete"),
    ({"pages_text": None}, {**GOOD_REPORT, "template": {"id": "other", "version": "9"}}, "template_mismatch"),
])
def test_validation_failures_store_nothing(renderer, pdf_kwargs, report, code):
    kwargs = dict(pdf_kwargs)
    kwargs["pages_text"] = kwargs["pages_text"] or [text_of(DOC)]
    renderer(make_pdf(**kwargs), report)
    with pytest.raises(DomainError) as err:
        wr.render_candidate(1, "res1", 1, DOC)
    assert err.value.status == 422 and code in err.value.detail
    assert _artifacts() == []


def test_page_cap_counts_actual_pages(renderer):
    full = text_of(DOC)
    renderer(make_pdf([full[:10], full[10:20], full[20:]]))
    with pytest.raises(DomainError) as err:
        wr.render_candidate(1, "res1", 1, DOC)
    assert "page_count_exceeded" in err.value.detail


def test_text_split_across_two_pages_is_accepted(renderer):
    full = text_of(DOC)
    renderer(make_pdf([full[:15], full[15:]]))
    assert wr.render_candidate(1, "res1", 1, DOC)["pages"] == 2


def test_active_words_in_resume_text_are_not_false_positives(renderer):
    doc = {"title": "Dev /JavaScript /URI /OpenAction", "sections": [
        {"id": "s", "heading": "Skills", "selected_text": "JavaScript and /Launch scripts"}]}
    renderer(make_pdf([text_of(doc)]))
    assert wr.render_candidate(1, "res1", 1, doc)["state"] == "validated"


def test_non_pdf_and_bad_base64_rejected(renderer):
    renderer(b"<html>not a pdf</html>")
    with pytest.raises(DomainError) as err:
        wr.render_candidate(1, "res1", 1, DOC)
    assert "pdf_malformed" in err.value.detail
    _Stub.response = {**GOOD_REPORT, "pdf_base64": "%%%"}
    with pytest.raises(DomainError) as err:
        wr.render_candidate(1, "res1", 1, DOC)
    assert err.value.status == 502


def test_redirect_is_not_followed(renderer):
    _Stub.status, _Stub.headers = 302, {"Location": "http://example.com/render"}
    _Stub.response = {}
    with pytest.raises(DomainError) as err:
        wr.render_candidate(1, "res1", 1, DOC)
    assert (err.value.status, err.value.detail) == (503, "renderer_unavailable")


def test_render_refused_inside_store_transaction(renderer):
    renderer(make_pdf([text_of(DOC)]))
    with store.transaction():
        with pytest.raises(DomainError) as err:
            wr.render_candidate(1, "res1", 1, DOC)
    assert err.value.status == 500


@pytest.mark.parametrize("doc", [None, {"title": "", "sections": [{"id": "a", "selected_text": "x"}]},
                                 {"title": "T", "sections": []},
                                 {"title": "T", "sections": [{"id": "../x", "selected_text": "x"}]},
                                 {"title": "T", "sections": [{"id": "a", "selected_text": "x\x00"}]},
                                 {"title": "T", "sections": [{"id": "a", "selected_text": "x"}, {"id": "a", "selected_text": "y"}]}])
def test_bad_documents_rejected(doc):
    with pytest.raises(DomainError) as err:
        wr.normalise_document(doc)
    assert err.value.status == 400


def test_canonical_hash_changes_with_text_only():
    assert wr.canonical_sha256(DOC) == wr.canonical_sha256(json.loads(json.dumps(DOC)))
    changed = json.loads(json.dumps(DOC))
    changed["sections"][0]["selected_text"] += "!"
    assert wr.canonical_sha256(changed) != wr.canonical_sha256(DOC)


def test_candidate_headers_inline_and_sandboxed():
    headers = wr.inline_headers(candidate=True)
    assert headers["Content-Disposition"].startswith("inline")
    assert "sandbox" in headers["Content-Security-Policy"]
    assert wr.inline_headers(candidate=False)["Content-Disposition"].startswith("attachment")


def _template():
    spec = importlib.util.spec_from_file_location("renderer_template", ROOT / "renderer" / "template.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_template_escapes_and_matches_contract():
    tpl = _template()
    assert {"id": tpl.TEMPLATE_ID, "version": tpl.TEMPLATE_VERSION} == wr.TEMPLATE
    hostile = {"title": "<script>alert(1)</script>", "sections": [
        {"id": "s", "heading": "<img src=http://x>", "selected_text": "<a href='http://e'>x</a>"}]}
    html = tpl.build_html(wr.normalise_document(hostile))
    assert "<script" not in html and "<img" not in html and "<a " not in html
    assert "Content-Security-Policy" in html and "script-src 'none'" in htmllib.unescape(html)
    assert tpl.MIN_FONT_PT * 96 / 72 >= wr.MIN_FONT_PX


def test_template_embeds_only_the_operator_fonts_without_weakening_script_policy():
    tpl = _template()
    fonts = {"regular": b"regular", "bold": b"bold", "italic": b"italic", "bolditalic": b"bi"}
    markup = htmllib.unescape(tpl.build_html(DOC, fonts))
    assert "default-src 'none'" in markup and "script-src 'none'" in markup
    assert "font-src data:" in markup and "font-src 'none'" not in markup
    assert markup.index("Content-Security-Policy") < markup.index("<style>")
    assert markup.count("url(data:font/ttf;base64,") == 4
    assert "cmVndWxhcg==" in markup and "Ym9sZA==" in markup
