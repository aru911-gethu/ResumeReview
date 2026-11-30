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


LEGACY_TABLE = "profiles_legacy_unclaimed"


def init_db() -> None:
    settings.ensure_dirs()
    with closing(sqlite3.connect(db_path())) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(profiles)")}
        if cols and "user_id" not in cols:
            # Single-user-era table: ownership is unknown, so never assign it to user 1.
            # Quarantine it unread; claim_legacy_profile() is the only way back in.
            conn.execute(f"ALTER TABLE profiles RENAME TO {LEGACY_TABLE}")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS profiles "
            "(user_id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
        )
        conn.commit()


def has_legacy_profile() -> bool:
    init_db()
    with closing(sqlite3.connect(db_path())) as conn:
        return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (LEGACY_TABLE,)).fetchone())


def claim_legacy_profile(user_id: int) -> bool:
    """Explicit, local-operator action: assign the quarantined legacy profile to one user.

    Never called by any route. Refuses if that user already has a profile. Returns True if claimed.
    """
    init_db()
    with closing(sqlite3.connect(db_path(), timeout=10)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (LEGACY_TABLE,)).fetchone():
                conn.rollback()
                return False
            if conn.execute("SELECT 1 FROM profiles WHERE user_id=?", (user_id,)).fetchone():
                conn.rollback()
                return False
            row = conn.execute(f"SELECT data FROM {LEGACY_TABLE} LIMIT 1").fetchone()
            if row is None:
                conn.rollback()
                return False
            conn.execute("INSERT INTO profiles (user_id, data) VALUES (?, ?)", (user_id, row[0]))
            conn.execute(f"ALTER TABLE {LEGACY_TABLE} RENAME TO profiles_legacy_claimed")
            conn.commit()
            return True
        except BaseException:
            conn.rollback()
            raise


def save_profile(profile: Profile, user_id: int = 1) -> None:
    init_db()
    with closing(sqlite3.connect(db_path())) as conn:
        conn.execute(
            "INSERT INTO profiles (user_id, data) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data",
            (user_id, profile.model_dump_json()),
        )
        conn.commit()


def load_profile(user_id: int = 1) -> Profile | None:
    init_db()
    with closing(sqlite3.connect(db_path())) as conn:
        row = conn.execute("SELECT data FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return None
    return Profile.model_validate_json(row[0])
