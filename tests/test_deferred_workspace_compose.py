"""Offline static checks for the deferred workspace Compose configuration."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SECRET = "/run/secrets/forge-master-key"


def _compose():
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((ROOT / "compose.yaml").read_text())


@pytest.mark.parametrize("service", ["web", "worker"])
def test_compose_app_services_read_mounted_secret_and_require_it(service):
    svc = _compose()["services"][service]
    assert svc["secrets"] == ["forge-master-key"]
    assert svc["environment"]["FORGE_FERNET_KEY_FILE"] == SECRET
    assert svc["environment"]["FORGE_REQUIRE_SECRET_KEY"] == "true"
    assert "FORGE_FERNET_KEY" not in svc["environment"]


def test_compose_web_checks_key_before_serving_and_requires_workspace_ui():
    compose = _compose()
    web = compose["services"]["web"]
    command = " ".join(web["command"])
    assert command.index("workspace_worker check-key &&") < command.index("exec forge serve")
    assert web["environment"]["FORGE_REQUIRE_WORKSPACE_UI"] == "true"
    assert "workspace_worker run" in " ".join(compose["services"]["worker"]["command"])
    assert "secrets" not in compose["services"]["renderer"]
    assert compose["secrets"]["forge-master-key"]["file"].startswith("${FORGE_SECRET_FILE:?")
