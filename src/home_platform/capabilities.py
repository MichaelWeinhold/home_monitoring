import platform
import shutil
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Final

from home_platform.profile import Profile

MODEL: Final = Path("/proc/device-tree/model")
BOOTED: Final = Path("/run/systemd/system")
THERMAL_ZONE: Final = Path("/sys/class/thermal/thermal_zone0/temp")
BOARD: Final = "Raspberry Pi"
MODEL_BYTES: Final = 256


class CapabilityError(RuntimeError):
    pass


class Capability(StrEnum):
    PI_HARDWARE = "pi_hardware"
    SYSTEMD = "systemd"
    PACKAGES = "packages"
    NETWORK = "network"


type Probe = Callable[[], str | None]

HOSTS: Final[dict[Capability, frozenset[Profile]]] = {
    Capability.PI_HARDWARE: frozenset({Profile.PRODUCTION}),
    Capability.SYSTEMD: frozenset({Profile.PRODUCTION}),
    Capability.PACKAGES: frozenset({Profile.PRODUCTION}),
    Capability.NETWORK: frozenset({Profile.PRODUCTION}),
}


def commands(names: tuple[str, ...], search: str | None = None) -> str | None:
    for name in names:
        if shutil.which(name, path=search) is None:
            return f"{name} is not on PATH"
    return None


def board(model: Path = MODEL, zone: Path = THERMAL_ZONE) -> str | None:
    try:
        with model.open("rb") as handle:
            raw = handle.read(MODEL_BYTES)
    except OSError:
        return f"{model} could not be read"
    if not raw.decode("ascii", errors="replace").startswith(BOARD):
        return f"{model} does not name a {BOARD}"
    if not zone.exists():
        return f"{zone} does not exist"
    return None


def booted(marker: Path = BOOTED, search: str | None = None) -> str | None:
    if not marker.is_dir():
        return f"{marker} is not a directory, so the host was not booted with systemd"
    return commands(("systemctl", "journalctl", "timedatectl"), search)


def packages(search: str | None = None) -> str | None:
    return commands(("apt", "dpkg-query", "rpi-eeprom-update"), search)


def network(search: str | None = None) -> str | None:
    return commands(("nmcli",), search)


PROBES: Final[dict[Capability, Probe]] = {
    Capability.PI_HARDWARE: board,
    Capability.SYSTEMD: booted,
    Capability.PACKAGES: packages,
    Capability.NETWORK: network,
}

ANSWERS: dict[Capability, str | None] = {}


def absence(capability: Capability) -> str | None:
    if capability not in ANSWERS:
        ANSWERS[capability] = PROBES[capability]()
    return ANSWERS[capability]


def available(capability: Capability, profile: Profile) -> bool:
    return profile in HOSTS[capability] and absence(capability) is None


def missing(profile: Profile) -> list[Capability]:
    return [capability for capability in Capability if not available(capability, profile)]


def answer(capability: Capability, profile: Profile) -> str:
    if profile not in HOSTS[capability]:
        return "no"
    sentence = absence(capability)
    return "yes" if sentence is None else f"missing ({sentence})"


def describe(profile: Profile) -> str:
    return ", ".join(f"{capability} {answer(capability, profile)}" for capability in Capability)


def require(capability: Capability, profile: Profile) -> None:
    if profile not in HOSTS[capability]:
        raise CapabilityError(
            f"{capability} needs the Raspberry Pi, but the profile is {profile} "
            f"on {platform.system()}"
        )
    sentence = absence(capability)
    if sentence is not None:
        raise CapabilityError(f"{capability} is missing on this host: {sentence}")
