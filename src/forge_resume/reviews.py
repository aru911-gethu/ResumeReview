"""Imported Vercel-style reviews: per-user JSON snapshots of a job + its line-by-line
scored review + the base resume. Stored under data_dir/reviews/<user_id>/<id>.json.

Each file is the shape the Resume Review connector returns:
  {job:{id,company,title,role}, profile:{base,...}, review:{meta,items:[...]}, decisions}
This module only reads/lists them and saves the user's per-line choices back into `decisions`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from forge_resume.config import settings

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def _dir(user_id: int) -> Path:
    d = settings.data_dir / "reviews" / str(user_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(user_id: int, review_id: str) -> Path | None:
    if not _SAFE_ID.match(review_id):
        return None
    p = _dir(user_id) / f"{review_id}.json"
    # Guard against traversal: the resolved path must stay inside the user's dir.
    try:
        p.resolve().relative_to(_dir(user_id).resolve())
    except ValueError:
        return None
    return p


def list_reviews(user_id: int) -> list[dict]:
    out = []
    for p in sorted(_dir(user_id).glob("*.json")):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        job = doc.get("job", {})
        meta = doc.get("review", {}).get("meta", {})
        out.append(
            {
                "id": job.get("id") or p.stem,
                "company": job.get("company", ""),
                "title": job.get("title", ""),
                "role": job.get("role", ""),
                "before": meta.get("before"),
                "now": meta.get("now"),
                "cap": meta.get("cap"),
                "lines": len(doc.get("review", {}).get("items", [])),
            }
        )
    return out


def get_review(user_id: int, review_id: str) -> dict | None:
    p = _path(user_id, review_id)
    if p is None or not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_decisions(user_id: int, review_id: str, decisions: dict) -> dict | None:
    """Merge the user's per-line choices into the stored file's `decisions` and return it."""
    p = _path(user_id, review_id)
    if p is None or not p.exists():
        return None
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    doc["decisions"] = decisions
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return decisions
