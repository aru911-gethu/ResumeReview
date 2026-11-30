"""UC-04: bring proofcv's cards, bullet bank, tracker and master résumés into the workspace.

Spec: docs/product/usecases/UC-04-proofcv-data.md (TECHNICAL-DESIGN §13.2). Everything arrives staged or
unconfirmed. Private card sections, non-public metrics and salary fields stay in proofcv. proofcv is only read.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from . import workspace_career, workspace_store as store

EVIDENCE, OPPORTUNITY, MASTER = workspace_career.EVIDENCE, "opportunity", "master_resume"
PRODUCT, PROGRAM = "technical-product-manager", "technical-program-manager"
SALARY_KEYS = ("salary_min_lpa", "salary_max_lpa", "salary_basis", "vs_my_lpa")


def _lens_for(text: str) -> str | None:
    low = text.lower()
    return PRODUCT if "product" in low else PROGRAM if "program" in low else None


def _section(text: str, name: str) -> str:
    match = re.search(rf"^## {re.escape(name)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else ""


def _front_matter(text: str):
    match = re.match(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)(.*)\Z", text, re.S)
    if not match:
        return None, text
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return None, text
    return (meta if isinstance(meta, dict) else None), match.group(2)


def _metric_line(m: dict) -> str:
    return f"{m.get('name')}: {m.get('delta')} ({m.get('scope')})"


class _Run:
    """One migration run: report, duplicate tracking and writes."""

    def __init__(self, owner: int, dry_run: bool):
        self.owner, self.dry_run = owner, dry_run
        self.report = {"dry_run": dry_run, "created": [], "skipped": [], "not_migrated": [], "issues": []}
        self.paths: set[tuple[str, str]] = set()
        self.texts: dict[str, str] = {}
        for record in store.list_records(owner, EVIDENCE):
            sha, legacy = record["data"].get("source_sha256"), record["data"].get("legacy")
            path = legacy.get("path") if isinstance(legacy, dict) else None
            if path:
                self.paths.add((path, sha))
            self.texts.setdefault(sha, path or record["id"])
        self.legacy_paths = {r["data"]["legacy"]["path"]: r for kind in (OPPORTUNITY, MASTER)
                             for r in store.list_records(owner, kind)
                             if isinstance(r["data"].get("legacy"), dict) and r["data"]["legacy"].get("path")}

    def skip(self, path, reason):
        self.report["skipped"].append({"path": path, "reason": reason})

    def issue(self, code, path):
        self.report["issues"].append({"code": code, "path": path})

    def created(self, path, kind, record_id):
        self.report["created"].append({"path": path, "kind": kind, "id": record_id})

    def evidence(self, path: str, body: dict, legacy: dict) -> None:
        sha = store.content_hash(body["text"])
        if (path, sha) in self.paths:
            return self.skip(path, "already_migrated")
        if sha in self.texts:
            return self.skip(path, "duplicate_text")
        self.paths.add((path, sha))
        self.texts[sha] = path
        record_id = None
        if not self.dry_run:
            fields = {"official_title": None, "period": None, "contribution": None, "mechanism": None,
                      "outcome": None, "metric_context": None, "publication": "private", **body}
            record = workspace_career._create_evidence(
                self.owner, workspace_career.EvidenceIn(**fields),
                extra={"legacy": {**legacy, "path": path, "state": "legacy_unreviewed", "migrated_at": store.now()}})
            record_id = record["id"]
        self.created(path, "evidence", record_id)

    def record(self, path: str, kind: str, data: dict, sha: str | None = None) -> None:
        existing = self.legacy_paths.get(path)
        if existing and (sha is None or existing["data"].get("source", {}).get("sha256") == sha):
            return self.skip(path, "already_migrated")
        record_id = None if self.dry_run else store.create(self.owner, kind, data)["id"]
        self.created(path, kind, record_id)


# --- sources ---------------------------------------------------------------------------------


def _cards(run: _Run, root: Path) -> dict[str, str]:
    titles: dict[str, str] = {}
    private_sections = private_metrics = 0
    for path in sorted((root / "work_repo" / "cards").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta, body = _front_matter(text)
        if meta is None:
            run.issue("invalid_card", f"proofcv.cards.{path.stem}")
            continue
        card_id = str(meta.get("id") or path.stem)
        title = str(meta.get("public_title") or card_id)
        titles[card_id] = title
        if _section(body, "Private"):
            private_sections += 1
        metrics = [m for m in meta.get("metrics") or [] if isinstance(m, dict)]
        public = [m for m in metrics if m.get("public") is True]
        private_metrics += len(metrics) - len(public)
        period = str(meta["period"]) if meta.get("period") not in (None, "") else None
        detail = _section(body, "Detail")
        kind = "card" if detail else "card_summary"
        if not detail:
            detail = "\n".join([title] + ([f"Period: {period}"] if period else []) + [f"- {_metric_line(m)}" for m in public])
        run.evidence(f"proofcv.cards.{card_id}",
                     {"title": title, "text": detail, "period": period,
                      "metric_context": "; ".join(_metric_line(m) for m in public) or None},
                     {"source": "proofcv_card", "kind": kind, "card_id": card_id, "roles": meta.get("roles"),
                      "skills": meta.get("skills"), "domains": meta.get("domains"), "tier": meta.get("tier")})
    for field, count in (("cards.private_sections", private_sections), ("cards.private_metrics", private_metrics)):
        if count:
            run.report["not_migrated"].append({"field": field, "reason": "private_stays_in_proofcv", "count": count})
    return titles


def _bullets(run: _Run, root: Path, titles: dict[str, str]) -> None:
    path = root / "work_repo" / "bullets.jsonl"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            bullet = json.loads(line)
        except json.JSONDecodeError:
            run.issue("invalid_bullet", "proofcv.bullets")
            continue
        text = bullet.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        card_id = str(bullet.get("card_id") or "")
        run.evidence(f"proofcv.bullets.{bullet.get('id')}", {"title": titles.get(card_id) or card_id or "Bullet", "text": text},
                     {"source": "proofcv_bullet", "kind": "bullet", "card_id": card_id,
                      "role_lens": bullet.get("role_lens"), "keywords": bullet.get("keywords"),
                      "proofcv_status": bullet.get("source")})


def _tracker(run: _Run, root: Path, exclude: set[str]) -> None:
    path = root / "data" / "state" / "tracker.jsonl"
    if not path.exists():
        return
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    salary_rows = sum(1 for r in rows if any(r.get(k) not in (None, "") for k in SALARY_KEYS))
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        key = (str(row.get("company") or "").strip(), str(row.get("title") or "").strip())
        groups.setdefault(key, []).append(row)
    for (company, title), items in groups.items():
        path_key = f"proofcv.tracker.{company.lower()}|{title.lower()}"
        if company.lower() in exclude:
            run.skip(path_key, "excluded_company")
            continue
        items.sort(key=lambda r: str(r.get("ts") or ""))
        lens = _lens_for(title)
        if lens is None:
            run.issue("lens_unknown", path_key)
        run.issue("jd_missing", path_key)
        url = next((r["url"] for r in reversed(items) if r.get("url")), None)
        applied = next((r["applied_at"] for r in items if r.get("applied_at")), None)
        run.record(path_key, OPPORTUNITY, {
            "title": title, "company": company, "lens": lens, "url": url, "url_fetched": False,
            "discovery_origin": None,
            "jd": {"text": "", "sha256": store.content_hash(""), "received_at": store.now(), "untrusted": True,
                   "immutable": True},
            "status": "unconfirmed", "proposed_requirements": [], "requirements": [], "confirmation": None,
            "confirmations": [], "matches": [], "matches_confirmation_id": None, "match_history": [],
            "legacy": {"source": "proofcv_tracker", "path": path_key,
                       "history": [{"ts": r.get("ts"), "status": r.get("status"), "source": r.get("source")} for r in items],
                       "last_status": items[-1].get("status"), "applied_at": applied,
                       "state": "legacy_unreviewed", "migrated_at": store.now()}})
    if salary_rows:
        run.report["not_migrated"].append({"field": "tracker.salary", "reason": "salary_not_copied", "count": salary_rows})


def parse_master(text: str) -> list[dict]:
    """Split a master résumé into sections (see the UC-04 spec)."""
    sections: list[dict] = []
    current = {"heading": "", "lines": [], "from_h2": False}

    def flush():
        body = "\n".join(current["lines"]).strip()
        if body or current["heading"]:
            sections.append({"heading": current["heading"], "body": body})

    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("## "):
            flush()
            heading, _, rest = line[3:].partition("**")
            current = {"heading": heading.strip(), "lines": [rest.strip()] if rest.strip() else [], "from_h2": True}
        elif line.startswith("### "):
            role = line[4:].strip()
            if current["from_h2"] and not "\n".join(current["lines"]).strip():
                current["lines"].append(role)
                current["from_h2"] = False
            else:
                flush()
                current = {"heading": "", "lines": [role], "from_h2": False}
        else:
            if not sections and not current["lines"] and line.startswith("# "):
                line = line[2:]
            current["lines"].append(line)
    flush()
    kept = [s for s in sections if s["body"]]
    return [{"id": f"m-{i}", "heading": s["heading"], "original_text": s["body"]} for i, s in enumerate(kept, 1)]


def _masters(run: _Run, root: Path) -> None:
    folder = root / "assets" / "resume_master"
    for path in sorted(folder.glob("0*.md")):
        if path.name.endswith(".bak.md"):
            continue
        text = path.read_text(encoding="utf-8")
        sha = store.content_hash(text)
        name = re.sub(r"^\d+_", "", path.stem).replace("_", " ")
        key = f"proofcv.masters.{path.name}"
        run.record(key, MASTER, {
            "name": name, "lens": _lens_for(name), "source": {"file": path.name, "text": text, "sha256": sha},
            "sections": parse_master(text),
            "legacy": {"source": "proofcv_master", "path": key, "state": "legacy_unreviewed", "migrated_at": store.now()},
        }, sha=sha)


def migrate_proofcv(owner: int, root, *, dry_run: bool = False, exclude_companies=()) -> dict:
    root = Path(root)
    run = _Run(owner, dry_run)
    titles = _cards(run, root)
    _bullets(run, root, titles)
    _tracker(run, root, {c.lower().strip() for c in exclude_companies})
    _masters(run, root)
    return run.report
