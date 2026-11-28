"""Stage 9: finalize the tailored units into a Word .docx, in Arun's visual style.

A .docx is just a zip of XML, so this is written with the standard library only (no python-docx /
lxml) — which also means it builds the same on Windows and inside Docker. Style: Times New Roman body,
navy bold section headings, single line spacing, ~0.5in margins. format_report reads the file back
(unzip + text scan) and returns deterministic layout warnings.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from forge_resume.profile import Basics
from forge_resume.tailor import Unit

FONT = "Times New Roman"
NAVY = "1F3864"
SECTIONS = ["Summary", "Experience", "Projects", "Skills"]

_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/></Relationships>'
)
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _run(text: str, *, bold: bool = False, color: str | None = None, pt: int = 11) -> str:
    rpr = f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}"/>'
    if bold:
        rpr += "<w:b/>"
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    rpr += f'<w:sz w:val="{pt * 2}"/>'  # size is in half-points
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _para(runs: str, *, bullet: bool = False) -> str:
    ppr = "<w:spacing w:line=\"240\" w:lineRule=\"auto\"/>"  # single line spacing
    if bullet:
        ppr += '<w:ind w:left="360" w:hanging="180"/>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>"


def _heading(text: str) -> str:
    return _para(_run(text, bold=True, color=NAVY, pt=13))


def _bullets(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip().lstrip("-*•").strip()
        if line:
            out.append(_para(_run("• " + line), bullet=True))
    return out


def _unit(units: list[Unit], unit_id: str) -> Unit | None:
    return next((u for u in units if u.id == unit_id), None)


def _body(units: list[Unit], basics: Basics) -> str:
    parts: list[str] = []
    # Header: name, then contact/headline.
    parts.append(_para(_run(basics.name or "Resume", bold=True, pt=18)))
    contact = " | ".join(x for x in [basics.email, basics.headline] if x)
    if contact:
        parts.append(_para(_run(contact, pt=10)))

    summary = _unit(units, "summary")
    if summary and summary.text.strip():
        parts.append(_heading("Summary"))
        parts.append(_para(_run(summary.text.strip())))

    exp = [u for u in units if u.id.startswith("exp-")]
    if exp:
        parts.append(_heading("Experience"))
        for u in exp:
            parts.append(_para(_run(u.label, bold=True)))
            parts.extend(_bullets(u.text))

    proj = [u for u in units if u.id.startswith("proj-")]
    if proj:
        parts.append(_heading("Projects"))
        for u in proj:
            parts.append(_para(_run(u.label, bold=True)))
            parts.extend(_bullets(u.text))

    skills = _unit(units, "skills")
    if skills and skills.text.strip():
        parts.append(_heading("Skills"))
        parts.append(_para(_run(skills.text.strip())))

    sect = '<w:sectPr><w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720"/></w:sectPr>'
    return "".join(parts) + sect


def build_docx(units: list[Unit], basics: Basics, out_path: str | Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W}"><w:body>{_body(units, basics)}</w:body></w:document>'
    )
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("word/document.xml", document)
    return out_path


def format_report(path: str | Path) -> list[str]:
    """Deterministic layout check: read the docx back and warn about missing headings / wrong font."""
    warnings: list[str] = []
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    for heading in SECTIONS:
        if f">{heading}<" not in xml:
            warnings.append(f"missing heading: {heading}")
    if FONT not in xml:
        warnings.append(f"body font is not {FONT}")
    return warnings
