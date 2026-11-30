"""useResource binds data/error/loading/replace to the exact active path.

Runs the executable Bun fixtures for the pure transition helper, then checks the hook's source wires that helper.
The source checks are supplements: they are not React or browser tests.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
HOOK = (FRONTEND / "src" / "hooks" / "useResource.ts").read_text(encoding="utf-8")


def _bun():
    bun = shutil.which("bun")
    if not bun:
        pytest.skip("bun is needed to execute the TypeScript state fixtures")
    return bun


def test_state_fixtures_pass():
    out = subprocess.run([_bun(), "--no-install", "tests/resource-path-state.ts"], cwd=FRONTEND,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    m = re.search(r"resource path state: (\d+) executable cases passed", out.stdout)
    assert m and int(m.group(1)) >= 20, out.stdout


def test_render_output_is_derived_for_the_rendered_path():
    assert "rs.view(state, path)" in HOOK
    assert re.search(r"return \{ \.\.\.rs\.view\(state, path\), reload, replace \}", HOOK)


def test_hook_has_no_separate_unbound_state():
    assert "useState<T | undefined>" not in HOOK
    assert "replace: setData" not in HOOK
    assert len(re.findall(r"\buseState\b", HOOK)) == 2  # import + the single bound state


def test_every_async_result_goes_through_ticket_guards():
    assert "rs.resolve(s, t, next)" in HOOK
    assert "rs.reject(s, t, err)" in HOOK
    assert re.search(r"seq: \+\+seq\.current", HOOK)
    assert "useRef(0)" in HOOK


def test_unmounted_and_stale_closures_cannot_write():
    assert "if (mounted.current) setState(fn)" in HOOK
    assert "mounted.current = false" in HOOK
    assert HOOK.count("livePath.current !== path") == 2
    assert "rs.replace(s, path, next)" in HOOK


def test_path_change_enters_new_path_before_fetching():
    assert "rs.begin(enterPath ? rs.enter(s, p) : s, t)" in HOOK
    assert "update((s) => rs.enter(s, null))" in HOOK
