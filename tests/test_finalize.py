"""Stage 9: the .docx is built with the stdlib (no python-docx), so we verify by unzipping it."""

import zipfile

from forge_resume.finalize import build_docx, format_report
from forge_resume.profile import Basics
from forge_resume.tailor import Unit


def _units():
    return [
        Unit(id="summary", label="Summary", text="Product leader who ships AI evals."),
        Unit(id="exp-0", label="Amazon, Program Manager", text="- Led the annual plan across 4 teams"),
        Unit(id="proj-0", label="forge_resume", text="- Built a resume tailor with a fact-guard"),
        Unit(id="skills", label="Skills", text="Python, Evals, Roadmapping"),
    ]


def _doc_xml(path):
    with zipfile.ZipFile(path) as z:
        return z.read("word/document.xml").decode("utf-8")


def test_build_docx_writes_a_real_file(tmp_path):
    out = build_docx(_units(), Basics(name="Arun", email="aru91190@gmail.com"), tmp_path / "r.docx")
    assert out.exists() and out.stat().st_size > 0
    assert zipfile.is_zipfile(out)


def test_docx_contains_the_content_and_font(tmp_path):
    out = build_docx(_units(), Basics(name="Arun", email="aru91190@gmail.com"), tmp_path / "r.docx")
    xml = _doc_xml(out)
    assert "Product leader who ships AI evals." in xml  # the summary
    assert "Amazon, Program Manager" in xml  # a role label
    assert "Times New Roman" in xml  # the style


def test_format_report_clean_for_full_resume(tmp_path):
    out = build_docx(_units(), Basics(name="Arun"), tmp_path / "r.docx")
    assert format_report(out) == []


def test_format_report_warns_on_missing_section(tmp_path):
    units = [u for u in _units() if u.id != "skills"]  # drop the Skills section
    out = build_docx(units, Basics(name="Arun"), tmp_path / "r.docx")
    assert "missing heading: Skills" in format_report(out)
