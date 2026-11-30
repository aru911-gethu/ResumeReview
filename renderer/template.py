"""Résumé template in Arun's original style. Plain text in, escaped script-free HTML out.

Values come from his original Word template (`proofcv/assets/resume_master/templates/original_style_template.docx`):
Times New Roman; 18pt bold black name; 10.5pt bold navy (#2C4B8B) tagline; 9pt contact line; 11.5pt bold navy
section headings over a 0.75pt navy rule; 9.5pt two-column skills table with #E8EEF8 shaded category cells;
10.5pt bold italic navy role lines with right-aligned dates; 9.5pt italic grey (#666666) company lines; 10pt bold
italic navy program lines; 10pt justified body; A4 with 0.45in top/bottom and 0.5in side margins.

Markup understood in section text (the same markup his master résumés use):
  first section with no heading = header: line 1 name (a leading "# " is dropped), line 2 tagline, rest contact
  "### Role || Dates"  role line            "#### Program || subtitle"  program line (shown as "Program | subtitle")
  "> Company, City"    company line         "@ Category | items"        skills table row
  "- item" / "• item"  bullet               "Left || Right"             right-aligned right part
  "**bold**"           bold span
Shared by the renderer service and the offline tests. `workspace_render.expected_text` independently derives
the visible text from the same markup so the PDF can be checked.
"""
from __future__ import annotations

import base64
import html
import re
from collections.abc import Mapping

TEMPLATE_ID = "arun-original-a4"
TEMPLATE_VERSION = "2.0.0"
FONT_FAMILY = "ResumeSerif"
MIN_FONT_PT = 9  # his original contact line is 9pt; nothing is shrunk below the original sizes
NAVY, GREY, SHADE = "#2C4B8B", "#666666", "#E8EEF8"
# role -> (CSS weight, CSS style)
FONT_FACES = {"regular": (400, "normal"), "bold": (700, "normal"), "italic": (400, "italic"),
              "bolditalic": (700, "italic")}

CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src 'none'; script-src 'none'"

_STYLE = f"""
@page {{ size: A4; margin: 0.45in 0.5in 0.45in 0.5in; }}
html, body {{ margin: 0; padding: 0; }}
body {{ font-family: '{FONT_FAMILY}', 'Times New Roman', 'Liberation Serif', serif; font-size: 10pt;
        line-height: 1.15; color: #000; font-variant-ligatures: none; hyphens: manual; overflow-wrap: anywhere; }}
p {{ margin: 0 0 1.5pt 0; }}
.name {{ font-size: 18pt; font-weight: 700; text-align: center; margin: 0; }}
.tagline {{ font-size: 10.5pt; font-weight: 700; color: {NAVY}; text-align: center; margin: 1pt 0; }}
.contact {{ font-size: 9pt; text-align: center; margin: 0 0 2pt 0; }}
h2 {{ font-size: 11.5pt; font-weight: 700; color: {NAVY}; margin: 8pt 0 3pt 0; padding-bottom: 1pt;
      border-bottom: 0.75pt solid {NAVY}; }}
.body {{ text-align: justify; }}
.entry {{ display: flex; justify-content: space-between; gap: 8pt; margin: 4pt 0 0 0; }}
.entry .left {{ flex: 1 1 auto; min-width: 0; }}
.entry .right {{ flex: 0 0 auto; text-align: right; white-space: nowrap; }}
.role {{ font-size: 10.5pt; font-weight: 700; font-style: italic; color: {NAVY}; }}
.program {{ font-size: 10pt; font-weight: 700; font-style: italic; color: {NAVY}; margin: 4pt 0 1pt 0; }}
.company {{ font-size: 9.5pt; font-style: italic; color: {GREY}; margin: 0 0 2pt 0; }}
ul {{ margin: 0 0 1.5pt 0; padding-left: 12pt; }}
li {{ text-align: justify; margin: 0 0 1.5pt 0; }}
table.skills {{ width: 100%; border-collapse: collapse; font-size: 9.5pt; }}
table.skills td {{ padding: 0.5pt 3pt; vertical-align: top; }}
table.skills td.cat {{ background: {SHADE}; width: 28%; }}
table.skills td.items {{ text-align: justify; }}
section {{ break-inside: auto; }}
"""

_BULLET = re.compile(r"^\s*(?:[-•])\s+")


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _inline(text: str) -> str:
    """Escape, then turn **bold** spans into <strong>. Unpaired markers are dropped."""
    parts = text.split("**")
    out = []
    for i, part in enumerate(parts):
        piece = _esc(part)
        out.append(f"<strong>{piece}</strong>" if i % 2 == 1 and i < len(parts) - 1 else piece)
    return "".join(out)


