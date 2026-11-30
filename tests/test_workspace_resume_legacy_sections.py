"""PATCH of resume sections keeps legacy review data and resolves it on a decision (offline)."""
from forge_resume import workspace_career as wc


def test_patch_keeps_alternatives_and_legacy_and_resolves_needs_resolution():
    existing = [{"id": "s1", "heading": "H", "original_text": "orig", "selected_text": "orig",
                 "fact_ids": [], "decision": None, "alternatives": [{"text": "alt"}],
                 "legacy": {"source": "x"}, "needs_resolution": True}]
    proposed = [wc.SectionPatch(id="s1", heading="H", original_text="orig", selected_text="new",
                                fact_ids=[], decision="accept")]
    result = wc._checked_sections(owner=1, existing=existing, proposed=proposed)
    assert result[0]["alternatives"] == existing[0]["alternatives"]
    assert result[0]["legacy"] == existing[0]["legacy"]
    assert result[0]["needs_resolution"] is False


def test_plain_section_keeps_exactly_the_six_keys():
    existing = [{"id": "s1", "heading": "H", "original_text": "orig", "selected_text": "orig",
                 "fact_ids": [], "decision": None}]
    proposed = [wc.SectionPatch(id="s1", heading="H", original_text="orig", selected_text="orig",
                                fact_ids=[], decision="keep")]
    result = wc._checked_sections(owner=1, existing=existing, proposed=proposed)
    assert set(result[0]) == {"id", "heading", "original_text", "selected_text", "fact_ids", "decision"}


def test_undecided_restore_keeps_needs_resolution_true():
    existing = [{"id": "s1", "heading": "H", "original_text": "orig", "selected_text": "orig",
                 "fact_ids": [], "decision": None, "alternatives": [{"text": "alt"}],
                 "legacy": {"source": "x"}, "needs_resolution": True}]
    proposed = [wc.HistoricalSection(id="s1", heading="H", original_text="orig", selected_text="orig",
                                     fact_ids=[], decision=None)]
    result = wc._checked_sections(owner=1, existing=existing, proposed=proposed)
    assert result[0]["needs_resolution"] is True
    assert result[0]["alternatives"] == existing[0]["alternatives"]
    assert result[0]["legacy"] == existing[0]["legacy"]
