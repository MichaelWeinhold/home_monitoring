from pathlib import Path

import pytest

from home_platform import capabilities
from home_platform.capabilities import (
    Capability,
    CapabilityError,
    absence,
    available,
    board,
    booted,
    commands,
    describe,
    missing,
    network,
    packages,
    require,
)
from home_platform.host import temperature
from home_platform.profile import Profile


def test_the_pi_provides_everything() -> None:
    assert all(available(capability, Profile.PRODUCTION) for capability in Capability)
    assert missing(Profile.PRODUCTION) == []


def test_a_development_machine_provides_none_of_it() -> None:
    assert not available(Capability.PI_HARDWARE, Profile.DEVELOPMENT)
    assert not available(Capability.SYSTEMD, Profile.DEVELOPMENT)
    assert not available(Capability.PACKAGES, Profile.DEVELOPMENT)
    assert not available(Capability.NETWORK, Profile.DEVELOPMENT)
    assert missing(Profile.DEVELOPMENT) == [
        Capability.PI_HARDWARE,
        Capability.SYSTEMD,
        Capability.PACKAGES,
        Capability.NETWORK,
    ]


def test_every_capability_declares_its_hosts() -> None:
    for capability in Capability:
        assert isinstance(available(capability, Profile.DEVELOPMENT), bool)


