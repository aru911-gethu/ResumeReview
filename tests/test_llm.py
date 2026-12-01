"""Stage 1 LLM wrapper: JSON parsing and the API-key guard. Offline, fake client, no network."""

from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from forge_resume import llm
from forge_resume.config import settings


@pytest.fixture(autouse=True)
def _mocked_egress_permission(monkeypatch):
    """Tests exercise fake SDK/CLI behavior; no live provider processing."""
    monkeypatch.setattr(llm, "_egress_permitted", lambda: True)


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


def test_subscription_backend_uses_cli(monkeypatch):
    def client_unreachable():
        raise AssertionError("SDK client must not be built for subscription")

    calls = []

    def fake_run(argv, **kw):
        calls.append((argv, kw))
        return SimpleNamespace(returncode=0, stdout='```json {"a": 2}```', stderr="")

    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(llm, "_client", client_unreachable)
    monkeypatch.setattr(llm.subprocess, "run", fake_run)

    try:
        llm.set_context("subscription", None)
        assert llm.call_json("SYSPROMPT", "USERTEXT", _Out) == _Out(a=2)
    finally:
        llm.clear_context()

    argv, kw = calls[0]
    assert "-p" in argv
    # The prompt goes through stdin, never argv: cmd.exe cuts a .cmd argument at its first newline.
    assert not any("SYSPROMPT" in a or "USERTEXT" in a for a in argv)
    prompt = kw["input"]
    assert "SYSPROMPT" in prompt and "USERTEXT" in prompt
    assert kw["timeout"] == 300 and kw["encoding"] == "utf-8"
    assert kw.get("capture_output") is True
    assert kw.get("text") is True


def test_subscription_nonzero_exit_raises(monkeypatch):
    def fake_run(argv, **kw):
        return SimpleNamespace(returncode=1, stdout="", stderr="secret")

    monkeypatch.setattr(llm.subprocess, "run", fake_run)

    try:
        llm.set_context("subscription", None)
        with pytest.raises(RuntimeError) as exc:
            llm.call_json("SYSPROMPT", "USERTEXT", _Out)
    finally:
        llm.clear_context()

    assert "SYSPROMPT" not in str(exc.value)
    assert "secret" not in str(exc.value)


def test_api_context_key_used(monkeypatch):
    block = SimpleNamespace(text='{"a": 3}')
    built = []

    def create(**kw):
        return SimpleNamespace(content=[block])

    fake = SimpleNamespace(messages=SimpleNamespace(create=create))

    def client():
        built.append(True)
        return fake

    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(llm, "_client", client)

    try:
        llm.set_context("api", "ctx-key")
        assert llm._effective_api_key() == "ctx-key"
        assert llm.call_json("s", "u", _Out) == _Out(a=3)
    finally:
        llm.clear_context()

    assert built


def test_cleared_context_requires_key(monkeypatch):
    def unreachable():
        raise AssertionError("client must not be built without a key")

    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(llm, "_client", unreachable)

    try:
        llm.set_context("api", "ctx-key")
        llm.clear_context()
        with pytest.raises(RuntimeError):
            llm.call_json("s", "u", _Out)
    finally:
        llm.clear_context()


def test_default_off_blocks_key_and_cli_before_any_external_action(monkeypatch):
    monkeypatch.setattr(llm, "_egress_permitted", lambda: False)
    monkeypatch.setattr(settings, "anthropic_api_key", "configured-but-not-authorized")
    monkeypatch.setattr(llm, "_client", lambda: (_ for _ in ()).throw(AssertionError("SDK reached")))
    monkeypatch.setattr(llm.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("CLI reached")))
    with pytest.raises(RuntimeError, match="blocked_egress_not_configured"):
        llm.call_json("s", "private data", _Out)
    try:
        llm.set_context("subscription", "configured-but-not-authorized")
        with pytest.raises(RuntimeError, match="blocked_egress_not_configured"):
            llm.call_json("s", "private data", _Out)
    finally:
        llm.clear_context()
