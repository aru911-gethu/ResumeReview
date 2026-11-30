"""Drawer focus handling and Practice cited-source withholding. Offline: reads the TS sources as text and, when bun
is on PATH, syntax-parses them with Bun's bundled transpiler. No browser or screen-reader coverage."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).parents[1] / "frontend"
UI_TSX = FRONTEND / "src" / "components" / "workspace" / "ui.tsx"
PRACTICE_TSX = FRONTEND / "src" / "pages" / "workspace" / "PracticePage.tsx"


def _block(text: str, start: str, stop: str) -> str:
    begin = text.index(start)
    return text[begin:text.index(stop, begin + len(start))]


def _drawer() -> str:
    return _block(UI_TSX.read_text(encoding="utf-8"), "const TAB_CANDIDATES", "export function Segmented")


def _cited() -> str:
    return _block(PRACTICE_TSX.read_text(encoding="utf-8").replace("\r\n", "\n"), "function CitedSource(", "function AttemptReview(")


def test_drawer_effect_is_keyed_on_open_only_and_reads_latest_close_handler():
    text = _drawer()
    assert "}, [open])" in text
    assert "[open, onClose]" not in text
    assert "closeRef.current = onClose" in text
    assert "closeRef.current()" in text
    keydown = _block(text, "const onKey", "document.addEventListener")
    assert "onClose()" not in keydown


def test_drawer_tab_stops_skip_disabled_hidden_and_inert_elements():
    text = _drawer()
    stops = _block(text, "function tabStops(", "function wrapTarget(")
    assert "el.tabIndex >= 0" in stops
    assert '!el.matches(":disabled")' in stops
    assert "!el.closest(\"[hidden], [inert], [aria-hidden='true']\")" in stops
    assert "el.getClientRects().length > 0" in stops
    assert 'getComputedStyle(el).visibility !== "hidden"' in stops


def test_drawer_tab_wraps_from_container_outside_focus_and_non_tabbable_holders():
    text = _drawer()
    wrap = _block(text, "function wrapTarget(", "function restoreFocus(")
    assert "if (stops.length === 0) return null" in wrap
    assert "active === root || !root.contains(active)" in wrap
    assert "compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING" in wrap
    keydown = _block(text, "const onKey", "document.addEventListener")
    assert "if (target === undefined) return" in keydown
    assert "(target ?? ref.current).focus()" in keydown


def test_drawer_returns_focus_only_to_a_live_enabled_opener_with_main_fallback():
    text = _drawer()
    restore = _block(text, "function restoreFocus(", "export function Drawer(")
    assert "opener.isConnected" in restore
    assert '!opener.matches(":disabled")' in restore
    assert "opener !== document.body" in restore
    assert "if (document.activeElement === opener) return" in restore
    assert 'document.getElementById("ws-main")?.focus()' in restore
    assert 'id="ws-main"' in (FRONTEND / "src" / "components" / "workspace" / "Shell.tsx").read_text(encoding="utf-8")
    assert "restoreFocus(opener)" in text


def test_cited_source_keeps_identity_checks_and_withholds_text_on_error_and_mismatch():
    text = _cited()
    assert "source.id === sourceId" in text
    assert "str(source.data.sha256) === str(span.sha256)" in text
    assert "str(source.data.role) === role" in text
    assert "Number(source.session_version) === Number(span.session_version)" in text
    assert "const verified = identityMatches && !cited.error" in text
    # The only SourceView is behind the verified guard, so an error (including revocation) or mismatch unmounts the text.
    assert text.count("<SourceView") == 1
    assert text.index("{verified && source && (") < text.index("<SourceView")
    assert "Cited source identity mismatch" in text
    assert "Its text is withheld." in text


def test_cited_source_hides_rechecked_text_from_sight_focus_and_accessibility_tree():
    text = _cited()
    assert "const showSource = verified && !cited.loading" in text
    assert 'style={showSource ? undefined : { visibility: "hidden" }}' in text
    assert "inert={!showSource || undefined}" in text
    assert "aria-hidden={!showSource || undefined}" in text


def test_cited_source_uses_persistent_focusable_status_and_restores_source_region():
    text = _cited()
    markup = text[text.index("  return (\n"):]
    assert markup.index('role="status" tabIndex={-1}') < markup.index("{cited.error &&")
    assert not re.search(r"if \(cited\.(loading|error)\) return", text)
    assert "status.current.focus()" in text
    assert "region.current.contains(active)" in text
    assert "holdFocus()\n      void reload()" in text
    assert "onRetry={() => { holdFocus(); void reload() }}" in text
    assert '.querySelector<HTMLElement>(".ws-source-body")?.focus()' in text
    assert "document.activeElement !== status.current" in text
    assert 'document.addEventListener("visibilitychange", onReturn)' in text
    assert 'window.addEventListener("focus", onReturn)' in text


def test_cited_source_highlight_is_stable_across_renders():
    text = _cited()
    assert "const highlight = useMemo(" in text
    assert "[start, end])" in text
    assert "highlight={highlight}" in text


def test_changed_sources_parse_as_tsx():
    bun = shutil.which("bun")
    if not bun:
        pytest.skip("bun unavailable for TSX syntax parse")
    files = json.dumps([str(UI_TSX), str(PRACTICE_TSX)])
    script = f'const t = new Bun.Transpiler({{ loader: "tsx" }}); for (const f of {files}) t.transformSync(await Bun.file(f).text())'
    subprocess.run([bun, "--no-install", "-e", script], cwd=FRONTEND, capture_output=True, text=True, check=True, timeout=60)
