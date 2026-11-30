"""Fixed resume template. Plain text in, escaped script-free HTML out.

Shared by the renderer service and the offline tests; the web side computes the
expected text from the same document independently so the PDF can be checked.
"""
from __future__ import annotations

import base64
import html

from collections.abc import Mapping

TEMPLATE_ID = "conservative-a4"
TEMPLATE_VERSION = "1.0.0"
FONT_FAMILY = "DejaVu Sans"
MIN_FONT_PT = 10

CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src 'none'; script-src 'none'"

# Sizes are fixed: nothing in the template shrinks text to fit a page.
_STYLE = f"""
@page {{ size: A4; margin: 16mm 16mm 16mm 16mm; }}
html, body {{ margin: 0; padding: 0; }}
body {{ font-family: '{FONT_FAMILY}'; font-size: 10.5pt; line-height: 1.35; color: #000;
        font-variant-ligatures: none; hyphens: manual; overflow-wrap: anywhere; }}
h1 {{ font-size: 16pt; margin: 0 0 6pt 0; font-weight: bold; }}
h2 {{ font-size: 12pt; margin: 10pt 0 3pt 0; font-weight: bold; color: #1f3864; }}
section {{ break-inside: auto; }}
p {{ margin: 0 0 3pt 0; white-space: pre-wrap; }}
"""


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def build_html(document: dict, fonts: Mapping[str, bytes] | None = None) -> str:
    policy = CSP
    style = _STYLE
    if fonts is not None:
        # Only operator-supplied, in-memory static fonts. Document text cannot create a URL.
        policy = CSP.replace("font-src 'none'", "font-src data:")
        for name, weight in (("DejaVuSans.ttf", 400), ("DejaVuSans-Bold.ttf", 700)):
            encoded = base64.b64encode(fonts[name]).decode("ascii")
            style += (f"@font-face {{font-family: '{FONT_FAMILY}'; font-weight: {weight}; "
                      f"src: url(data:font/ttf;base64,{encoded}) format('truetype');}}")
    parts = [
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        f"<meta http-equiv=\"Content-Security-Policy\" content=\"{_esc(policy)}\">",
        "<title>Resume</title>",
        f"<style>{style}</style></head><body>",
        f"<h1 data-block=\"title\">{_esc(document['title'])}</h1>",
    ]
    for section in document["sections"]:
        block = _esc(section["id"])
        parts.append(f"<section data-block=\"{block}\">")
        if section["heading"]:
            parts.append(f"<h2>{_esc(section['heading'])}</h2>")
        for line in section["selected_text"].split("\n"):
            if line.strip():
                parts.append(f"<p>{_esc(line)}</p>")
        parts.append("</section>")
    parts.append("</body></html>")
    return "".join(parts)