def _entry(left: str, right: str, cls: str) -> str:
    return (f"<div class=\"entry\"><span class=\"left {cls}\">{_inline(left)}</span>"
            f"<span class=\"right {cls}\">{_inline(right)}</span></div>")


def _line(line: str) -> str:
    """One non-header line of section text -> HTML (the bullet list wrapper is added by the caller)."""
    stripped = line.strip()
    if stripped.startswith("#### "):
        left, _, right = stripped[5:].partition(" || ")
        text = f"{left.strip()} | {right.strip()}" if right else left.strip()
        return f"<p class=\"program\">{_inline(text)}</p>"
    if stripped.startswith("### "):
        stripped = stripped[4:].strip()
        left, sep, right = stripped.partition(" || ")
        return _entry(left, right, "role") if sep else f"<p class=\"role\">{_inline(stripped)}</p>"
    if stripped.startswith("# "):
        stripped = stripped[2:].strip()
    if stripped.startswith("> "):
        return f"<p class=\"company\">{_inline(stripped[2:].strip())}</p>"
    if stripped.startswith("@ "):  # a skills row mixed with other lines: category in bold, then the items
        cat, _, items = stripped[2:].partition(" | ")
        return f"<p class=\"body\"><strong>{_inline(cat.strip())}</strong> {_inline(items.strip())}</p>"
    if " || " in stripped:
        left, _, right = stripped.partition(" || ")
        # A bare entry (role carried over without "### ") keeps the role style; bold-span lines stay body text.
        return _entry(left.strip(), right.strip(), "body" if "**" in left else "role")
    return f"<p class=\"body\">{_inline(stripped)}</p>"


def _section_html(section: dict, header: bool) -> list[str]:
    lines = [l for l in section["selected_text"].split("\n") if l.strip()]
    out: list[str] = []
    if header:
        for i, line in enumerate(lines):
            text = line.strip()[2:].strip() if i == 0 and line.strip().startswith("# ") else line.strip()
            cls = "name" if i == 0 else "tagline" if i == 1 else "contact"
            out.append(f"<p class=\"{cls}\">{_inline(text)}</p>")
        return out
    if section["heading"]:
        out.append(f"<h2>{_esc(section['heading'].upper())}</h2>")
    rows = [l for l in lines if l.strip().startswith("@ ")]
    if rows and len(rows) == len(lines):
        out.append("<table class=\"skills\">")
        for row in rows:
            cat, _, items = row.strip()[2:].partition(" | ")
            out.append(f"<tr><td class=\"cat\">{_inline(cat.strip())}</td><td class=\"items\">{_inline(items.strip())}</td></tr>")
        out.append("</table>")
        return out
    bullets: list[str] = []
    for line in lines:
        if _BULLET.match(line):
            bullets.append(f"<li>{_inline(_BULLET.sub('', line, count=1).strip())}</li>")
            continue
        if bullets:
            out.append("<ul>" + "".join(bullets) + "</ul>")
            bullets = []
        out.append(_line(line))
    if bullets:
        out.append("<ul>" + "".join(bullets) + "</ul>")
    return out


def is_header(document: dict, index: int) -> bool:
    return index == 0 and not document["sections"][0]["heading"]


def build_html(document: dict, fonts: Mapping[str, bytes] | None = None) -> str:
    policy = CSP
    style = _STYLE
    if fonts is not None:
        # Only operator-supplied, in-memory static fonts. Document text cannot create a URL.
        policy = CSP.replace("font-src 'none'", "font-src data:")
        for role, (weight, slant) in FONT_FACES.items():
            if role not in fonts:
                continue
            encoded = base64.b64encode(fonts[role]).decode("ascii")
            style += (f"@font-face {{font-family: '{FONT_FAMILY}'; font-weight: {weight}; font-style: {slant}; "
                      f"src: url(data:font/ttf;base64,{encoded}) format('truetype');}}")
    parts = [
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        f"<meta http-equiv=\"Content-Security-Policy\" content=\"{_esc(policy)}\">",
        # Fixed metadata title: the draft name (company, role) never goes into the PDF's properties.
        "<title>Resume</title>",
        f"<style>{style}</style></head><body>",
    ]
    for index, section in enumerate(document["sections"]):
        parts.append(f"<section data-block=\"{_esc(section['id'])}\">")
        parts += _section_html(section, is_header(document, index))
        parts.append("</section>")
    parts.append("</body></html>")
    return "".join(parts)
