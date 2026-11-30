"""Stage 8 job store: jobs live in the same forge.db as the profile (path via profile.db_path(), read at call time so tests can redirect settings.data_dir).
"""

from __future__ import annotations

import sqlite3
from contextlib import closing

from pydantic import BaseModel, Field, TypeAdapter

from forge_resume import ingest, profile, scoring, tailor
from forge_resume.config import settings
from forge_resume.ingest import Requirement
from forge_resume.scoring import Answers
from forge_resume.tailor import Unit

_REQS = TypeAdapter(list[Requirement])
_UNITS = TypeAdapter(list[Unit])
_SELECT = "SELECT id, title, company, raw_jd, requirements, answers, fit, units FROM jobs"


class Job(BaseModel):
    id: int
    title: str
    company: str
    raw_jd: str
    requirements: list[ingest.Requirement]
    answers: scoring.Answers
    fit: int
    units: list[tailor.Unit] = Field(default_factory=list)


LEGACY_TABLE = "jobs_legacy_unclaimed"


def init_db() -> None:
    profile.init_db()
    settings.ensure_dirs()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
        if cols and "user_id" not in cols:
            # Single-user-era table: ownership unknown. Quarantine, never default to user 1.
            conn.execute(f"ALTER TABLE jobs RENAME TO {LEGACY_TABLE}")
            cols = set()
        conn.execute(
            "CREATE TABLE IF NOT EXISTS jobs ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "user_id INTEGER NOT NULL, "
            "title TEXT NOT NULL, "
            "company TEXT NOT NULL, "
            "raw_jd TEXT NOT NULL, "
            "requirements TEXT NOT NULL, "
            "answers TEXT NOT NULL, "
            "fit INTEGER NOT NULL, "
            "units TEXT NOT NULL DEFAULT '[]')"
        )
        if cols and "units" not in cols:
            conn.execute("ALTER TABLE jobs ADD COLUMN units TEXT NOT NULL DEFAULT '[]'")
        conn.commit()


def count_legacy_jobs() -> int:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (LEGACY_TABLE,)).fetchone():
            return 0
        return conn.execute(f"SELECT COUNT(*) FROM {LEGACY_TABLE}").fetchone()[0]


def claim_legacy_jobs(user_id: int) -> int:
    """Explicit, local-operator action: assign quarantined legacy jobs to one user.

    Never called by any route. Returns the number of jobs claimed.
    """
    init_db()
    with closing(sqlite3.connect(profile.db_path(), timeout=10)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (LEGACY_TABLE,)).fetchone():
                conn.rollback()
                return 0
            lcols = {r[1] for r in conn.execute(f"PRAGMA table_info({LEGACY_TABLE})")}
            units = "units" if "units" in lcols else "'[]'"
            cur = conn.execute(
                "INSERT INTO jobs (user_id,title,company,raw_jd,requirements,answers,fit,units) "
                f"SELECT ?,title,company,raw_jd,requirements,answers,fit,{units} FROM {LEGACY_TABLE} ORDER BY id",
                (user_id,),
            )
            n = cur.rowcount
            conn.execute(f"ALTER TABLE {LEGACY_TABLE} RENAME TO jobs_legacy_claimed")
            conn.commit()
            return n
        except BaseException:
            conn.rollback()
            raise


def _row_to_job(row: tuple) -> Job:
    return Job(
        id=row[0],
        title=row[1],
        company=row[2],
        raw_jd=row[3],
        requirements=_REQS.validate_json(row[4]),
        answers=Answers.model_validate_json(row[5]),
        fit=row[6],
        units=_UNITS.validate_json(row[7]),
    )


def create_job(jd_text: str, title: str = "", company: str = "", user_id: int = 1) -> Job:
    init_db()
    reqs = ingest.extract_requirements(jd_text)
    prof = profile.load_profile(user_id) or profile.Profile()
    answers = scoring.score_fit(prof, reqs)
    fit = scoring.fit_percent(answers, reqs)
    with closing(sqlite3.connect(profile.db_path())) as conn:
        cursor = conn.execute(
            "INSERT INTO jobs (user_id, title, company, raw_jd, requirements, answers, fit, units) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, '[]')",
            (
                user_id,
                title,
                company,
                jd_text,
                _REQS.dump_json(reqs).decode(),
                answers.model_dump_json(),
                fit,
            ),
        )
        conn.commit()
        job_id = cursor.lastrowid
    return Job(
        id=job_id,
        title=title,
        company=company,
        raw_jd=jd_text,
        requirements=reqs,
        answers=answers,
        fit=fit,
    )


def list_jobs(user_id: int = 1) -> list[Job]:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        rows = conn.execute(_SELECT + " WHERE user_id = ? ORDER BY id", (user_id,)).fetchall()
    return [_row_to_job(row) for row in rows]


def get_job(job_id: int, user_id: int = 1) -> Job | None:
    """Fetch a job only if it belongs to this user (cross-user access returns None)."""
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            _SELECT + " WHERE id = ? AND user_id = ?", (job_id, user_id)
        ).fetchone()
    if row is None:
        return None
    return _row_to_job(row)


def save_units(job_id: int, units: list[Unit], user_id: int = 1) -> Job | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        cursor = conn.execute(
            "UPDATE jobs SET units = ? WHERE id = ? AND user_id = ?",
            (_UNITS.dump_json(units).decode(), job_id, user_id),
        )
        conn.commit()
        updated = cursor.rowcount
    if updated == 0:
        return None
    return get_job(job_id, user_id)


def all_scored(user_id: int = 1) -> list[tuple[list[Requirement], Answers]]:
    return [(j.requirements, j.answers) for j in list_jobs(user_id)]
