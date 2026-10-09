from pathlib import Path

from home_platform.journal.records import UNITS as JOURNALED
from home_platform.notify.settings import SERVICE as NOTIFIER
from home_platform.registry import UNITS, Control
from home_platform.ui.server import SERVICE

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
TARGET = DEPLOY / "home-monitoring.target"


def wanted_by_target() -> set[str]:
    return {
        path.name
        for path in DEPLOY.iterdir()
        if f"WantedBy={TARGET.name}" in path.read_text(encoding="utf-8").splitlines()
    }


def test_every_unit_is_registered_once() -> None:
    names = [unit.name for unit in UNITS]

    assert len(names) == len(set(names))


def test_the_shipped_units_are_exactly_the_unit_files_in_the_deploy_directory() -> None:
    shipped = {unit.name for unit in UNITS if unit.shipped}
    files = {path.name for path in DEPLOY.iterdir() if path.suffix in (".service", ".timer")}

    assert shipped == files


def test_every_controllable_unit_is_in_the_target_and_the_target_holds_only_shipped_ones() -> None:
    controllable = {unit.name for unit in UNITS if unit.control is not Control.WATCH}
    shipped = {unit.name for unit in UNITS if unit.shipped}

    assert controllable <= wanted_by_target() <= shipped


def test_a_unit_the_repository_does_not_ship_is_only_ever_watched() -> None:
    assert all(unit.control is Control.WATCH for unit in UNITS if not unit.shipped)


def test_each_service_on_the_bus_is_registered_under_the_name_it_announces() -> None:
    assert [unit.bus for unit in UNITS if unit.name == "platform-ui.service"] == [SERVICE]
    assert [unit.bus for unit in UNITS if unit.name == "platform-notifier.service"] == [NOTIFIER]


def test_the_log_view_shows_the_shipped_services_in_registry_order() -> None:
    assert (
        tuple(unit.name for unit in UNITS if unit.shipped and unit.name.endswith(".service"))
        == JOURNALED
    )
