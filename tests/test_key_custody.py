"""Externally held Fernet key: local status, startup checks and key-verified restore (offline)."""
import base64
import json
import os

import pytest
from cryptography.fernet import Fernet

from forge_resume import usersettings, workspace_ops as ops, workspace_worker
from forge_resume.config import settings
from forge_resume.workspace_store import DomainError

@pytest.fixture(autouse=True)
def _no_key_env(monkeypatch):
    for name in ("FORGE_FERNET_KEY", "FORGE_FERNET_KEY_FILE", "FORGE_REQUIRE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


def _secret_file(tmp_path, content=None, name="forge-master-key"):
    path = tmp_path / name
    path.write_text(content if content is not None else base64.b64encode(os.urandom(32)).decode())
    return path


def _use_file(monkeypatch, path, required=True):
    monkeypatch.setenv("FORGE_FERNET_KEY_FILE", str(path))
    if required:
        monkeypatch.setenv("FORGE_REQUIRE_SECRET_KEY", "true")


def _material(path):
    return path.read_text().strip()


# --- status reflects the configured key, not a hardcoded mount ----------------------------

def test_local_fallback_outside_containers_is_unchanged():
    assert ops.startup_key_ok()
    usersettings.set_api_key(1, "sk-local")
    assert usersettings.get_api_key(1) == "sk-local"
    custody = ops.key_custody()
    assert custody["source"] == "data_dir" and custody["startup_ok"] and custody["external_key_valid"] is False
    assert "encrypted_api_keys_without_external_key" in custody["blockers"]


def test_external_file_status_ok_and_writes_no_data_key(monkeypatch, tmp_path):
    secret = _secret_file(tmp_path)
    _use_file(monkeypatch, secret)
    usersettings.set_api_key(1, "sk-file")
    custody = ops.key_custody()
    assert custody["source"] == "file" and custody["external_key_valid"] and custody["startup_ok"]
    assert custody["blockers"] == [] and custody["undecryptable_api_keys"] == 0
    assert not (settings.data_dir / "fernet.key").exists()
    assert _material(secret) not in json.dumps(custody)
    assert ops.operations(1)["backup"]["state"] == "never"


@pytest.mark.parametrize("content, error", [
    (None, "key_file_unreadable"), ("", "key_file_empty"), ("not-base64!!", "key_invalid"), ("QUJD", "key_invalid"),
])
def test_missing_or_malformed_secret_fails_closed(monkeypatch, tmp_path, capsys, content, error):
    path = tmp_path / "absent" if content is None else _secret_file(tmp_path, content)
    _use_file(monkeypatch, path)
    custody = ops.key_custody()
    assert custody["error"] == error and "external_key_unavailable" in custody["blockers"]
    assert not custody["startup_ok"]
    assert workspace_worker.main(["check-key"]) == 3
    assert workspace_worker.main(["run"]) == 3
    assert not (settings.data_dir / "fernet.key").exists()


def test_required_without_configured_key_refuses_start_even_with_data_key(monkeypatch, capsys):
    usersettings.set_api_key(1, "sk-local")
    monkeypatch.setenv("FORGE_REQUIRE_SECRET_KEY", "true")
    custody = ops.key_custody()
    assert custody["error"] == "required_external_key_not_configured" and not custody["startup_ok"]
    assert workspace_worker.main(["check-key"]) == 3
    with pytest.raises(RuntimeError):
        usersettings.get_api_key(1)


def test_wrong_external_key_is_detected_and_blocks_start(monkeypatch, tmp_path, capsys):
    usersettings.set_api_key(1, "sk-legacy")
    _use_file(monkeypatch, _secret_file(tmp_path))
    custody = ops.key_custody()
    assert custody["undecryptable_api_keys"] == 1 and not custody["startup_ok"]
    assert "configured_key_does_not_decrypt_api_keys" in custody["blockers"]
    assert workspace_worker.main(["check-key"]) == 3
    assert "sk-legacy" not in capsys.readouterr().err
    assert usersettings.get_api_key(1) is None


def test_migrating_legacy_data_key_into_the_secret_file_keeps_stored_keys(monkeypatch, tmp_path, capsys):
    usersettings.set_api_key(1, "sk-legacy")
    legacy = settings.data_dir / "fernet.key"
    secret = _secret_file(tmp_path, legacy.read_text())
    _use_file(monkeypatch, secret)
    assert usersettings.get_api_key(1) == "sk-legacy"
    custody = ops.key_custody()
    assert custody["startup_ok"] and custody["blockers"] == [] and "legacy_key_in_data_dir" in custody["warnings"]
    assert workspace_worker.main(["check-key"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["source"] == "file" and _material(secret) not in out
    legacy.unlink()
    assert ops.key_custody()["warnings"] == ["encrypted_api_keys_not_restorable_from_backup_alone"]


def test_key_status_is_read_only(monkeypatch, tmp_path):
    status = usersettings.key_status()
    assert status["usable"] and status["source"] == "none"
    assert not (settings.data_dir / "fernet.key").exists() and not (settings.data_dir / "forge.db").exists()


# --- backup restore with the separately held key -------------------------------------------

def _backup_with_key(monkeypatch, tmp_path):
    secret = _secret_file(tmp_path, name="held-key")
    _use_file(monkeypatch, secret)
    usersettings.set_api_key(1, "sk-backed-up")
    return secret, ops.create_backup()["archive"]


def test_restore_with_verified_external_key(monkeypatch, tmp_path):
    secret, archive = _backup_with_key(monkeypatch, tmp_path)
    report = ops.validate_backup(archive, verify_key=True)
    assert report["valid"] and report["restore_completeness"] == "incomplete_encrypted_keys_without_key"
    assert report["key_verification"] == {"verified": True, "encrypted_api_keys": 1,
                                          "undecryptable_api_keys": 0, "error": None}
    with pytest.raises(DomainError) as err:
        ops.restore_backup(archive, tmp_path / "r0")
    assert err.value.detail == "restore_incomplete_keys_missing"
    result = ops.restore_backup(archive, tmp_path / "r1", verify_key=True)
    assert result["key_verification"]["verified"] and not (tmp_path / "r1" / "fernet.key").exists()
    assert _material(secret) not in json.dumps(result)


def test_restore_refuses_wrong_or_absent_external_key(monkeypatch, tmp_path):
    _, archive = _backup_with_key(monkeypatch, tmp_path)
    monkeypatch.setenv("FORGE_FERNET_KEY_FILE", str(_secret_file(tmp_path, name="other-key")))
    report = ops.validate_backup(archive, verify_key=True)
    assert report["valid"] and report["key_verification"]["verified"] is False
    with pytest.raises(DomainError) as err:
        ops.restore_backup(archive, tmp_path / "r1", verify_key=True)
    assert err.value.detail == "restore_external_key_does_not_decrypt_api_keys"
    assert not (tmp_path / "r1").exists()
    accepted = ops.restore_backup(archive, tmp_path / "r2", accept_missing_keys=True, verify_key=True)
    assert accepted["key_verification"]["undecryptable_api_keys"] == 1
    monkeypatch.delenv("FORGE_FERNET_KEY_FILE")
    monkeypatch.delenv("FORGE_REQUIRE_SECRET_KEY")
    (settings.data_dir / "fernet.key").write_bytes(Fernet.generate_key())
    verification = ops.validate_backup(archive, verify_key=True)["key_verification"]
    assert verification["verified"] is False and verification["error"] == "external_key_not_configured"


def test_validate_cli_verify_key_exit_codes(monkeypatch, tmp_path, capsys):
    _, archive = _backup_with_key(monkeypatch, tmp_path)
    assert workspace_worker.main(["validate-backup", archive, "--verify-key"]) == 0
    assert json.loads(capsys.readouterr().out)["key_verification"]["verified"] is True
    assert workspace_worker.main(["validate-backup", archive]) == 0
    monkeypatch.setenv("FORGE_FERNET_KEY_FILE", str(_secret_file(tmp_path, name="other-key")))
    assert workspace_worker.main(["validate-backup", archive, "--verify-key"]) == 1
    capsys.readouterr()
    assert workspace_worker.main(["restore", archive, "--target", str(tmp_path / "t"), "--verify-key"]) == 2
    assert not (tmp_path / "t").exists()


def test_keyless_backup_needs_no_key_for_verification(tmp_path):
    archive = ops.create_backup()["archive"]
    report = ops.validate_backup(archive, verify_key=True)
    assert report["valid"] and report["key_verification"]["verified"] is True


def test_tampered_forge_db_is_not_reported_key_verified(monkeypatch, tmp_path):
    import zipfile
    _, archive = _backup_with_key(monkeypatch, tmp_path)
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(bad, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            dst.writestr(name, data + b"x" if name == "forge.db" else data)
    report = ops.validate_backup(bad, verify_key=True)
    assert not report["valid"] and report["key_verification"] is None
