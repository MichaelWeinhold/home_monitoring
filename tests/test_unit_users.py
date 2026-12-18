from pathlib import Path

import pytest

from home_platform.registry import CHECKOUT, JOURNAL, UNITS, Unit

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
SHIPPED_SERVICES = tuple(unit for unit in UNITS if unit.shipped and unit.name.endswith(".service"))
ROOT_UNITS = {
    "pi-sleep.service",
    "pi-wifi.service",
    "journal-archive.service",
    "journal-snapshot.service",
}


def directives(unit: Unit, key: str) -> list[str]:
    prefix = f"{key}="
    return [
        line.removeprefix(prefix).strip()
        for line in (DEPLOY / unit.name).read_text(encoding="utf-8").splitlines()
        if line.startswith(prefix)
    ]


@pytest.mark.parametrize("unit", SHIPPED_SERVICES, ids=lambda unit: unit.name)
def test_a_unit_file_runs_as_the_user_and_group_the_registry_declares(unit: Unit) -> None:
    assert directives(unit, "User") == ([unit.user] if unit.user else [])
    assert directives(unit, "Group") == [unit.group]


@pytest.mark.parametrize("unit", SHIPPED_SERVICES, ids=lambda unit: unit.name)
def test_a_unit_file_owns_exactly_the_state_directory_the_registry_declares(unit: Unit) -> None:
    assert directives(unit, "StateDirectory") == ([unit.directory] if unit.state else [])
    assert directives(unit, "StateDirectoryMode") == (["0750"] if unit.state else [])
    for writable in " ".join(directives(unit, "ReadWritePaths")).split():
        assert not writable.startswith("/var/lib/"), writable


@pytest.mark.parametrize("unit", SHIPPED_SERVICES, ids=lambda unit: unit.name)
def test_a_unit_file_joins_exactly_the_groups_the_registry_declares(unit: Unit) -> None:
    joined = " ".join(directives(unit, "SupplementaryGroups")).split()

    assert joined == list(unit.groups)


def test_every_unit_user_is_its_own() -> None:
    users = [unit.user for unit in UNITS if unit.user]

    assert len(users) == len(set(users))
    assert {unit.name for unit in SHIPPED_SERVICES if unit.user is None} == ROOT_UNITS


def test_only_a_root_unit_runs_in_the_checkout_group() -> None:
    for unit in UNITS:
        assert (unit.group == CHECKOUT) == (unit.user is None), unit.name


def test_a_group_joined_is_another_units_or_the_journal() -> None:
    owners = {unit.user for unit in UNITS if unit.state and unit.user}

    for unit in UNITS:
        for group in unit.groups:
            assert group == JOURNAL or group in owners, (unit.name, group)
            assert group != unit.user, unit.name


def test_the_agents_state_is_shared_with_no_other_unit() -> None:
    assert all("briefing" not in unit.groups for unit in UNITS)
