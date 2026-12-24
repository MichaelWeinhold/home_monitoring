from pathlib import Path

import pytest

from home_platform.addons import known
from home_platform.registry import ARCHIVIST, CHECKOUT, JOURNAL, Unit

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
SHIPPED_SERVICES = tuple(
    unit for unit in known().units if unit.shipped and unit.name.endswith(".service")
)
SHARED_USER = {"journal-archive.service", "journal-snapshot.service"}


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


def test_every_unit_user_is_its_own_but_the_two_journal_units_share_one() -> None:
    users = [unit.user for unit in known().units if unit.user and unit.name not in SHARED_USER]

    assert len(users) == len(set(users))
    assert {unit.user for unit in known().units if unit.name in SHARED_USER} == {ARCHIVIST}
    assert ARCHIVIST not in users


def test_no_shipped_service_runs_as_root() -> None:
    assert [unit.name for unit in SHIPPED_SERVICES if unit.user is None] == []


def test_no_service_runs_in_the_checkout_group() -> None:
    for unit in SHIPPED_SERVICES:
        assert unit.group != CHECKOUT, unit.name


@pytest.mark.parametrize("name", sorted(SHARED_USER))
def test_a_journal_unit_holds_root_only_in_fixed_journalctl_lines(name: str) -> None:
    lines = (DEPLOY / name).read_text(encoding="utf-8").splitlines()
    privileged = [line for line in lines if "=+" in line or "=!" in line]

    assert privileged
    for line in privileged:
        key, _, command = line.partition("=")
        assert key in {"ExecStartPre", "ExecStop"}, line
        assert command in {"+/usr/bin/journalctl --sync", "+/usr/bin/journalctl --rotate"}, line
    assert not any(line.startswith("ReadWritePaths=") and "/run/" in line for line in lines)


def test_the_archive_stops_by_recording_syncing_rotating_and_copying_in_that_order() -> None:
    stops = [
        line.removeprefix("ExecStop=")
        for line in (DEPLOY / "journal-archive.service").read_text(encoding="utf-8").splitlines()
        if line.startswith("ExecStop=")
    ]

    assert stops == [
        "__ROOT__/.venv/bin/journal-archive shutdown",
        "+/usr/bin/journalctl --sync",
        "+/usr/bin/journalctl --rotate",
        "__ROOT__/.venv/bin/journal-archive run",
    ]


def test_the_snapshot_syncs_as_root_before_it_copies() -> None:
    lines = (DEPLOY / "journal-snapshot.service").read_text(encoding="utf-8").splitlines()

    assert lines.index("ExecStartPre=+/usr/bin/journalctl --sync") < lines.index(
        "ExecStart=__ROOT__/.venv/bin/journal-archive snapshot"
    )


def test_a_group_joined_is_another_units_or_the_journal() -> None:
    owners = {unit.user for unit in known().units if unit.state and unit.user}

    for unit in known().units:
        for group in unit.groups:
            assert group == JOURNAL or group in owners, (unit.name, group)
            assert group != unit.user, unit.name


def test_the_agents_state_is_shared_with_no_other_unit() -> None:
    assert all("briefing" not in unit.groups for unit in known().units)
