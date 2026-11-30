"""Legacy single-user tables are quarantined, not assigned to user 1; Fernet key custody. Temp data_dir only."""
import os
import sqlite3
import threading
from contextlib import closing

import pytest
from cryptography.fernet import Fernet

from forge_resume import jobs, profile, usersettings
from forge_resume.config import settings
from forge_resume.scoring import Answers


def _db():
    settings.ensure_dirs()
    return closing(sqlite3.connect(profile.db_path()))


_ANS = Answers(requirements=[], work=0, education=0, seniority_fit="match", location_fit="yes").model_dump_json()


def _seed_legacy():
    with _db() as c:
        c.execute("CREATE TABLE profiles (data TEXT NOT NULL)")
        c.execute("INSERT INTO profiles VALUES ('{\"skills\":[\"legacy\"]}')")
        c.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, company TEXT NOT NULL,"
                  " raw_jd TEXT NOT NULL, requirements TEXT NOT NULL, answers TEXT NOT NULL, fit INTEGER NOT NULL)")
        c.execute("INSERT INTO jobs (title,company,raw_jd,requirements,answers,fit) VALUES "
                  "('T','C','jd','[]',?,50)", (_ANS,))
        c.commit()


def test_legacy_jobs_and_profile_invisible_to_every_user():
    _seed_legacy()
    for uid in (1, 2):
        assert jobs.list_jobs(uid) == []
        assert jobs.get_job(1, uid) is None
        assert profile.load_profile(uid) is None
    assert jobs.count_legacy_jobs() == 1 and profile.has_legacy_profile()
    with _db() as c:  # data preserved, not dropped
        assert c.execute("SELECT COUNT(*) FROM jobs_legacy_unclaimed").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM profiles_legacy_unclaimed").fetchone()[0] == 1


def test_explicit_claim_assigns_to_one_user_only():
    _seed_legacy()
    assert jobs.claim_legacy_jobs(7) == 1
    assert profile.claim_legacy_profile(7) is True
    assert [j.title for j in jobs.list_jobs(7)] == ["T"]
    assert profile.load_profile(7).skills == ["legacy"]
    assert jobs.list_jobs(1) == [] and profile.load_profile(1) is None
    assert jobs.claim_legacy_jobs(8) == 0 and profile.claim_legacy_profile(8) is False


def test_fresh_jobs_schema_has_no_default_owner():
    jobs.init_db()
    with _db() as c:
        row = [r for r in c.execute("PRAGMA table_info(jobs)") if r[1] == "user_id"][0]
        assert row[3] == 1 and row[4] is None  # NOT NULL, no DEFAULT


def test_fernet_file_created_once_and_private(monkeypatch):
    monkeypatch.delenv("FORGE_FERNET_KEY", raising=False)
    usersettings.set_api_key(1, "sk-a")
    path = settings.data_dir / "fernet.key"
    first = path.read_bytes()
    usersettings.set_api_key(2, "sk-b")
    assert path.read_bytes() == first
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0


def test_fernet_concurrent_first_use_single_key(monkeypatch):
    monkeypatch.delenv("FORGE_FERNET_KEY", raising=False)
    usersettings.init_db()
    keys = []
    ts = [threading.Thread(target=lambda: keys.append(usersettings._fernet())) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    token = keys[0].encrypt(b"x")
    assert all(k.decrypt(token) == b"x" for k in keys)


def test_env_key_takes_precedence_and_writes_no_key_file(monkeypatch):
    monkeypatch.setenv("FORGE_FERNET_KEY", Fernet.generate_key().decode())
    usersettings.set_api_key(1, "sk-env")
    assert usersettings.get_api_key(1) == "sk-env"
    assert not (settings.data_dir / "fernet.key").exists()


def test_missing_key_file_with_existing_ciphertext_is_not_regenerated(monkeypatch):
    monkeypatch.delenv("FORGE_FERNET_KEY", raising=False)
    usersettings.set_api_key(1, "sk-a")
    (settings.data_dir / "fernet.key").unlink()
    with pytest.raises(RuntimeError, match="encryption key missing"):
        usersettings.get_api_key(1)
    assert not (settings.data_dir / "fernet.key").exists()


def test_wrong_key_returns_none_not_500(monkeypatch):
    monkeypatch.delenv("FORGE_FERNET_KEY", raising=False)
    usersettings.set_api_key(1, "sk-a")
    monkeypatch.setenv("FORGE_FERNET_KEY", Fernet.generate_key().decode())
    assert usersettings.get_api_key(1) is None


def test_key_file_secret_is_used_and_no_data_key_written(monkeypatch, tmp_path):
    import base64
    monkeypatch.delenv("FORGE_FERNET_KEY", raising=False)
    f = tmp_path / "forge-master-key"
    f.write_text(base64.b64encode(os.urandom(32)).decode())  # standard base64, as DEPLOY doc generates
    monkeypatch.setenv("FORGE_FERNET_KEY_FILE", str(f))
    usersettings.set_api_key(1, "sk-file")
    assert usersettings.get_api_key(1) == "sk-file"
    assert not (settings.data_dir / "fernet.key").exists()


@pytest.mark.parametrize("content", [None, "", "not-base64!!", "QUJD"])
def test_key_file_fail_closed_never_falls_back_or_writes(monkeypatch, tmp_path, content):
    monkeypatch.delenv("FORGE_FERNET_KEY", raising=False)
    f = tmp_path / "k"
    if content is not None:
        f.write_text(content)
    monkeypatch.setenv("FORGE_FERNET_KEY_FILE", str(f))
    with pytest.raises(RuntimeError):
        usersettings.set_api_key(1, "sk-x")
    assert not (settings.data_dir / "fernet.key").exists()
    assert usersettings.get_settings(1)["has_key"] is False


def test_require_secret_key_disables_dev_fallback(monkeypatch):
    monkeypatch.delenv("FORGE_FERNET_KEY", raising=False)
    monkeypatch.delenv("FORGE_FERNET_KEY_FILE", raising=False)
    monkeypatch.setenv("FORGE_REQUIRE_SECRET_KEY", "true")
    with pytest.raises(RuntimeError):
        usersettings.set_api_key(1, "sk-x")
    assert not (settings.data_dir / "fernet.key").exists()
