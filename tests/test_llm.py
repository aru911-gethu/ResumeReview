"""Stage 1 LLM wrapper: JSON parsing and the API-key guard. Offline, fake client, no network."""

from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from forge_resume import llm
from forge_resume.config import settings


class _Out(BaseModel):
    a: int


def test_call_json_parses_fenced_json(monkeypatch):
    block = SimpleNamespace(text='```json {"a": 1}```')
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[block])

    fake = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(llm, "_client", lambda: fake)

    assert llm.call_json("sys", "user", _Out) == _Out(a=1)
    assert calls[0]["model"] == settings.llm_model
    assert "JSON" in calls[0]["system"]


def test_call_json_requires_api_key(monkeypatch):
    def unreachable():
        raise AssertionError("client must not be built without a key")

    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(llm, "_client", unreachable)

    with pytest.raises(RuntimeError):
        llm.call_json("s", "u", _Out)
