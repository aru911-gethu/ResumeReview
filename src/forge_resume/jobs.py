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


def init_db() -> None:
    profile.init_db()
    settings.ensure_dirs()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS jobs ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "title TEXT NOT NULL, "
            "company TEXT NOT NULL, "
            "raw_jd TEXT NOT NULL, "
            "requirements TEXT NOT NULL, "
            "answers TEXT NOT NULL, "
            "fit INTEGER NOT NULL, "
            "units TEXT NOT NULL DEFAULT '[]')"
        )
        conn.commit()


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


def create_job(jd_text: str, title: str = "", company: str = "") -> Job:
    init_db()
    reqs = ingest.extract_requirements(jd_text)
    prof = profile.load_profile() or profile.Profile()
    answers = scoring.score_fit(prof, reqs)
    fit = scoring.fit_percent(answers, reqs)
    with closing(sqlite3.connect(profile.db_path())) as conn:
        cursor = conn.execute(
            "INSERT INTO jobs (title, company, raw_jd, requirements, answers, fit, units) "
            "VALUES (?, ?, ?, ?, ?, ?, '[]')",
            (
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


def list_jobs() -> list[Job]:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        rows = conn.execute(_SELECT + " ORDER BY id").fetchall()
    return [_row_to_job(row) for row in rows]


def get_job(job_id: int) -> Job | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(_SELECT + " WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    return _row_to_job(row)


def save_units(job_id: int, units: list[Unit]) -> Job | None:
    init_db()
    with closing(sqlite3.connect(profile.db_path())) as conn:
        cursor = conn.execute(
            "UPDATE jobs SET units = ? WHERE id = ?",
            (_UNITS.dump_json(units).decode(), job_id),
        )
        conn.commit()
        updated = cursor.rowcount
    if updated == 0:
        return None
    return get_job(job_id)


def all_scored() -> list[tuple[list[Requirement], Answers]]:
    return [(j.requirements, j.answers) for j in list_jobs()]