def test_requiring_a_missing_capability_names_why(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.system", lambda: "Darwin")

    with pytest.raises(CapabilityError) as raised:
        require(Capability.PI_HARDWARE, Profile.DEVELOPMENT)

    message = str(raised.value)
    assert "pi_hardware" in message
    assert "development" in message
    assert "Darwin" in message


def test_the_description_covers_both_answers() -> None:
    assert describe(Profile.DEVELOPMENT) == "pi_hardware no, systemd no, packages no, network no"
    assert describe(Profile.PRODUCTION) == (
        "pi_hardware yes, systemd yes, packages yes, network yes"
    )


def test_a_capability_the_host_lacks_is_described_as_missing(
    host: dict[Capability, str | None],
) -> None:
    host[Capability.NETWORK] = "nmcli is not on PATH"

    assert describe(Profile.PRODUCTION) == (
        "pi_hardware yes, systemd yes, packages yes, network missing (nmcli is not on PATH)"
    )
    assert describe(Profile.DEVELOPMENT) == "pi_hardware no, systemd no, packages no, network no"
    assert missing(Profile.PRODUCTION) == [Capability.NETWORK]


def test_requiring_a_capability_the_host_lacks_names_the_probe(
    host: dict[Capability, str | None],
) -> None:
    host[Capability.PI_HARDWARE] = "/proc/device-tree/model does not name a Raspberry Pi"

    with pytest.raises(CapabilityError) as raised:
        require(Capability.PI_HARDWARE, Profile.PRODUCTION)

    assert str(raised.value) == (
        "pi_hardware is missing on this host: /proc/device-tree/model does not name a Raspberry Pi"
    )


def test_the_profile_is_asked_before_the_host(
    host: dict[Capability, str | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    host.clear()

    def probe() -> str | None:
        raise AssertionError

    monkeypatch.setitem(capabilities.PROBES, Capability.SYSTEMD, probe)

    assert not available(Capability.SYSTEMD, Profile.DEVELOPMENT)
    with pytest.raises(CapabilityError, match="needs the Raspberry Pi"):
        require(Capability.SYSTEMD, Profile.DEVELOPMENT)
    assert host == {}


def test_a_probe_runs_once_per_process(
    host: dict[Capability, str | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    host.clear()
    runs: list[Capability] = []

    def probe() -> str | None:
        runs.append(Capability.NETWORK)
        return None

    monkeypatch.setitem(capabilities.PROBES, Capability.NETWORK, probe)

    for _ in range(3):
        require(Capability.NETWORK, Profile.PRODUCTION)

    assert runs == [Capability.NETWORK]
    assert absence(Capability.NETWORK) is None


def executable(directory: Path, *names: str) -> str:
    directory.mkdir(exist_ok=True)
    for name in names:
        path = directory / name
        path.write_text("#!/bin/sh\n", encoding="ascii")
        path.chmod(0o755)
    return str(directory)


def test_a_command_off_the_path_is_named(tmp_path: Path) -> None:
    search = executable(tmp_path / "bin", "apt", "dpkg-query")

    assert commands(("apt", "dpkg-query"), search) is None
    assert packages(search) == "rpi-eeprom-update is not on PATH"
    assert network(search) == "nmcli is not on PATH"
    assert network(executable(tmp_path / "bin", "nmcli")) is None


def raspberry(tmp_path: Path, model: bytes) -> tuple[Path, Path]:
    tree = tmp_path / "model"
    tree.write_bytes(model)
    zone = tmp_path / "temp"
    zone.write_text("48123\n", encoding="ascii")
    return tree, zone


def test_the_board_is_a_raspberry_pi_with_a_thermal_zone(tmp_path: Path) -> None:
    tree, zone = raspberry(tmp_path, b"Raspberry Pi 5 Model B Rev 1.1\x00")

    assert board(tree, zone) is None


def test_a_board_that_is_not_a_raspberry_pi_is_named(tmp_path: Path) -> None:
    tree, zone = raspberry(tmp_path, b"Generic DT based system\x00")

    assert board(tree, zone) == f"{tree} does not name a Raspberry Pi"


def test_a_board_without_a_device_tree_is_named(tmp_path: Path) -> None:
    _, zone = raspberry(tmp_path, b"")

    assert board(tmp_path / "absent", zone) == f"{tmp_path / 'absent'} could not be read"


def test_a_board_without_a_thermal_zone_is_named(tmp_path: Path) -> None:
    tree, _ = raspberry(tmp_path, b"Raspberry Pi 5 Model B Rev 1.1\x00")

    assert board(tree, tmp_path / "absent") == f"{tmp_path / 'absent'} does not exist"


def test_a_host_not_booted_with_systemd_is_named(tmp_path: Path) -> None:
    search = executable(tmp_path / "bin", "systemctl", "journalctl", "timedatectl")

    assert booted(tmp_path / "systemd", search) == (
        f"{tmp_path / 'systemd'} is not a directory, so the host was not booted with systemd"
    )


def test_systemd_needs_its_marker_and_all_three_commands(tmp_path: Path) -> None:
    marker = tmp_path / "systemd"
    marker.mkdir()

    assert booted(marker, executable(tmp_path / "bin", "systemctl", "journalctl")) == (
        "timedatectl is not on PATH"
    )
    assert booted(marker, executable(tmp_path / "bin", "timedatectl")) is None


def test_the_temperature_refuses_off_the_pi(tmp_path: Path) -> None:
    zone = tmp_path / "temp"
    zone.write_text("48123", encoding="ascii")

    with pytest.raises(CapabilityError, match="pi_hardware"):
        temperature(Profile.DEVELOPMENT, zone)


def test_the_temperature_is_read_on_the_pi(tmp_path: Path) -> None:
    zone = tmp_path / "temp"
    zone.write_text("48123\n", encoding="ascii")

    assert temperature(Profile.PRODUCTION, zone) == pytest.approx(48.123)


def test_an_absent_thermal_zone_is_reported_not_guessed(tmp_path: Path) -> None:
    with pytest.raises(CapabilityError, match="could not be read"):
        temperature(Profile.PRODUCTION, tmp_path / "absent")


def test_a_nonsense_thermal_zone_is_reported_not_guessed(tmp_path: Path) -> None:
    zone = tmp_path / "temp"
    zone.write_text("warm", encoding="ascii")

    with pytest.raises(CapabilityError, match="rather than a temperature"):
        temperature(Profile.PRODUCTION, zone)
