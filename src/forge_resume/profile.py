"""Career facts model + SQLite store. The DB lives at settings.data_dir/'forge.db'; the path is
read at call time so tests can redirect it.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, Field

from forge_resume.config import settings


class Basics(BaseModel):
    name: str = ""
    email: str = ""
    headline: str = ""


class Experience(BaseModel):
    role: str
    company: str
    start_date: str = ""  # e.g. "2021-03"
    end_date: str = ""  # "" means ongoing; or e.g. "Present"
    bullets: list[str] = Field(default_factory=list)


class Project(BaseModel):
    name: str
    description: str = ""
    bullets: list[str] = Field(default_factory=list)


class Profile(BaseModel):
    basics: Basics = Field(default_factory=Basics)
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)  # free-form facts


def db_path() -> Path:
    return settings.data_dir / "forge.db"


def init_db() -> None:
    settings.ensure_dirs()
    with closing(sqlite3.connect(db_path())) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS profile "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL)"
        )
        conn.commit()


def save_profile(profile: Profile) -> None:
    init_db()
    with closing(sqlite3.connect(db_path())) as conn:
        conn.execute(
            "INSERT INTO profile (id, data) VALUES (1, ?) "
            "ON CONFLICT(id) DO UPDATE SET data = excluded.data",
            (profile.model_dump_json(),),
        )
        conn.commit()


def load_profile() -> Profile | None:
    init_db()
    with closing(sqlite3.connect(db_path())) as conn:
        row = conn.execute("SELECT data FROM profile WHERE id = 1").fetchone()
    if row is None:
        return None
    return Profile.model_validate_json(row[0])
