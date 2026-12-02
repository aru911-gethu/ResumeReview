"""Career evidence search finds a fact by the name of its skill (UC-13 S4.1 stores registry IDs in `fact.skill_ids`).

Runs the executable Bun fixtures for the pure filter, then checks that the page hands the skill list to it.
The source check is a supplement: it is not a React or browser test.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
PAGE = (FRONTEND / "src" / "pages" / "workspace" / "CareerEvidencePage.tsx").read_text(encoding="utf-8")


def _run(fixture):
    bun = shutil.which("bun")
    if not bun:
        pytest.skip("bun is needed to execute the TypeScript search fixtures")
    return subprocess.run([bun, "--no-install", fixture], cwd=FRONTEND, capture_output=True, text=True, timeout=60)


def test_search_finds_a_fact_by_its_skill_name():
    out = _run("tests/evidence-search-skills.ts")
    assert out.returncode == 0, out.stdout + out.stderr
    m = re.search(r"evidence search by skill name: (\d+) executable cases passed", out.stdout)
    assert m and int(m.group(1)) >= 8, out.stdout


def test_earlier_search_cases_still_pass():
    out = _run("tests/evidence-search.ts")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "evidence search: 7 executable cases passed" in out.stdout


def test_page_gives_the_skill_list_to_the_search():
    page = PAGE.split("function EvidenceForm")[0]
    assert 'const skills = useResource<WsRecord[]>("/skills")' in page
    assert "filterEvidence(list.data ?? [], query, statusFilter, skills.data ?? [])" in page
