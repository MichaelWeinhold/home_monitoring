from pathlib import Path

import pytest

from deployed import unit_file
from home_platform.addons import known
from home_platform.registry import Unit

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
BROKER = DEPLOY / "mosquitto" / "hardening.conf"
SERVICES = tuple(unit for unit in known().units if unit.shipped and unit.name.endswith(".service"))
KEYS = (
    "ProtectKernelTunables",
    "ProtectKernelModules",
    "ProtectKernelLogs",
    "ProtectControlGroups",
    "ProtectClock",
    "ProtectHostname",
    "ProtectProc",
    "ProcSubset",
    "PrivateDevices",
    "PrivateUsers",
    "RestrictNamespaces",
    "RestrictRealtime",
    "RestrictSUIDSGID",
    "LockPersonality",
    "MemoryDenyWriteExecute",
    "RemoveIPC",
    "UMask",
    "SystemCallArchitectures",
    "SystemCallFilter",
    "SystemCallErrorNumber",
)
DEVICE_TREE = "the pi_hardware capability reads /proc/device-tree/model, which ProcSubset=pid hides"
HOST_PROC = "it reads host-wide /proc files, which ProcSubset=pid hides"
REFUSED: dict[str, dict[str, str]] = {
    unit.name: {"ProcSubset": DEVICE_TREE} for unit in SERVICES
} | {
    name: {"ProcSubset": HOST_PROC}
    for name in (
        "platform-ui.service",
        "platform-sentinel.service",
        "platform-metrics.service",
        "journal-archive.service",
        "journal-snapshot.service",
    )
}
READ_BY_GROUP = frozenset(
    {
        "platform-ui.service",
        "platform-metrics.service",
        "pi-sleep.service",
        "journal-archive.service",
        "journal-snapshot.service",
    }
)


def directives(path: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {key: [] for key in KEYS}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key in found:
            found[key].append(value.strip())
    return found


def expected(unit: Unit) -> dict[str, list[str]]:
    wanted = directives(BROKER)
    if unit.name in READ_BY_GROUP:
        wanted["UMask"] = ["0027"]
    for key in REFUSED.get(unit.name, {}):
        wanted[key] = []
    return wanted


def test_the_broker_sets_every_directive_the_units_are_held_to() -> None:
    assert [key for key, values in directives(BROKER).items() if not values] == []


@pytest.mark.parametrize("unit", SERVICES, ids=lambda unit: unit.name)
def test_a_unit_file_carries_the_brokers_sandbox_but_what_it_refuses(unit: Unit) -> None:
    assert directives(unit_file(unit.name)) == expected(unit)


def test_every_refusal_names_a_shipped_service_a_held_directive_and_a_reason() -> None:
    names = {unit.name for unit in SERVICES}

    for name, refused in REFUSED.items():
        assert name in names
        for key, reason in refused.items():
            assert key in KEYS
            assert reason


def test_a_unit_read_through_its_group_keeps_its_files_group_readable() -> None:
    readers = {group for unit in known().units for group in unit.groups}
    read = {unit.name for unit in SERVICES if unit.user in readers}

    assert read | {"journal-archive.service", "journal-snapshot.service"} == READ_BY_GROUP
