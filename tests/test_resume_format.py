"""UC-06: the PDF template follows Arun's original format, and the validator's expected text matches what the
template prints. Values come from his original Word template (see renderer/template.py docstring)."""

import html as htmllib
import importlib.util
import re
from pathlib import Path

from forge_resume import workspace_render as wr

ROOT = Path(__file__).resolve().parents[1]

DOC = {"title": "Ford — AI Product manager", "sections": [
    {"id": "m-1", "heading": "", "selected_text": "# JANE DOE\nProgram Manager, AI/ML | GenAI\nChennai • jane@example.com"},
    {"id": "m-2", "heading": "Professional Summary", "selected_text": "Scaled coverage to **64M+** matches a year."},
    {"id": "m-3", "heading": "Skills", "selected_text": "@ Program Management | Roadmaps, Delivery\n@ Technical | Python, SQL"},
    {"id": "m-4", "heading": "Professional Experience", "selected_text": "\n".join([
        "Program Manager (Engineering), Competitive Pricing || Feb 2022 – Present",
        "> Amazon, Chennai",
        "Lead technical programs behind competitive pricing.",
        "#### Search-Sequence Optimization || Solo POC » Up to 53% Fewer Searches",
        "- Cut searches per match by **up to 53%** || and more.",
        "• Built the golden dataset."])},
    {"id": "m-5", "heading": "", "selected_text": "### Analyst (OldCo) || 2018 – 2022\n> OldCo, Pune\n- Ran weekly reviews."},
    {"id": "m-6", "heading": "Education", "selected_text": "**Indian School of Business** — PGP || 2018 – 2019\nExample School** — MBA"},
]}


def _template():
    spec = importlib.util.spec_from_file_location("renderer_template", ROOT / "renderer" / "template.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _printed(markup: str) -> str:
    body = markup.split("<body>", 1)[1]
    return "".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", body)).split())


def test_template_uses_the_original_format_values():
    tpl = _template()
    markup = tpl.build_html(wr.normalise_document(DOC))
    style = markup.split("<style>", 1)[1].split("</style>", 1)[0]
    assert "'Times New Roman'" in style and "size: A4" in style and "0.45in 0.5in 0.45in 0.5in" in style
    for value in ("#2C4B8B", "#666666", "#E8EEF8", "18pt", "10.5pt", "11.5pt", "9.5pt", "9pt", "justify"):
        assert value in style, value
    assert "border-bottom: 0.75pt solid #2C4B8B" in style
    assert tpl.MIN_FONT_PT == 9 and wr.MIN_FONT_PX == 12.0
    assert wr.TEMPLATE == {"id": "arun-original-a4", "version": "2.0.0"}


def test_markup_maps_to_the_original_elements():
    markup = _template().build_html(wr.normalise_document(DOC))
    assert '<p class="name">JANE DOE</p>' in markup
    assert '<p class="tagline">Program Manager, AI/ML | GenAI</p>' in markup
    assert '<p class="contact">Chennai • jane@example.com</p>' in markup
    assert "<h2>PROFESSIONAL SUMMARY</h2>" in markup and "<h2>SKILLS</h2>" in markup
    assert '<table class="skills"><tr><td class="cat">Program Management</td><td class="items">Roadmaps, Delivery</td></tr>' in markup
    assert '<span class="left role">Program Manager (Engineering), Competitive Pricing</span><span class="right role">Feb 2022 – Present</span>' in markup
    assert '<span class="left role">Analyst (OldCo)</span>' in markup
    assert '<p class="company">Amazon, Chennai</p>' in markup
    assert '<p class="program">Search-Sequence Optimization | Solo POC » Up to 53% Fewer Searches</p>' in markup
    assert "<li>Cut searches per match by <strong>up to 53%</strong> || and more.</li>" in markup
    assert "<li>Built the golden dataset.</li>" in markup
    assert '<span class="left body"><strong>Indian School of Business</strong> — PGP</span><span class="right body">2018 – 2019</span>' in markup
    body = markup.split("<body>", 1)[1]
    assert "**" not in body and "@ " not in body and "###" not in body and "&gt; " not in body
    assert "Ford" not in markup and "<title>Resume</title>" in markup  # draft title is never printed or leaked


def test_validator_expected_text_equals_printed_text():
    doc = wr.normalise_document(DOC)
    assert "".join(wr.expected_text(doc).split()) == _printed(_template().build_html(doc))


def test_expected_text_handles_plain_documents_too():
    plain = {"title": "Resume", "sections": [
        {"id": "a", "heading": "Experience", "selected_text": "Led rollout\nBuilt the 2026 plan"}]}
    doc = wr.normalise_document(plain)
    assert "".join(wr.expected_text(doc).split()) == _printed(_template().build_html(doc))
    assert wr.expected_text(doc).startswith("EXPERIENCE")
