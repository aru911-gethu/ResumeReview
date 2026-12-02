"""Execute real frontend application builders offline and assert backend request shapes."""
import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from forge_resume import workspace_career as career

FRONTEND = Path(__file__).resolve().parents[1]


def _bodies():
    bun = shutil.which("bun")
    if not bun:
        pytest.skip("bun unavailable for TypeScript contract")
    run = subprocess.run([bun, "--no-install", "tests/application-contract.ts"], cwd=FRONTEND,
                         text=True, capture_output=True, check=True, timeout=20)
    return json.loads(run.stdout)


def test_actual_application_builders_preserve_release_selection_and_user_assertion():
    bodies = _bodies()
    for name in ("prepared", "applied_unconfirmed", "applied_confirmed", "shortlisted_confirmed", "interviewing_confirmed",
                 "withdrawn_before"):
        parsed = career.ApplicationIn.model_validate(bodies[name])
        assert parsed.resume_id == "resume-fixture"
        assert parsed.notes == "fixture note"
        assert parsed.release_id == ("latest-fixture" if name == "prepared" else "older-fixture")
        assert set(bodies[name]) <= set(career.ApplicationIn.model_fields)
    assert "confirm_applied" not in bodies["prepared"]
    assert bodies["applied_unconfirmed"]["confirm_applied"] is False
    assert bodies["applied_confirmed"]["confirm_applied"] is True
    assert bodies["shortlisted_confirmed"]["confirm_applied"] is True
    assert bodies["interviewing_confirmed"]["confirm_applied"] is True
    assert "confirm_applied" not in bodies["withdrawn_before"]
    assert career.ApplicationPatch.model_validate(bodies["later_stage"]).confirm_applied is False
    assert "confirm_applied" not in bodies["withdrawn_patch"]
    path = urlsplit(bodies["selected_download"])
    assert path.path.endswith("/r%C3%A9sum%C3%A9%20%2Fx/download")
    assert parse_qs(path.query) == {"release_id": ["release & 1"]}
