from pathlib import Path

import pytest

from deployed import unit_files
from home_platform.addons import known
from home_platform.journal.records import units as journaled
from home_platform.metrics import sampler, store
from home_platform.notify import settings
from home_platform.registry import Control
from home_platform.sentinel import watch
from home_platform.ui import server
from home_platform.updates import state

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
TARGET = DEPLOY / "home-monitoring.target"


def wanted_by_target() -> set[str]:
    return {
        path.name
        for path in unit_files()
        if f"WantedBy={TARGET.name}" in path.read_text(encoding="utf-8").splitlines()
    }


def test_every_unit_is_registered_once() -> None:
    names = [unit.name for unit in known().units]

    assert len(names) == len(set(names))


def test_the_shipped_units_are_exactly_the_unit_files_in_the_deploy_directory() -> None:
    shipped = {unit.name for unit in known().units if unit.shipped}
    files = {path.name for path in unit_files() if path.suffix in (".service", ".timer")}

    assert shipped == files


def test_every_controllable_unit_is_in_the_target_and_the_target_holds_only_shipped_ones() -> None:
    controllable = {unit.name for unit in known().units if unit.control is not Control.WATCH}
    shipped = {unit.name for unit in known().units if unit.shipped}

    assert controllable <= wanted_by_target() <= shipped


def test_a_unit_the_repository_does_not_ship_is_only_ever_watched() -> None:
    assert all(unit.control is Control.WATCH for unit in known().units if not unit.shipped)


@pytest.mark.parametrize(
    ("unit", "service"),
    [
        (server.UNIT, server.SERVICE),
        (settings.UNIT, settings.SERVICE),
        (watch.UNIT, watch.SERVICE),
        (sampler.UNIT, store.SERVICE),
        (state.UNIT, state.SERVICE),
    ],
)
def test_each_service_on_the_bus_is_registered_under_the_name_it_announces(
    unit: str, service: str
) -> None:
    assert known().by_name[unit].bus == service


def test_every_unit_with_a_broker_password_has_a_bus_name_to_connect_as() -> None:
    for unit in known().units:
        if any(credential.name == "mqtt-password" for credential in unit.credentials):
            assert unit.bus is not None, unit.name


def test_the_log_view_shows_the_shipped_services_in_registry_order() -> None:
    assert (
        tuple(
            unit.name for unit in known().units if unit.shipped and unit.name.endswith(".service")
        )
        == journaled()
    )
