"""Candidate PDF rendering through the internal renderer service, with fail-closed validation.

The renderer receives only a structured plain-text document (never HTML or URLs). Its PDF is
accepted only after this module independently checks page count and size, embedded allowlisted
fonts, active content, metadata and exact text order, and the renderer reports no overflow,
hidden text or undersized fonts. Without a reachable renderer nothing is produced.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone

from . import workspace_store as store
from .config import settings
from .workspace_store import DomainError

TEMPLATE = {"id": "arun-original-a4", "version": "2.0.0"}
MAX_PAGES = 2
MIN_FONT_PX = 12.0  # 9pt at 96 CSS px per inch: the smallest size in Arun's original (contact line)
A4_POINTS = (595.28, 841.89)
# Times New Roman (local, from the operator's system fonts) or Liberation Serif (metric-compatible, SIL OFL, Docker).
ALLOWED_FONTS = ("TimesNewRomanPSMT", "TimesNewRomanPS-BoldMT", "TimesNewRomanPS-ItalicMT",
                 "TimesNewRomanPS-BoldItalicMT", "LiberationSerif", "LiberationSerif-Bold",
                 "LiberationSerif-Italic", "LiberationSerif-BoldItalic")
_BULLET = re.compile(r"^\s*(?:[-•])\s+")
RENDERER_HOSTS = {"renderer", "127.0.0.1", "localhost"}
REQUEST_TIMEOUT = 30
MAX_RESPONSE = 20 * 1024 * 1024
MAX_SECTIONS = 60
MAX_TEXT = 60_000

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SHA = re.compile(r"[0-9a-f]{64}")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ACTIVE = re.compile(rb"/(JavaScript|JS|OpenAction|AA|Launch|EmbeddedFiles?|RichMedia|XFA|AcroForm|URI|SubmitForm|GoToR)\b")


# --- document --------------------------------------------------------------------------

def _clean(text, field: str, limit: int, required: bool = False) -> str:
    if not isinstance(text, str):
        raise DomainError(400, f"{field} must be a string")
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    if _CONTROL.search(text) or len(text) > limit or (required and not text.strip()):
        raise DomainError(400, f"invalid {field}")
    return text


def normalise_document(document) -> dict:
    if not isinstance(document, dict):
        raise DomainError(400, "document must be an object")
    sections = document.get("sections")
    if not isinstance(sections, list) or not 1 <= len(sections) <= MAX_SECTIONS:
        raise DomainError(400, f"document needs 1 to {MAX_SECTIONS} sections")
    title = _clean(document.get("title"), "title", 200, required=True)
    seen, clean = set(), []
    for section in sections:
        if not isinstance(section, dict):
            raise DomainError(400, "section must be an object")
        sid = section.get("id")
        if not isinstance(sid, str) or not _ID.fullmatch(sid) or sid in seen:
            raise DomainError(400, "section ids must be unique [A-Za-z0-9_-]{1,64}")
        seen.add(sid)
        clean.append({"id": sid,
                      "heading": _clean(section.get("heading", ""), "heading", 200),
                      "selected_text": _clean(section.get("selected_text"), "selected_text", 10_000)})
    if len(title) + sum(len(s["heading"]) + len(s["selected_text"]) for s in clean) > MAX_TEXT:
        raise DomainError(413, "document text too long")
    return {"title": title, "sections": clean}


def canonical_sha256(document) -> str:
    doc = normalise_document(document)
    encoded = json.dumps({"template": TEMPLATE, "document": doc}, sort_keys=True,
                         ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _visible(line: str) -> str:
    """Printed text of one markup line (see renderer/template.py); derived independently of the template.

    Order matters and mirrors the template: bullets first (text kept as is), then program, role, a leading
    "# ", company ("> ", kept as is), skills row ("@ Category | items") and finally "Left || Right" entries.
    """
    s = line.strip()
    if _BULLET.match(s):
        s = _BULLET.sub("", s, count=1)
    elif s.startswith("#### "):
        left, _, right = s[5:].partition(" || ")
        s = f"{left.strip()} | {right.strip()}" if right else left
    elif s.startswith("### "):
        s = s[4:].replace(" || ", " ", 1)
    else:
        if s.startswith("# "):
            s = s[2:].strip()
        if s.startswith("> "):
            s = s[2:]
        elif s.startswith("@ "):
            category, _, items = s[2:].partition(" | ")
            s = category + " " + items
        elif " || " in s:
            s = s.replace(" || ", " ", 1)
    return s.replace("**", "")


def expected_text(document: dict) -> str:
    """Every printed character in order. The draft title is PDF metadata only and is not printed."""
    parts = []
    for index, section in enumerate(document["sections"]):
        lines = [line for line in section["selected_text"].split("\n") if line.strip()]
        if index == 0 and not section["heading"]:  # header: name, tagline, contact
            parts += [l.replace("**", "") for l in [lines[0].strip().removeprefix("# ")] + lines[1:]] if lines else []
            continue
        parts.append(section["heading"].upper())
        parts += [_visible(line) for line in lines]
    return "".join(parts)


def _squash(text: str) -> str:
    # Line breaking and glyph spacing are layout choices; parity compares every visible character in order.
    return "".join(unicodedata.normalize("NFC", text).split())


# --- renderer client -------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise urllib.error.URLError("redirect refused")


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _renderer_base() -> tuple[str | None, str]:
    raw = settings.renderer_url
    if not raw:
        return None, "not_configured"
    url = urllib.parse.urlsplit(raw)
    if (url.scheme != "http" or url.hostname not in RENDERER_HOSTS or url.username or url.password
            or url.query or url.fragment or url.path not in ("", "/")):
        return None, "misconfigured"
    return f"http://{url.netloc}", "configured"


def _request(path: str, payload: dict | None, timeout: float) -> dict:
    base, _ = _renderer_base()
    if base is None:
        raise DomainError(503, "renderer_unavailable")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method="GET" if data is None else "POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with _opener.open(req, timeout=timeout) as resp:
            body = resp.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as err:
        if err.code == 400:
            raise DomainError(400, "renderer rejected the document")
        raise DomainError(503, "renderer_unavailable")
    except (urllib.error.URLError, OSError, ValueError):
        raise DomainError(503, "renderer_unavailable")
    if len(body) > MAX_RESPONSE:
        raise DomainError(502, "renderer_invalid_response")
    try:
        result = json.loads(body)
    except ValueError:
        raise DomainError(502, "renderer_invalid_response")
    if not isinstance(result, dict):
        raise DomainError(502, "renderer_invalid_response")
    return result


def renderer_status(probe: bool = True) -> dict:
    _, state = _renderer_base()
    status = {"state": state, "template": TEMPLATE, "max_pages": MAX_PAGES,
              "allowed_fonts": list(ALLOWED_FONTS), "fake_pdf": False}
    if state != "configured":
        status["detail"] = "No real renderer is configured; candidate rendering is blocked."
        return status
    if not probe:
        return status
    try:
        health = _request("/health", None, timeout=3)
    except DomainError:
        return {**status, "state": "unreachable"}
    status["state"] = "reachable" if health.get("status") == "ok" else "unhealthy"
    status["renderer"] = {k: health.get(k) for k in ("chromium_version", "playwright_version", "template", "fonts")}
    return status


# --- PDF inspection (stdlib only) ------------------------------------------------------

_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj", re.S)
_REF = rb"(\d+)\s+\d+\s+R"


class _Unsupported(Exception):
    pass


def _objects(pdf: bytes) -> dict[int, tuple[bytes, bytes | None]]:
    objs = {}
    for match in _OBJ.finditer(pdf):
        body = match.group(3)
        stream = None
        split = re.search(rb"\bstream\r?\n", body)
        if split:
            head, rest = body[:split.start()], body[split.end():]
            end = rest.rfind(b"endstream")
            if end < 0:
                raise _Unsupported("stream")
            raw = rest[:end].rstrip(b"\r\n")
            length = re.search(rb"/Length\s+(\d+)(?!\s+\d+\s+R)", head)
            if length and int(length.group(1)) <= len(rest):
                raw = rest[:int(length.group(1))]
            if re.search(rb"/Filter\s*/FlateDecode", head):
                try:
                    raw = zlib.decompress(raw)
                except zlib.error:
                    raise _Unsupported("flate")
            elif b"/Filter" in head:
                raise _Unsupported("filter")
            body, stream = head, raw
        objs[int(match.group(1))] = (body, stream)
    return objs


def _deref(objs, value: bytes) -> bytes:
    ref = re.fullmatch(rb"\s*" + _REF + rb"\s*", value)
    return objs.get(int(ref.group(1)), (b"", None))[0] if ref else value


def _dict_value(body: bytes, key: bytes) -> bytes | None:
    """Return the raw value after /key: a reference, an inline <<dict>>, an [array] or a token."""
    m = re.search(rb"/" + key + rb"(?![A-Za-z0-9])\s*", body)
    if not m:
        return None
    rest = body[m.end():]
    ref = re.match(_REF, rest)
    if ref:
        return ref.group(0)
    for open_, close in ((b"<<", b">>"), (b"[", b"]")):
        if rest.startswith(open_):
            depth, i = 0, 0
            while i < len(rest):
                if rest.startswith(open_, i):
                    depth, i = depth + 1, i + len(open_)
                elif rest.startswith(close, i):
                    depth, i = depth - 1, i + len(close)
                    if depth == 0:
                        return rest[:i]
                else:
                    i += 1
            raise _Unsupported("dict")
    tok = re.match(rb"[^\s/<>\[\]()]+|/[^\s/<>\[\]()]+", rest)
    return tok.group(0) if tok else None


def _cmap(data: bytes) -> tuple[dict[bytes, str], int]:
    space = re.search(rb"begincodespacerange(.*?)endcodespacerange", data, re.S)
    widths = {len(lo) // 2 for lo in re.findall(rb"<([0-9A-Fa-f]+)>\s*<[0-9A-Fa-f]+>", space.group(1))} if space else set()
    if len(widths) != 1:
        raise _Unsupported("codespace")
    width = widths.pop()
    mapping: dict[bytes, str] = {}

    def utf16(h: bytes) -> str:
        return bytes.fromhex(h.decode()).decode("utf-16-be", "replace")

    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            mapping[bytes.fromhex(src.decode())] = utf16(dst)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])", block):
            low, high, n = int(lo, 16), int(hi, 16), len(lo) // 2
            if high - low > 65535:
                raise _Unsupported("cmap")
            if dst.startswith(b"["):
                targets = re.findall(rb"<([0-9A-Fa-f]*)>", dst)
                for i, t in enumerate(targets[:high - low + 1]):
                    mapping[(low + i).to_bytes(n, "big")] = utf16(t)
            else:
                start = bytes.fromhex(dst[1:-1].decode())
                base = int.from_bytes(start, "big")
                for i in range(high - low + 1):
                    mapping[(low + i).to_bytes(n, "big")] = (base + i).to_bytes(len(start), "big").decode("utf-16-be", "replace")
    return mapping, width


_TOKEN = re.compile(rb"\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)|<[0-9A-Fa-f\s]*>|\[|\]|/[^\s/<>\[\]()]+|[^\s/<>\[\]()]+", re.S)
_ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}


def _literal(tok: bytes) -> bytes:
    out, i, s = bytearray(), 0, tok[1:-1]
    while i < len(s):
        c = s[i:i + 1]
        if c == b"\\" and i + 1 < len(s):
            n = s[i + 1:i + 2]
            if n in _ESC:
                out += _ESC[n]; i += 2
            elif n.isdigit():
                octal = re.match(rb"[0-7]{1,3}", s[i + 1:]).group(0)
                out.append(int(octal, 8) & 0xFF); i += 1 + len(octal)
            elif n in b"\r\n":
                i += 2
            else:
                out += n; i += 2
        else:
            out += c; i += 1
    return bytes(out)


def _string_bytes(tok: bytes) -> bytes:
    if tok.startswith(b"<"):
        h = re.sub(rb"\s", b"", tok[1:-1])
        return bytes.fromhex((h + b"0" * (len(h) % 2)).decode())
    return _literal(tok)


def _fonts_for(objs, resources: bytes) -> dict[bytes, int]:
    font_dict = _dict_value(resources, b"Font")
    if font_dict is None:
        return {}
    font_dict = _deref(objs, font_dict)
    return {name: int(num) for name, num in re.findall(rb"/([^\s/<>\[\]()]+)\s+(\d+)\s+\d+\s+R", font_dict)}


def _xobjects_for(objs, resources: bytes) -> dict[bytes, int]:
    xo = _dict_value(resources, b"XObject")
    if xo is None:
        return {}
    xo = _deref(objs, xo)
    return {name: int(num) for name, num in re.findall(rb"/([^\s/<>\[\]()]+)\s+(\d+)\s+\d+\s+R", xo)}


def _text_from_content(objs, content: bytes, resources: bytes, cmaps: dict, depth: int = 0) -> str:
    if depth > 5:
        raise _Unsupported("xobject depth")
    fonts, xobjects = _fonts_for(objs, resources), _xobjects_for(objs, resources)
    out, operands, current = [], [], None
    for tok in _TOKEN.findall(content):
        if tok.startswith((b"(", b"<")) and not tok.startswith(b"<<") or tok in (b"[", b"]") or tok.startswith(b"/") \
                or re.fullmatch(rb"[-+]?\d*\.?\d+", tok):
            operands.append(tok)
            continue
        if tok == b"Tf":
            names = [o for o in operands if o.startswith(b"/")]
            current = fonts.get(names[-1][1:]) if names else None
            if current is None:
                raise _Unsupported("font resource")
        elif tok in (b"Tj", b"TJ", b"'", b'"'):
            if current not in cmaps:
                raise _Unsupported("font without ToUnicode")
            mapping, width = cmaps[current]
            for o in operands:
                if o.startswith((b"(", b"<")):
                    raw = _string_bytes(o)
                    for i in range(0, len(raw), width):
                        code = raw[i:i + width]
                        if code not in mapping:
                            raise _Unsupported("unmapped glyph")
                        out.append(mapping[code])
        elif tok == b"Do":
            names = [o for o in operands if o.startswith(b"/")]
            num = xobjects.get(names[-1][1:]) if names else None
            if num in objs:
                head, stream = objs[num]
                if re.search(rb"/Subtype\s*/Form", head) and stream is not None:
                    res = _dict_value(head, b"Resources")
                    out.append(_text_from_content(objs, stream, _deref(objs, res) if res else resources, cmaps, depth + 1))
        operands = []
    return "".join(out)


def _pdf_string(raw: bytes) -> str:
    data = _string_bytes(raw)
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", "replace")
    return data.decode("latin-1")


def inspect_pdf(pdf: bytes) -> dict:
    """Return pages, page sizes, fonts, metadata, active-content flag and extracted text, or issues."""
    issues: list[str] = []
    if not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-2048:]:
        return {"issues": ["pdf_malformed"]}
    try:
        objs = _objects(pdf)
    except _Unsupported:
        return {"issues": ["pdf_unsupported_structure"]}
    if any(re.search(rb"/Type\s*/(ObjStm|XRef)\b", head) for head, _ in objs.values()) or b"/Encrypt" in pdf:
        return {"issues": ["pdf_unsupported_structure"]}
    trailer = pdf[pdf.rfind(b"endobj") + 6:]
    if _ACTIVE.search(trailer) or any(_ACTIVE.search(head) for head, _ in objs.values()):
        issues.append("pdf_active_content")

    fonts, cmaps = [], {}
    for num, (head, _) in objs.items():
        if re.search(rb"/Type\s*/Font\b", head):
            if re.search(rb"/Subtype\s*/Type3", head):
                issues.append("font_type3_unsupported")
            tu = _dict_value(head, b"ToUnicode")
            ref = re.fullmatch(_REF, tu or b"")
            if ref and objs.get(int(ref.group(1)), (b"", None))[1] is not None:
                try:
                    cmaps[num] = _cmap(objs[int(ref.group(1))][1])
                except (_Unsupported, ValueError):
                    pass  # text from this font then fails closed as text_extraction_unsupported
        if re.search(rb"/Type\s*/FontDescriptor\b", head):
            name = re.search(rb"/FontName\s*/([^\s/<>\[\]()]+)", head)
            base = name.group(1).decode("latin-1").split("+")[-1] if name else ""
            embedded = bool(re.search(rb"/FontFile[23]?\s+\d+\s+\d+\s+R", head))
            fonts.append({"name": base, "embedded": embedded})
    if not fonts or not all(f["embedded"] for f in fonts):
        issues.append("font_not_embedded")
    if any(f["name"] not in ALLOWED_FONTS for f in fonts):
        issues.append("font_not_allowed")

    catalog = next((h for h, _ in objs.values() if re.search(rb"/Type\s*/Catalog\b", h)), None)
    pages: list[tuple[bytes, bytes]] = []

    def walk(num: int, inherited: bytes, depth: int = 0):
        if depth > 10 or num not in objs:
            raise _Unsupported("page tree")
        head = objs[num][0]
        res = _dict_value(head, b"Resources")
        resources = _deref(objs, res) if res else inherited
        if re.search(rb"/Type\s*/Pages\b", head):
            for kid in re.findall(_REF, _dict_value(head, b"Kids") or b""):
                walk(int(kid), resources, depth + 1)
        elif re.search(rb"/Type\s*/Page\b", head):
            pages.append((head, resources))

    text, sizes = "", []
    try:
        root = re.fullmatch(_REF, _dict_value(catalog or b"", b"Pages") or b"")
        if root is None:
            return {"issues": issues + ["pdf_malformed"]}
        walk(int(root.group(1)), b"")
        for head, resources in pages:
            box = re.search(rb"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]", head)
            sizes.append(tuple(float(v) for v in box.groups()) if box else None)
            contents = _dict_value(head, b"Contents") or b""
            for ref in re.findall(_REF, contents):
                stream = objs.get(int(ref), (b"", None))[1]
                if stream is None:
                    raise _Unsupported("content")
                text += _text_from_content(objs, stream, resources, cmaps)
    except _Unsupported:
        issues.append("text_extraction_unsupported")
        text = None

    info_ref = re.search(rb"/Info\s+" + _REF, pdf)
    metadata = {}
    if info_ref and int(info_ref.group(1)) in objs:
        info = objs[int(info_ref.group(1))][0]
        for key, val in re.findall(rb"/([A-Za-z]+)\s*(\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>)", info):
            metadata[key.decode()] = _pdf_string(val)
    if b"/Metadata" in pdf:
        issues.append("pdf_metadata_unexpected")
    return {"issues": issues, "pages": len(pages), "page_sizes": sizes, "fonts": fonts,
            "metadata": metadata, "text": text}


def validate_pdf(pdf: bytes, document: dict, report: dict) -> tuple[list[str], dict]:
    """Return (issue codes, inspection). Any doubt is an issue: nothing is validated by default."""
    issues: list[str] = []
    layout = report.get("layout") if isinstance(report, dict) else None
    if (not isinstance(layout, dict) or not isinstance(layout.get("overflow"), list)
            or not isinstance(layout.get("hidden"), list)
            or not isinstance(layout.get("min_font_px"), (int, float))
            or not isinstance(report.get("chromium_version"), str)):
        issues.append("renderer_report_incomplete")
    else:
        if layout["overflow"]:
            issues.append("layout_overflow")
        if layout["hidden"]:
            issues.append("hidden_text")
        if layout["min_font_px"] < MIN_FONT_PX:
            issues.append("font_below_minimum")
    if report.get("template") != TEMPLATE:
        issues.append("template_mismatch")

    info = inspect_pdf(pdf)
    issues += info["issues"]
    pages = info.get("pages", 0)
    if "pages" in info:
        if pages < 1:
            issues.append("pdf_malformed")
        elif pages > MAX_PAGES:
            issues.append("page_count_exceeded")
        for size in info["page_sizes"]:
            if size is None or abs((size[2] - size[0]) - A4_POINTS[0]) > 2 or abs((size[3] - size[1]) - A4_POINTS[1]) > 2:
                issues.append("page_size_mismatch")
                break
        extra = set(info["metadata"]) - {"Title", "Creator", "Producer", "CreationDate", "ModDate"}
        if extra or info["metadata"].get("Title", "Resume") != "Resume":
            issues.append("pdf_metadata_unexpected")
        if info.get("text") is not None and _squash(info["text"]) != _squash(expected_text(document)):
            issues.append("text_parity_failed")
    return sorted(set(issues)), info


# --- artifacts -------------------------------------------------------------------------

def _artifact_dir(owner: int):
    return settings.data_dir / "workspace_artifacts" / str(owner)


def _check_owner(owner) -> None:
    if not isinstance(owner, int) or isinstance(owner, bool) or owner < 1:
        raise DomainError(400, "invalid owner")


def _write_once(owner: int, digest: str, content: bytes, suffix: str = "pdf") -> None:
    folder = _artifact_dir(owner)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    path = folder / f"{digest}.{suffix}"
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise DomainError(409, "artifact_integrity_failed")
        return
    tmp = folder / f".{digest}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def read_artifact(owner: int, pdf_sha256: str) -> bytes:
    _check_owner(owner)
    if not isinstance(pdf_sha256, str) or not _SHA.fullmatch(pdf_sha256):
        raise DomainError(404, "artifact not found")
    path = _artifact_dir(owner) / f"{pdf_sha256}.pdf"
    if not path.is_file():
        raise DomainError(404, "artifact not found")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != pdf_sha256:
        raise DomainError(409, "artifact_integrity_failed")
    return data


def inline_headers(candidate: bool) -> dict[str, str]:
    """Response headers for serving artifact bytes. Inline display cannot stop a browser from saving."""
    name = "candidate-not-approved.pdf" if candidate else "resume.pdf"
    disposition = "inline" if candidate else "attachment"
    return {"Content-Disposition": f'{disposition}; filename="{name}"',
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'"}


def render_candidate(owner: int, resume_id: str, revision: int, document: dict) -> dict:
    _check_owner(owner)
    if not isinstance(resume_id, str) or not _ID.fullmatch(resume_id):
        raise DomainError(400, "invalid resume id")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise DomainError(400, "invalid revision")
    if store._active.get() is not None:
        raise DomainError(500, "render must run outside a store transaction")
    doc = normalise_document(document)
    report = _request("/render", {"document": doc}, timeout=REQUEST_TIMEOUT)
    try:
        pdf = base64.b64decode(report.get("pdf_base64", ""), validate=True)
    except (ValueError, TypeError):
        raise DomainError(502, "renderer_invalid_response")
    issues, info = validate_pdf(pdf, doc, report)
    if issues:
        raise DomainError(422, "render_validation_failed: " + ",".join(issues))
    digest = hashlib.sha256(pdf).hexdigest()
    _write_once(owner, digest, pdf)
    return {
        "state": "validated", "owner": owner, "resume_id": resume_id, "revision": revision,
        "content_sha256": canonical_sha256(doc), "pdf_sha256": digest, "bytes": len(pdf),
        "pages": info["pages"], "template": TEMPLATE,
        "renderer": {"chromium_version": report["chromium_version"],
                     "playwright_version": report.get("playwright_version")},
        "fonts": report.get("fonts") if isinstance(report.get("fonts"), list) else [],
        "validation": {"state": "passed", "text_parity": "exact_non_whitespace_order",
                       "max_pages": MAX_PAGES, "min_font_px": report["layout"]["min_font_px"],
                       "embedded_fonts": sorted({f["name"] for f in info["fonts"]}),
                       "overflow": [], "hidden": [], "font_licence": "Times New Roman from this system (embedding for documents) or Liberation Serif (SIL OFL); declared allowlist, not file-verified"},
        "rendered_at": datetime.now(timezone.utc).isoformat(),
    }
