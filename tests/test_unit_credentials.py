import re
from collections import Counter
from pathlib import Path

import pytest

from briefing_agent.config import CREDENTIALS as AGENT
from briefing_agent.config import UNIT as AGENT_UNIT
from briefing_agent.config import Secrets
from home_platform.bus.settings import CREDENTIALS as BROKER
from home_platform.metrics.sampler import UNIT as METRICS_UNIT
from home_platform.notify.settings import CREDENTIALS as NOTIFIER
from home_platform.notify.settings import UNIT as NOTIFIER_UNIT
from home_platform.registry import BY_NAME, SHARED, UNITS, Unit
from home_platform.sentinel.watch import UNIT as SENTINEL_UNIT
from home_platform.ui.server import UNIT as UI_UNIT
from home_platform.updates.state import UNIT as UPDATES_UNIT

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NOT_YET_MIGRATED = frozenset(
    {
        "briefing-agent.service",
        "platform-ui.service",
        "platform-notifier.service",
        "platform-sentinel.service",
        "platform-metrics.service",
        "platform-updates.service",
    }
)
SHIPPED_SERVICES = tuple(unit for unit in UNITS if unit.shipped and unit.name.endswith(".service"))


def directives(path: Path, key: str) -> list[str]:
    prefix = f"{key}="
    return [
        line.removeprefix(prefix).strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith(prefix)
    ]


@pytest.mark.parametrize("unit", SHIPPED_SERVICES, ids=lambda unit: unit.name)
def test_a_unit_file_loads_exactly_the_credentials_the_registry_declares(unit: Unit) -> None:
    if unit.name in NOT_YET_MIGRATED:
        pytest.skip("still reads .env until the Pi moves to /etc/credstore")
    path = DEPLOY / unit.name

    assert directives(path, "EnvironmentFile") == []
    assert sorted(directives(path, "LoadCredential")) == sorted(
        credential.grant for credential in unit.credentials
    )


@pytest.mark.parametrize("name", sorted(NOT_YET_MIGRATED))
def test_a_unit_is_skipped_only_while_it_still_reads_the_env_file(name: str) -> None:
    path = DEPLOY / name

    assert directives(path, "LoadCredential") == []
    assert "--env-file" in " ".join(directives(path, "ExecStart"))


def test_every_credential_name_and_store_name_is_a_plain_slug() -> None:
    for unit in UNITS:
        for credential in unit.credentials:
            owner, _, name = credential.store.partition(".")
            assert NAME.match(credential.name), credential
            assert NAME.match(owner) and NAME.match(name), credential


def test_a_unit_declares_each_credential_once() -> None:
    for unit in UNITS:
        names = [credential.name for credential in unit.credentials]
        assert len(names) == len(set(names)), unit.name


def test_a_store_name_granted_to_more_than_one_unit_is_a_platform_one() -> None:
    granted = Counter(credential.store for unit in UNITS for credential in unit.credentials)

    assert {store for store, count in granted.items() if count > 1} == {
        store for store in granted if store.startswith(f"{SHARED}.")
    }


def test_a_store_name_means_the_same_credential_wherever_it_is_granted() -> None:
    seen: dict[str, tuple[str, bool]] = {}
    for unit in UNITS:
        for credential in unit.credentials:
            shape = (credential.name, credential.required)
            assert seen.setdefault(credential.store, shape) == shape, credential


@pytest.mark.parametrize(
    ("unit", "names"),
    [
        (AGENT_UNIT, AGENT),
        (NOTIFIER_UNIT, (*NOTIFIER, *BROKER)),
        (UI_UNIT, tuple(BROKER)),
        (SENTINEL_UNIT, tuple(BROKER)),
        (METRICS_UNIT, tuple(BROKER)),
        (UPDATES_UNIT, tuple(BROKER)),
    ],
)
def test_each_loader_asks_for_exactly_what_its_unit_declares(
    unit: str, names: tuple[str, ...]
) -> None:
    assert sorted(names) == sorted(credential.name for credential in BY_NAME[unit].credentials)


def test_every_agent_credential_is_a_field_of_its_secrets() -> None:
    assert {name.replace("-", "_") for name in AGENT} <= Secrets.model_fields.keys()
