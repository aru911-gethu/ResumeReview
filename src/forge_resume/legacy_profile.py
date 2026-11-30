"""UC-02: migrate the legacy profile and work-graph into staged, private Career Evidence.

Spec: docs/product/usecases/UC-02-profile-and-workgraph-to-evidence.md (TECHNICAL-DESIGN §13.2).
Each legacy fact becomes one staged record of the same shape the Career Evidence screen creates. Nothing is
approved, inferred or invented, and the legacy database and files are only read.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3

from . import workspace_career, workspace_store as store
from .config import settings
from .workgraph import FACT_KINDS

EVIDENCE = workspace_career.EVIDENCE
EMPTY_FIELDS = {"contribution": None, "mechanism": None, "outcome": None, "metric_context": None}


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _body(title: str, text: str, **fields) -> dict:
    body = {"title": title, "text": text, "official_title": None, "period": None, **EMPTY_FIELDS,
            "publication": "private"}
    body.update(fields)
    return body


def _legacy(source: str, path: str, kind: str, legacy_user_id: int, origin: str, **extra) -> dict:
    return {"source": source, "path": path, "kind": kind, "legacy_user_id": legacy_user_id,
            "origin_sha256": origin, "state": "legacy_unreviewed", "migrated_at": store.now(), **extra}


# --- plans -----------------------------------------------------------------------------------


def plan_profile(profile: dict, *, legacy_user_id: int) -> dict:
    origin = hashlib.sha256(json.dumps(profile, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    items, issues = [], []

    def add(path, kind, body, **extra):
        items.append({"path": path, "kind": kind, "body": body,
                      "legacy": _legacy("profile", path, kind, legacy_user_id, origin, **extra)})

    for i, exp in enumerate(profile.get("experience") or []):
        if not isinstance(exp, dict):
            continue
        company, role = _text(exp.get("company")), _text(exp.get("role"))
        start, end = _text(exp.get("start_date")), _text(exp.get("end_date"))
        if bool(start) != bool(end):
            issues.append({"code": "period_incomplete", "path": f"profile.experience[{i}]"})
        period = f"{start} – {end}" if start and end else None
        fields = {key: exp.get(key) for key in ("company", "role", "start_date", "end_date")}
        for j, bullet in enumerate(exp.get("bullets") or []):
            text = _text(bullet)
            if not text:
                continue
            add(f"profile.experience[{i}].bullets[{j}]", "experience_bullet",
                _body(company or f"Experience {i + 1}", text, official_title=role or None, period=period),
                fields=fields)

    for i, project in enumerate(profile.get("projects") or []):
        if not isinstance(project, dict):
            continue
        parts = [_text(project.get("description"))] + [_text(b) for b in project.get("bullets") or []]
        text = "\n".join(p for p in parts if p)
        if not text:
            issues.append({"code": "empty_item", "path": f"profile.projects[{i}]"})
            continue
        add(f"profile.projects[{i}]", "project", _body(_text(project.get("name")) or f"Project {i + 1}", text))

    for i, fact in enumerate(profile.get("facts") or []):
        text = _text(fact)
        if text:
            add(f"profile.facts[{i}]", "profile_fact", _body("Profile fact", text))

    skills = [_text(s) for s in profile.get("skills") or [] if _text(s)]
    if skills:
        add("profile.skills", "skills", _body("Skills (earlier profile)", "\n".join(skills)))

    not_migrated = [{"field": "basics", "reason": "contact_details_stay_in_account"}] if profile.get("basics") else []
    return {"items": items, "issues": issues, "not_migrated": not_migrated}


def plan_workgraph(graph: dict, *, legacy_user_id: int, origin_sha256: str = "") -> dict:
    nodes = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
    edges = [e for e in graph.get("edges") or graph.get("links") or [] if isinstance(e, dict)]
    parents: dict = {}
    children: dict = {}
    for edge in edges:
        parents.setdefault(edge.get("target"), []).append(edge)
        children.setdefault(edge.get("source"), []).append(edge)
    origin = origin_sha256 or hashlib.sha256(json.dumps(graph, sort_keys=True).encode("utf-8")).hexdigest()

    items, issues = [], []
    for node_id, node in nodes.items():
        kind = node.get("kind")
        if kind not in FACT_KINDS:
            continue
        path = f"workgraph.{node_id}"
        text = _text(node.get("text"))
        work_id = next((e["source"] for e in parents.get(node_id, [])
                        if nodes.get(e.get("source"), {}).get("kind") == "work"), None)
        if work_id is None or not text:
            issues.append({"code": "orphan_fact" if work_id is None else "empty_item", "path": path})
            continue
        work = nodes[work_id]
        rel = next((e.get("rel") for e in parents.get(work_id, []) if nodes.get(e.get("source"), {}).get("kind") == "me"), None)
        source = next((_text(nodes[e["target"]].get("text")) or None for e in children.get(node_id, [])
                       if nodes.get(e.get("target"), {}).get("kind") == "source"), None)
        fields = {}
        if kind == "outcome":
            fields["outcome"] = text
        elif kind == "metric":
            fields["metric_context"] = text
        items.append({"path": path, "kind": kind,
                      "body": _body(_text(work.get("title")) or "Work", text, **fields),
                      "legacy": _legacy("workgraph", path, kind, legacy_user_id, origin,
                                        private=bool(node.get("private")), proposed_contribution=rel,
                                        graph_source=source)})
    return {"items": items, "issues": issues, "not_migrated": []}


# --- migrate ---------------------------------------------------------------------------------


def _load_profile(legacy_user_id: int) -> dict | None:
    path = settings.data_dir / "forge.db"
    if not path.exists():
        return None
    try:
        with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as conn:
            row = conn.execute("SELECT data FROM profiles WHERE user_id = ?", (legacy_user_id,)).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    try:
        data = json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _existing_keys(owner: int) -> set[tuple[str, str]]:
    keys = set()
    for record in store.list_records(owner, EVIDENCE):
        legacy = record["data"].get("legacy")
        if isinstance(legacy, dict) and legacy.get("path"):
            keys.add((legacy["path"], record["data"].get("source_sha256")))
    return keys


def migrate_profile(owner: int, legacy_user_id: int, *, dry_run: bool = False) -> dict:
    report = {"dry_run": dry_run, "created": [], "skipped": [], "not_migrated": [], "quarantined": [], "issues": []}
    plans = []

    profile = _load_profile(legacy_user_id)
    if profile is None:
        report["not_migrated"].append({"field": "profile", "reason": "no_legacy_profile"})
    else:
        plans.append(plan_profile(profile, legacy_user_id=legacy_user_id))

    if (settings.data_dir / "work_graph.json").exists():
        report["quarantined"].append({"file": "work_graph.json", "reason": "ambiguous_owner"})
    graph_path = settings.data_dir / f"work_graph_{int(legacy_user_id)}.json"
    if graph_path.exists():
        raw = graph_path.read_bytes()
        try:
            graph = json.loads(raw.decode("utf-8"))
            if not isinstance(graph, dict):
                raise ValueError
        except (UnicodeDecodeError, ValueError):
            report["quarantined"].append({"file": graph_path.name, "reason": "unreadable_json"})
        else:
            plans.append(plan_workgraph(graph, legacy_user_id=legacy_user_id,
                                        origin_sha256=hashlib.sha256(raw).hexdigest()))

    done = _existing_keys(owner)
    for plan in plans:
        report["issues"] += plan["issues"]
        report["not_migrated"] += plan["not_migrated"]
        for item in plan["items"]:
            key = (item["path"], store.content_hash(item["body"]["text"]))
            if key in done:
                report["skipped"].append({"path": item["path"], "reason": "already_migrated"})
                continue
            if dry_run:
                report["created"].append({"path": item["path"], "evidence_id": None})
                continue
            body = workspace_career.EvidenceIn(**item["body"])
            record = workspace_career._create_evidence(owner, body, extra={"legacy": item["legacy"]})
            done.add(key)
            report["created"].append({"path": item["path"], "evidence_id": record["id"]})
    return report
