"""Shared test setup: every test gets a temp data_dir so none reads the real data dir."""

import pytest

from forge_resume.config import settings


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
