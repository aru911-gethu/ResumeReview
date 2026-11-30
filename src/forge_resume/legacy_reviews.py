"""UC-01: migrate legacy review JSON files into unconfirmed opportunities and Resume Studio drafts.

Spec: docs/product/usecases/UC-01-legacy-review-migration.md (TECHNICAL-DESIGN §13.2 step 4).
Nothing is approved or invented: every section starts undecided, choices that cannot be resolved to stored
text become `needs_resolution`, unanchored suggestions are kept aside, and source files are only read.
"""

from __future__ import annotations

import hashlib
import json
import re

from . import workspace_store as store
from .config import settings

OPPORTUNITY, RESUME = "opportunity", "resume"
LENS_BY_ROLE = {"PM": "technical-product-manager", "TPM": "technical-program-manager"}
PLACEHOLDER = re.compile(r"\{[^{}]*\}")
VERCEL_VARIANT_KEYS = ("alt", "v", "n")


class LegacyReviewError(Exception):
    """A whole-file problem; the file is quarantined and nothing is written for it."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# --- small helpers ---------------------------------------------------------------------------


def _score(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clean(text) -> str:
    return text.replace("[[", "").replace("]]", "") if isinstance(text, str) else ""


def _issue(code: str, item_index: int | None = None, **extra) -> dict:
    return {"code": code, "item_index": item_index, **extra}


def _whole_line_starts(lines: list[str], needle: list[str]) -> list[int]:
    size = len(needle)
    return [i for i in range(len(lines) - size + 1) if lines[i:i + size] == needle]


# --- anchoring and sections ------------------------------------------------------------------


def _anchor_items(base: str, lines: list[str], items: list) -> tuple[list[tuple[int, int, int]], list[dict], list[dict]]:
    """Return (anchors as (start, end, item_index) sorted by position, issues, unplaced suggestions)."""
    anchors: list[tuple[int, int, int]] = []
    claimed: set[int] = set()
    issues: list[dict] = []
    unplaced: list[dict] = []

    for index, item in enumerate(items):
        if not isinstance(item, dict):
            issues.append(_issue("invalid_item", index))
            continue
        find = item.get("find")
        code = None
        if find is None:
            code = "new_line_not_migrated"
        elif not isinstance(find, str) or not find.strip():
            code = "anchor_not_found"
        else:
            needle = find.replace("\r\n", "\n").split("\n")
            starts = _whole_line_starts(lines, needle)
            if len(starts) > 1:
                code = "anchor_ambiguous"
            elif not starts:
                code = "anchor_not_line_aligned" if find.replace("\r\n", "\n") in base else "anchor_not_found"
            else:
                span = set(range(starts[0], starts[0] + len(needle)))
                if span & claimed:
                    code = "anchor_overlap"
                else:
                    claimed |= span
                    anchors.append((starts[0], starts[0] + len(needle), index))
        if code:
            issues.append(_issue(code, index, label=item.get("l")))
            unplaced.append({"item_index": index, "label": item.get("l"), "find": find,
                             "after": item.get("after"), "text": _clean(item.get("a")), "reason": code})

    anchors.sort()
    return anchors, issues, unplaced


def _alternatives(item: dict, original: str) -> list[dict]:
    candidates = [("rec", "legacy_recommended", item.get("a"), item.get("as"))]
    alts = item.get("alts") if isinstance(item.get("alts"), list) else []
    candidates += [(f"alt-{i}", "legacy_alternative", alt.get("t"), alt.get("s"))
                   for i, alt in enumerate(alts) if isinstance(alt, dict)]
    seen = {original}
    result = []
    for alt_id, origin, text, score in candidates:
        text = _clean(text)
        if not text.strip() or text in seen:
            continue
        seen.add(text)
        result.append({"id": alt_id, "text": text, "score": _score(score), "origin": origin,
                       "needs_input": bool(PLACEHOLDER.search(text))})
    return result


def _plain_section(lines: list[str], start: int) -> dict | None:
    nonblank = [i for i, line in enumerate(lines) if line.strip()]
    if not nonblank:
        return None
    first, last = nonblank[0], nonblank[-1]
    text = "\n".join(lines[first:last + 1])
    return {"id": f"base-{start + first}", "heading": "", "original_text": text, "selected_text": text,
            "fact_ids": [], "decision": None, "alternatives": [], "needs_resolution": False, "legacy": None}


# --- legacy choices --------------------------------------------------------------------------


def _target_text(item: dict, alt_id: str) -> str:
    if alt_id == "rec":
        return _clean(item.get("a"))
    alts = item.get("alts") if isinstance(item.get("alts"), list) else []
    k = int(alt_id.split("-", 1)[1])
    if 0 <= k < len(alts) and isinstance(alts[k], dict):
        return _clean(alts[k].get("t"))
    return ""


def _from_alternative(item: dict, alt_id: str, index: int, raw, resolution: str, issues: list[dict]) -> dict:
    text = _target_text(item, alt_id)
    if not text.strip():
        return {"raw": raw, "resolution": "needs_resolution", "text": None}
    if PLACEHOLDER.search(text):
        issues.append(_issue("placeholder_unfilled", index))
        return {"raw": raw, "resolution": "needs_resolution", "text": None}
    return {"raw": raw, "resolution": resolution, "text": text}


def _forge_choice(item: dict, index: int, raw, original: str, decisions: dict, issues: list[dict]) -> dict:
    key = str(index)
    if not isinstance(raw, str):
        issues.append(_issue("corrupt_choice", index))
        return {"raw": raw, "resolution": "needs_resolution", "text": None}
    if raw in ("b", "skip"):
        return {"raw": raw, "resolution": "resolved", "text": original}
    if raw == "a":
        return _from_alternative(item, "rec", index, raw, "resolved", issues)
    if raw.isdigit():
        return _from_alternative(item, f"alt-{int(raw)}", index, raw, "resolved", issues)
    if raw == "custom":
        custom = decisions.get("custom") if isinstance(decisions.get("custom"), dict) else {}
        text = custom.get(key)
        if isinstance(text, str) and text.strip():
            return {"raw": raw, "resolution": "resolved", "text": text}
        return {"raw": raw, "resolution": "needs_resolution", "text": None}
    match = re.fullmatch(r"ai-(\d+)", raw)
    if match:
        stored = decisions.get("ai") if isinstance(decisions.get("ai"), dict) else {}
        texts = stored.get(key)
        n = int(match.group(1))
        if isinstance(texts, list) and n < len(texts) and isinstance(texts[n], str) and texts[n].strip():
            return {"raw": raw, "resolution": "resolved", "text": texts[n]}
        return {"raw": raw, "resolution": "needs_resolution", "text": None}
    issues.append(_issue("corrupt_choice", index))
    return {"raw": raw, "resolution": "needs_resolution", "text": None}


def _vercel_choice(item: dict, index: int, raw, original: str, issues: list[dict]) -> dict:
    if not isinstance(raw, dict):
        issues.append(_issue("corrupt_choice", index))
        return {"raw": raw, "resolution": "needs_resolution", "text": None}
    if any(key in raw for key in VERCEL_VARIANT_KEYS):
        return {"raw": raw, "resolution": "needs_resolution", "text": None}
    if raw.get("c") is True:
        return _from_alternative(item, "rec", index, raw, "inferred_from_legacy_flag", issues)
    return {"raw": raw, "resolution": "inferred_from_legacy_flag", "text": original}


def _choices(decisions, anchored: dict[int, tuple[dict, str]], issues: list[dict]) -> dict[int, dict]:
    """Map anchored item index -> choice record. `anchored` maps index -> (item, original_text)."""
    # No legacy choice means no chosen text; the section still shows its original line.
    none = {index: {"raw": None, "resolution": "no_legacy_decision", "text": None} for index in anchored}
    if decisions is None:
        return none
    if isinstance(decisions, dict) and isinstance(decisions.get("choices"), dict):
        table, fmt = decisions["choices"], "forge"
    elif isinstance(decisions, dict) and isinstance(decisions.get("st"), dict):
        table, fmt = decisions["st"], "vercel"
    else:
        issues.append(_issue("corrupt_decisions"))
        return {index: {"raw": None, "resolution": "needs_resolution", "text": None} for index in anchored}

    result = dict(none)
    for key, raw in table.items():
        if not (isinstance(key, str) and key.isdigit()):
            issues.append(_issue("corrupt_choice", None, key=str(key)))
            continue
        index = int(key)
        if index not in anchored:
            issues.append(_issue("choice_for_missing_item", index))
            continue
        item, original = anchored[index]
        if fmt == "forge":
            result[index] = _forge_choice(item, index, raw, original, decisions, issues)
        else:
            result[index] = _vercel_choice(item, index, raw, original, issues)
    return result


# --- plan -----------------------------------------------------------------------------------


def plan_review(doc: dict, *, file_name: str, legacy_user_id: int, source_sha256: str) -> dict:
    """Convert one legacy review document into record data. Pure: writes nothing."""
    if not isinstance(doc, dict):
        raise LegacyReviewError("invalid_structure")
    job = doc.get("job") if isinstance(doc.get("job"), dict) else {}
    profile = doc.get("profile") if isinstance(doc.get("profile"), dict) else {}
    review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
    base, items = profile.get("base"), review.get("items")
    if not isinstance(base, str) or not isinstance(items, list):
        raise LegacyReviewError("invalid_structure")
    lens = LENS_BY_ROLE.get(job.get("role"))
    if lens is None:
        raise LegacyReviewError("unknown_lens")

    meta = review.get("meta") if isinstance(review.get("meta"), dict) else {}
    issues: list[dict] = []
    jd = job.get("jd") if isinstance(job.get("jd"), str) else ""
    if not jd.strip():
        issues.append(_issue("jd_missing"))

    base = base.replace("\r\n", "\n")
    lines = base.split("\n")
    anchors, anchor_issues, unplaced = _anchor_items(base, lines, items)
    issues += anchor_issues

    anchored = {index: (items[index], "\n".join(lines[start:end])) for start, end, index in anchors}
    choices = _choices(doc.get("decisions"), anchored, issues)

    sections: list[dict] = []
    position = 0
    for start, end, index in anchors:
        plain = _plain_section(lines[position:start], position)
        if plain:
            sections.append(plain)
        item, original = anchored[index]
        choice = choices[index]
        sections.append({
            "id": f"rv-{index}", "heading": "", "original_text": original,
            "selected_text": choice["text"] if choice["text"] is not None else original,
            "fact_ids": [], "decision": None,
            "alternatives": _alternatives(item, original),
            "needs_resolution": choice["resolution"] == "needs_resolution",
            "legacy": {"item_index": index, "label": item.get("l"), "why": item.get("why"),
                       "serves": item.get("serves"), "question": item.get("q"),
                       "base_score": _score(item.get("bs")), "choice": choice},
        })
        position = end
    tail = _plain_section(lines[position:], position)
    if tail:
        sections.append(tail)

    provenance = {"source": "review_json", "file": file_name, "source_sha256": source_sha256,
                  "legacy_user_id": legacy_user_id, "migrated_at": store.now()}
    reqs = meta.get("reqs") if isinstance(meta.get("reqs"), list) else []
    texts = [r.get("text") for r in reqs if isinstance(r, dict) and isinstance(r.get("text"), str) and r["text"].strip()]
    jd_sha = store.content_hash(jd)
    opportunity = {
        "title": str(job.get("title") or ""), "company": str(job.get("company") or ""), "lens": lens,
        "url": None, "url_fetched": False, "discovery_origin": None,
        "jd": {"text": jd, "sha256": jd_sha, "received_at": store.now(), "untrusted": True, "immutable": True},
        "status": "unconfirmed",
        "proposed_requirements": [{"index": i, "text": t, "quote": None} for i, t in enumerate(texts)],
        "requirements": [], "confirmation": None, "confirmations": [],
        "matches": [], "matches_confirmation_id": None, "match_history": [],
        "legacy": dict(provenance),
    }
    resume = {
        "title": f"{opportunity['company']} — {opportunity['title']}",
        "opportunity": {"id": None, "confirmation_id": None, "jd_sha256": jd_sha, "lens": lens},
        "sections": sections, "quality": "unevaluated", "release": None, "releases": [],
        "status": "legacy_unreviewed",
        "legacy": {**provenance, "unplaced_suggestions": unplaced, "issues": issues,
                   "scores": {"before": _score(meta.get("before")), "now": _score(meta.get("now")),
                              "cap": _score(meta.get("cap")), "basis": "legacy_estimate_not_evaluated"}},
    }
    return {"opportunity": opportunity, "resume": resume, "issues": issues}


# --- migrate --------------------------------------------------------------------------------


def _migrated_hashes(owner: int) -> set[str]:
    found = set()
    for kind in (OPPORTUNITY, RESUME):
        for record in store.list_records(owner, kind):
            legacy = record["data"].get("legacy")
            if isinstance(legacy, dict) and legacy.get("source_sha256"):
                found.add(legacy["source_sha256"])
    return found


def migrate_reviews(owner: int, legacy_user_id: int, *, dry_run: bool = False) -> dict:
    """Migrate every review file of one legacy user into records owned by `owner`."""
    report = {"dry_run": dry_run, "migrated": [], "skipped": [], "quarantined": [], "issues": []}
    folder = settings.data_dir / "reviews" / str(int(legacy_user_id))
    if not folder.is_dir():
        return report
    done = _migrated_hashes(owner)
    for path in sorted(folder.glob("*.json"), key=lambda p: p.name):
        if not path.is_file():
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest in done:
            report["skipped"].append({"file": path.name, "reason": "already_migrated"})
            continue
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            report["quarantined"].append({"file": path.name, "reason": "unreadable_json"})
            continue
        try:
            planned = plan_review(doc, file_name=path.name, legacy_user_id=int(legacy_user_id),
                                  source_sha256=digest)
        except LegacyReviewError as error:
            report["quarantined"].append({"file": path.name, "reason": error.reason})
            continue
        report["issues"] += [{"file": path.name, **issue} for issue in planned["issues"]]
        if dry_run:
            report["migrated"].append({"file": path.name, "opportunity_id": None, "resume_id": None})
            continue
        with store.transaction():
            opportunity = store.create(owner, OPPORTUNITY, planned["opportunity"])
            planned["resume"]["opportunity"]["id"] = opportunity["id"]
            resume = store.create(owner, RESUME, planned["resume"])
        done.add(digest)
        report["migrated"].append({"file": path.name, "opportunity_id": opportunity["id"],
                                   "resume_id": resume["id"]})
    return report
