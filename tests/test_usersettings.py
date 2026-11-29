"""Per-user settings: encrypted API key, backend choice, isolation (offline, temp data_dir)."""

import sqlite3
from contextlib import closing

import pytest

from forge_resume import profile, usersettings
from forge_resume.config import settings


def _raw(user_id):
    with closing(sqlite3.connect(profile.db_path())) as conn:
        row = conn.execute(
            "SELECT api_key_enc FROM user_settings WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row[0] if row else None


def test_api_key_round_trip_is_encrypted_at_rest():
    usersettings.set_api_key(1, "sk-ant-secret")
    assert usersettings.get_api_key(1) == "sk-ant-secret"
    raw = _raw(1)
    assert isinstance(raw, str)
    assert raw
    assert raw != "sk-ant-secret"
    assert "sk-ant-secret" not in raw


def test_get_api_key_none_for_unknown_and_after_clear():
    assert usersettings.get_api_key(99) is None
    usersettings.set_api_key(1, "sk-ant-secret")
    usersettings.clear_api_key(1)
    assert usersettings.get_api_key(1) is None
    assert usersettings.get_settings(1)["has_key"] is False


def test_backend_default_set_and_invalid():
    assert usersettings.get_backend(1) == "api"
    usersettings.set_backend(1, "subscription")
    assert usersettings.get_backend(1) == "subscription"
    with pytest.raises(ValueError):
        usersettings.set_backend(1, "bogus")
    assert usersettings.get_backend(1) == "subscription"


def test_set_api_key_keeps_backend_and_set_backend_keeps_key():
    usersettings.set_backend(1, "subscription")
    usersettings.set_api_key(1, "sk-ant-secret")
    assert usersettings.get_backend(1) == "subscription"
    usersettings.set_backend(1, "api")
    assert usersettings.get_api_key(1) == "sk-ant-secret"


def test_get_settings_has_key_flag():
    assert usersettings.get_settings(1) == {"backend": "api", "has_key": False}
    usersettings.set_api_key(1, "k")
    assert usersettings.get_settings(1) == {"backend": "api", "has_key": True}


def test_fernet_key_file_created_and_reused():
    usersettings.set_api_key(1, "sk-ant-secret")
    key_path = settings.data_dir / "fernet.key"
    assert key_path.exists()
    before = key_path.read_bytes()
    usersettings.set_api_key(1, "sk-ant-other")
    assert usersettings.get_api_key(1) == "sk-ant-other"
    assert key_path.read_bytes() == before


def test_keys_are_isolated_per_user():
    usersettings.set_api_key(1, "key-one")
    assert usersettings.get_api_key(2) is None
    assert usersettings.get_settings(2) == {"backend": "api", "has_key": False}
    usersettings.set_api_key(2, "key-two")
    assert usersettings.get_api_key(1) == "key-one"
    assert usersettings.get_api_key(2) == "key-two"
