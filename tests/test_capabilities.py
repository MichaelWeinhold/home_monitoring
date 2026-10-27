from pathlib import Path

import pytest

from home_platform.capabilities import (
    Capability,
    CapabilityError,
    available,
    describe,
    missing,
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
    monkeypatch.setattr("platform.system", lambda: "Windows")

    with pytest.raises(CapabilityError) as raised:
        require(Capability.PI_HARDWARE, Profile.DEVELOPMENT)

    message = str(raised.value)
    assert "pi_hardware" in message
    assert "development" in message
    assert "Windows" in message


def test_requiring_a_present_capability_is_silent() -> None:
    require(Capability.SYSTEMD, Profile.PRODUCTION)


def test_the_description_covers_both_answers() -> None:
    assert describe(Profile.DEVELOPMENT) == "pi_hardware no, systemd no, packages no, network no"
    assert describe(Profile.PRODUCTION) == (
        "pi_hardware yes, systemd yes, packages yes, network yes"
    )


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
